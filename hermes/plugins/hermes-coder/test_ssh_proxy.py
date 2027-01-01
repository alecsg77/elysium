"""Offline checks for workspace selection, build pinning and proxy isolation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from uuid import uuid4

import ssh_proxy


class ProxyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bridge = Mock(STATE=Path(tmp.name))
        self.bridge.current.return_value = {"owner": "example"}
        self.build = str(uuid4())
        self.bridge.workspace.return_value = ("pinned", self.build, "running")
        self.target = ("project", "coder", self.build)
        self.item = dict(owner="example", template="dev", id="pinned", ssh_user="coder")
        self.configure(project=self.item)

    def configure(self, **items):
        (self.bridge.STATE / "workspaces.json").write_text(json.dumps(items))

    def test_no_default_workspace_with_bridge(self):
        self.bridge.STATE = self.bridge.STATE / ".coder-git"
        self.bridge.STATE.mkdir()
        self.configure(project=self.item)
        settings = self.bridge.STATE.parent / ".paperclip"
        settings.mkdir()
        (settings / "bridge.json").write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "explicit project"):
            ssh_proxy.route(self.bridge)

    def test_proxy(self):
        ssh_proxy.connect(self.bridge, self.target)
        self.bridge.workspace.assert_called_once_with("project", "dev")
        self.bridge.coder.assert_called_once_with("ssh", "--disable-autostart", "--stdio",
                                                  "project", stdio_proxy=True)

    def test_reject_changed_workspace(self):
        for row in [("other", self.build, "running"), ("pinned", self.build, "stopped"),
                    ("pinned", str(uuid4()), "running")]:
            self.bridge.workspace.return_value = row
            with self.assertRaises(RuntimeError):
                ssh_proxy.connect(self.bridge, self.target)
        self.bridge.coder.assert_not_called()

    def test_require_one_authorized_target(self):
        for items in [{}, dict(project=self.item, other=self.item),
                      dict(project=dict(self.item, owner="other")),
                      dict(project=dict(self.item, ssh_user="-option"))]:
            self.configure(**items)
            with self.assertRaises(RuntimeError):
                ssh_proxy.connect(self.bridge, self.target)
        self.bridge.coder.assert_not_called()

    def test_explicit_agents(self):
        self.configure(project=dict(self.item, ssh_agents={"demo": "dev"}))
        for agent, name, user in [("", "project.main", "coder"), ("demo", "project.demo", "dev")]:
            target = ssh_proxy.destination(self.bridge, agent)
            self.assertEqual(target, (name, user, self.build))
            ssh_proxy.connect(self.bridge, target)
            self.bridge.coder.assert_called_with("ssh", "--disable-autostart", "--stdio",
                                                 name, stdio_proxy=True)

    def test_no_fallback_to_main(self):
        self.configure(project=dict(self.item, ssh_agents={"demo": "dev", "bad": "-option"}))
        for agent in ("missing", "bad", "demo.main"):
            with self.assertRaises(RuntimeError):
                ssh_proxy.destination(self.bridge, agent)
        target = ssh_proxy.destination(self.bridge, "demo")
        self.configure(project=self.item)
        with self.assertRaises(RuntimeError):
            ssh_proxy.connect(self.bridge, target)
        self.bridge.coder.assert_not_called()

    def test_directory_route(self):
        self.assertEqual(ssh_proxy.project_agent("/home/coder"), "")
        self.assertEqual(ssh_proxy.project_agent("/workspaces/demo/src"), "demo")
        for path in ("/workspaces", "/workspaces/../demo", "/workspaces/main",
                     "/workspaces/-bad", "/workspaces/a.b", "/tmp/../workspaces/demo"):
            with self.assertRaises(ValueError):
                ssh_proxy.project_agent(path)

class ProjectTest(unittest.TestCase):
    def setUp(self):
        from contextlib import nullcontext
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bridge = Mock(STATE=Path(tmp.name))
        self.bridge.current.return_value = {"owner": "example"}
        self.bridge.locked.return_value = nullcontext()
        self.uid, self.build = str(uuid4()), str(uuid4())
        self.bridge.workspace.return_value = (self.uid, self.build, "running")
        self.item = dict(owner="example", template="dev", id=self.uid, ssh_user="coder",
                         ssh_agents={"demo": "node", "other": "dev"},
                         projects={"p_demo": {"agent": "demo", "directory": "demo"}})
        self.path = self.bridge.STATE / "workspaces.json"
        self.path.write_text(json.dumps({"shared": self.item}))

    def test_exact_project_and_agent(self):
        for project, agent in [("p_other", "demo"), ("p_demo", "other"), ("p_demo", "")]:
            with self.assertRaises(RuntimeError):
                ssh_proxy.destination(self.bridge, agent, project=project, start=True)
        self.bridge.workspace.assert_not_called()
        self.bridge.transition.assert_not_called()

    def test_cold_start_and_proxy_recheck(self):
        self.bridge.transition.return_value = self.build
        running = self.bridge.workspace.return_value
        self.bridge.workspace.side_effect = [(self.uid, str(uuid4()), "stopped"), running, running, running]
        target = ssh_proxy.destination(self.bridge, "demo", project="p_demo", start=True)
        self.assertEqual(target, ("shared.demo", "node", self.build))
        self.bridge.transition.assert_called_once_with("shared", self.uid, "start", "dev")
        ssh_proxy.connect(self.bridge, target, "p_demo")
        self.assertEqual(self.bridge.transition.call_count, 1)

    def test_build_replaced(self):
        self.bridge.workspace.side_effect = [self.bridge.workspace.return_value,
                                              (self.uid, str(uuid4()), "running")]
        with self.assertRaises(RuntimeError):
            ssh_proxy.destination(self.bridge, "demo", project="p_demo", start=True)
        self.bridge.coder.assert_not_called()

    def test_ambiguous(self):
        self.path.write_text(json.dumps({"shared": self.item, "other": self.item}))
        with self.assertRaises(RuntimeError):
            ssh_proxy.route(self.bridge, "p_demo")

    def test_project_from_dispatcher(self):
        import sqlite3
        from unittest.mock import patch
        db = self.bridge.STATE / "test.db"
        with sqlite3.connect(db) as conn:
            conn.execute("CREATE TABLE tasks(id,project_id)")
            conn.execute("INSERT INTO tasks VALUES ('sample','p_demo')")
        with patch.dict(ssh_proxy.os.environ, HERMES_KANBAN_TASK="sample", HERMES_KANBAN_DB=str(db)):
            self.assertEqual(ssh_proxy.route(self.bridge)[1], "shared")
        with patch.dict(ssh_proxy.os.environ, HERMES_KANBAN_TASK="other", HERMES_KANBAN_DB=str(db)):
            with self.assertRaises(RuntimeError):
                ssh_proxy.route(self.bridge)

    def test_no_shell_directory(self):
        for path in ["../other", "", "a;echo", "a/b", "one two"]:
            with self.assertRaises(RuntimeError):
                ssh_proxy.resume_container(self.bridge, "shared", path)
        self.bridge.coder.assert_not_called()
