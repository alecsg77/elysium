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
