"""Exercise the provider boundary without a live SSH server or Hermes install."""
import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


class FakeSSH:
    def __init__(self, *, cwd, **kwargs):
        self.cwd = cwd

    def execute(self, command, *, cwd, allow_cwd_fallback):
        return cwd, allow_cwd_fallback


class TerminalTest(unittest.TestCase):
    def setUp(self):
        package = types.ModuleType("test_terminal_transport")
        package.__path__ = [str(Path(__file__).parent)]
        with patch.dict(sys.modules, {
            package.__name__: package,
            "agent.terminal_env_provider": types.SimpleNamespace(TerminalEnvironmentProvider=object),
            "tools.environments.ssh": types.SimpleNamespace(SSHEnvironment=FakeSSH),
        }):
            self.provider = importlib.import_module("test_terminal_transport.coder_ssh")

    def test_mapped_terminal_receives_profile_cwd_again_on_execute(self):
        route = ("p_demo", "shared", {}, {"agent": "web"})
        proxy = self.provider.ssh_proxy
        home = "/home/example"
        root = "/workspaces/web"
        with patch.object(proxy, "route", return_value=route), \
                patch.object(proxy, "destination", return_value=("shared.web", "node", "build")):
            env = self.provider.CoderSSHProvider().create_environment(cwd=home, timeout=30)
        self.assertEqual(env.cwd, root)
        with patch.dict("os.environ", HERMES_KANBAN_WORKSPACE="/scratch"):
            for cwd, inherited, expected in [
                (home, True, root),
                (home, False, home),
                ("/scratch", True, root),
                (root + "/src", True, root + "/src"),
                (root + "/missing", False, root + "/missing"),
            ]:
                with self.subTest(cwd=cwd, inherited=inherited):
                    self.assertEqual(env.execute("pwd", cwd=cwd, allow_cwd_fallback=inherited),
                                     (expected, False))
            with self.assertRaises(RuntimeError):
                env.execute("pwd", cwd="/workspaces/other", allow_cwd_fallback=True)
