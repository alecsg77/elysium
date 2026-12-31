"""Offline Git transport tests with synthetic grants and a mocked workspace."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

package = types.ModuleType("test_git_transport")
package.__path__ = [str(Path(__file__).parent)]
sys.modules[package.__name__] = package
git = importlib.import_module("test_git_transport.github_git")
HEAD = "a" * 40


class GitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        git.bridge.STATE = Path(tmp.name)
        (git.bridge.STATE / "workspaces.json").write_text(json.dumps({
            "project": {"owner": "example", "template": "dev", "id": "pinned"}
        }))
        self.params = dict(workspace="project", repository="org/repo", branch="dev/change",
                           directory="checkout", action="push", sha=HEAD)
        self.bridge = self.mock(git, "bridge", wraps=git.bridge)
        self.bridge.STATE = Path(tmp.name)
        self.bridge.current.return_value = {"owner": "example"}
        self.bridge.workspace.return_value = ("pinned", "build", "running")
        self.bridge.coder.return_value = HEAD.encode()
        self.mock(git, "app_credentials", return_value=(17, "fixture"))
        self.api = self.mock(git.requests, "Session").return_value.__enter__.return_value
        self.api.post.return_value.status_code = 201
        self.api.get.return_value.status_code = 200
        self.api.get.return_value.json.return_value = dict(id=19, full_name="org/repo", default_branch="stable")
        self.api.delete.return_value.status_code = 204
        self.grant = dict(token="ephemeral-fixture", repositories=[{"id": 19}], permissions={"contents": "write"})
        self.api.post.return_value.json.return_value = self.grant

    def mock(self, obj, attr, **kwargs):
        p = patch.object(obj, attr, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def test_scoped_fresh_tokens_and_stdin_only(self):
        for action in ("clone", "fetch", "push"):
            permission = "write" if action == "push" else "read"
            self.grant.update(token="ephemeral-" + action, permissions={"contents": permission})
            args = dict(self.params, action=action, workspace="example/project")
            if action != "push":
                del args["sha"]
            self.assertEqual(json.loads(git.handle(args))["sha"], HEAD)
            self.assertEqual(self.api.post.call_args.kwargs["json"],
                             {"repositories": ["repo"], "permissions": {"contents": permission}})
            call = self.bridge.coder.call_args
            self.assertNotIn(self.grant["token"], str(call.args))
            self.assertIn(self.grant["token"].encode(), call.kwargs["input"])
        self.assertEqual(self.api.post.call_count, 3)
        self.assertEqual(self.api.delete.call_count, 3)

    def test_no_grant_for_unsafe_input(self):
        for field, value in (("directory", "../x"), ("repository", "x/y/z"), ("branch", "main"),
                             ("branch", "test;x"), ("sha", "HEAD"), ("workspace", "other"),
                             ("workspace", "another/project")):
            self.assertIn("error", json.loads(git.handle(dict(self.params, **{field: value}))))
        self.bridge.workspace.return_value = ("recreated", "build", "running")
        self.assertIn("error", json.loads(git.handle(self.params)))
        self.api.post.assert_not_called()

    def test_default_and_wrong_repository_blocked(self):
        self.assertIn("error", json.loads(git.handle(dict(self.params, branch="stable"))))
        self.grant["repositories"] = [{"id": 2}]
        self.assertIn("error", json.loads(git.handle(self.params)))
        self.bridge.coder.assert_not_called()
        self.assertEqual(self.api.delete.call_count, 2)

    def test_failure_is_sanitized_and_revoked(self):
        self.bridge.coder.side_effect = RuntimeError(self.grant["token"])
        response = git.handle(self.params)
        self.assertNotIn(self.grant["token"], response)
        self.assertIn("error", json.loads(response))
        self.api.delete.assert_called_once()

    def test_wrong_sha_or_revocation_failure_never_reports_success(self):
        self.bridge.coder.return_value = b"b" * 40
        self.assertIn("error", json.loads(git.handle(self.params)))
        self.bridge.coder.return_value = HEAD.encode()
        self.api.delete.return_value.status_code = 403
        self.assertIn("revocation", json.loads(git.handle(self.params))["error"])

    def test_multi_agent_git_targets_parent(self):
        path = self.bridge.STATE / "workspaces.json"
        targets = json.loads(path.read_text())
        targets["project"]["ssh_agents"] = {"demo": "dev"}
        path.write_text(json.dumps(targets))
        self.assertEqual(json.loads(git.handle(self.params))["sha"], HEAD)
        self.assertEqual(self.bridge.coder.call_args.args[:4],
                         ("ssh", "--disable-autostart", "project.main", "--"))

    def test_project_git_and_workflow_scope(self):
        spec = dict(agent="demo", directory="checkout", repository="org/repo")
        args = {k: v for k, v in self.params.items() if k not in ("workspace", "directory")}
        with patch.object(git.ssh_proxy, "route", return_value=(
                "p_example", "project", {"owner": "example"}, spec)), \
                patch.object(git.ssh_proxy, "ensure_running"):
            for extra in ({"workflows": True}, {"workspace": "other"},
                          {"directory": "other"}, {"repository": "org/other"}):
                self.assertIn("error", json.loads(git.handle(dict(args, **extra))))
            self.api.post.assert_not_called()
            self.assertEqual(json.loads(git.handle(args))["sha"], HEAD)
            spec["allow_workflows"] = True
            self.grant["permissions"]["workflows"] = "write"
            self.assertEqual(json.loads(git.handle(dict(args, workflows=True)))["sha"], HEAD)
            self.assertEqual(self.api.post.call_args.kwargs["json"]["permissions"],
                             {"contents": "write", "workflows": "write"})
            self.assertIn("error", json.loads(git.handle(dict(args, action="fetch", workflows=True))))
