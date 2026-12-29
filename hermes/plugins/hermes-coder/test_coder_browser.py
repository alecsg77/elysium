"""Offline checks for the Coder browser helper. No credentials or cluster needed."""
import concurrent.futures
import json
from pathlib import Path
import importlib
import sys
import types
import tempfile
import unittest
from unittest.mock import Mock, patch


# Load only the portable package, without importing the Hermes runtime.
package = types.ModuleType("test_bridge")
package.__path__ = [str(Path(__file__).parent)]
sys.modules[package.__name__] = package


class BrowserTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        module = importlib.reload(importlib.import_module("test_bridge.coder_bridge"))
        self.env = self.helper = vars(module)
        module.STATE = self.root
        self.path = self.root / "grant.json"
        self.grant = dict(client="fixture", owner="fixture", url="https://coder.invalid",
                          secret="test", secret_id="key", access="old", refresh="fixture",
                          renew_after=0, expires=0)
        self.path.write_text(json.dumps(self.grant))
        self.scope = module.enroll.SCOPE

    def test_isolated_endpoint_resolution(self):
        cdp = importlib.import_module("test_bridge.cdp")
        current, legacy = Mock(), Mock()
        for module, expected in [(current, current), (None, legacy)]:
            with patch.dict(sys.modules, {"browser.session_cdp": module, "tools.browser_session_cdp": legacy}):
                self.assertIs(cdp.cdp_endpoint(), expected.get_cdp_override_raw.return_value)
        with patch("builtins.__import__", side_effect=ModuleNotFoundError(name="dependency")):
            with self.assertRaises(ModuleNotFoundError):
                cdp.cdp_endpoint()

    def test_browser_does_not_shadow_native_mcp_alias(self):
        constants = Mock()
        constants.get_hermes_home.return_value = self.root
        with patch.dict(sys.modules, {"hermes_constants": constants}):
            plugin = importlib.import_module("test_bridge.__init__")
        ctx = Mock()
        plugin.register(ctx)
        ctx.register_tool.assert_not_called()
        plugin.bridge.STATE.mkdir()
        (plugin.bridge.STATE / "grant.json").touch()
        plugin.register(ctx)
        ctx.register_tool.assert_called_once()
        self.assertEqual(ctx.register_tool.call_args.kwargs["name"], "coder_browser")
        self.assertEqual(ctx.register_tool.call_args.kwargs["toolset"], "coder-browser")

    def test_mcp_enrollment_resource_and_scope(self):
        enroll = self.env["enroll"]
        url = self.grant["url"]
        for resource in (None, url + enroll.MCP_PATH):
            with patch("requests.post") as post:
                post.return_value.status_code = 403
                post.return_value.headers = {}
                with self.assertRaises(RuntimeError):
                    enroll.authorize(url, "fixture", "session", resource)
                request = post.call_args.kwargs
                self.assertFalse(request["allow_redirects"])
                self.assertEqual(request["params"]["resource"], resource)
                self.assertEqual(request["params"]["scope"], self.scope)
                self.assertEqual(request["params"]["code_challenge_method"], "S256")

    def test_mcp_only_setup(self):
        setup = importlib.import_module("test_bridge.mcp_setup")
        config, auth, oauth = Mock(), Mock(), Mock()
        config._get_mcp_servers.return_value = {}
        modules = {"hermes_cli.mcp_config": config, "mcp.shared.auth": auth, "tools.mcp_oauth": oauth}
        from unittest.mock import AsyncMock
        store = oauth.HermesTokenStorage.return_value
        store.set_client_info = AsyncMock()
        store.set_tokens = AsyncMock()
        bundle = dict(self.grant, code="one-time", code_verifier="verifier",
                      redirect_uri=setup.enroll.CALLBACK, secret="private-value")
        with patch.dict(sys.modules, modules), patch.object(setup.enroll, "tokens") as tokens, \
                patch.object(self.env["client"], "install") as install:
            setup.setup(bundle)
            name, cfg = config._save_mcp_server.call_args.args
            self.assertEqual(name, "coder")
            self.assertEqual(cfg["url"], self.grant["url"] + setup.enroll.MCP_PATH)
            self.assertEqual(tokens.call_args.kwargs["resource"], cfg["url"])
            self.assertNotIn("private-value", json.dumps(cfg))
            self.assertNotIn("coder_create_workspace", cfg["tools"]["include"])
            store.set_tokens.assert_awaited_once()
            store.set_client_info.assert_awaited_once()
            install.assert_not_called()
            config._get_mcp_servers.return_value = {"coder": {"command": "existing"}}
            with self.assertRaises(ValueError):
                setup.setup(bundle)
            tokens.assert_called_once()

    def test_setup_and_failed_reauthorization(self):
        self.path.unlink()
        self.helper["renew"]()
        bundle = dict(self.grant, code="one-time", code_verifier="verifier",
                      redirect_uri=self.env["enroll"].CALLBACK)
        with patch.object(self.env["client"], "install") as install, patch("requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = dict(scope=self.scope, access_token="access",
                                                       refresh_token="new", expires_in=3600)
            self.helper["setup"](bundle)
            install.assert_called_once_with(self.root)
            self.assertEqual(post.call_args.kwargs["data"]["grant_type"], "authorization_code")
            saved = self.path.read_text()
            self.assertNotIn("one-time", saved)
            self.assertNotIn("verifier", saved)
            post.return_value.json.return_value["scope"] = "coder:all"
            with self.assertRaises(RuntimeError):
                self.helper["setup"](bundle)
            self.assertEqual(self.path.read_text(), saved)

    def test_untrusted_or_corrupted_install(self):
        client = self.env["client"]
        binary = self.root / f"coder-{client.VERSION}"
        binary.write_bytes(b"unexpected")
        with self.assertRaises(RuntimeError):
            client.install(self.root)
        for url in ["http://coder.invalid", "https://a@b", "https://example.invalid/x"]:
            with self.assertRaises(ValueError):
                self.env["enroll"].origin(url)

    def test_serialized_rotation_and_reuse(self):
        token = self.helper["credentials"]
        post = Mock()
        post.return_value.status_code = 200
        post.return_value.json.side_effect = [
            dict(scope=self.scope, access_token="first", refresh_token="replacement", expires_in=3600),
            dict(scope=self.scope, access_token="second", refresh_token="last", expires_in=3600),
        ]
        with patch("requests.post", post), patch("time.time", return_value=1000) as clock:
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                self.assertEqual(list(pool.map(lambda _: token()["access"], range(2))), ["first", "first"])
            post.assert_called_once()
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "fixture")
            clock.return_value += 3301
            self.assertEqual(token()["access"], "second")
            self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "replacement")
            path = self.root / "grant.json"
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            clock.return_value += 3600
            post.return_value.status_code = 401
            with self.assertRaises(RuntimeError):
                token()
            self.assertEqual(json.loads(path.read_text())["refresh"], "last")

    def test_idle_renewal_survives_restart(self):
        with patch("requests.post") as post, patch("time.time", return_value=1000) as clock:
            post.return_value.status_code = 200
            post.return_value.json.return_value = dict(
                scope=self.scope, access_token="fixture", refresh_token="rotated", expires_in=3600)
            self.helper["renew"]()
            clock.return_value += 6 * 3600
            self.helper["renew"]()
            post.assert_called_once()
            clock.return_value += 7 * 86400
            self.helper["renew"]()
            self.assertEqual(post.call_count, 2)
            self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "rotated")

    def test_owner_and_template(self):
        for owner, template in [("other", "browser"), ("fixture", "development")]:
            self.env["coder"] = Mock(return_value=json.dumps([
                dict(name="test", owner_name=owner, template_name=template)
            ]))
            with self.assertRaises(RuntimeError):
                self.helper["workspace"]("test")
        with self.assertRaises(RuntimeError):
            self.helper["workspace"]("other/test")

    def test_busy_browser_does_not_start_workspace(self):
        import fcntl
        self.env["workspace"] = Mock()
        with (self.root / "tunnel.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                with self.helper["connect"]("test"):
                    self.fail("Concurrent lease")
        self.env["workspace"].assert_not_called()

    def test_build_ownership(self):
        self.env["credentials"] = Mock(return_value=self.grant)
        self.env["workspace"] = Mock(return_value=("id", "other", "running"))
        with patch("requests.post") as post:
            post.return_value.status_code = 201
            post.return_value.json.return_value = {"id": "ours"}
            with self.assertRaises(RuntimeError):
                self.helper["transition"]("test", "id", "start")
            with self.assertRaises(KeyError):
                self.helper["transition"]("test", "id", "delete")
            post.assert_called_once()
            self.assertEqual(post.call_args.kwargs["json"], {"transition": "start"})
            self.assertFalse(post.call_args.kwargs["allow_redirects"])

    def test_disconnect_stops_only_own_build(self):
        for cold, replaced in [(False, False), (True, False), (True, True)]:
            with self.subTest(cold=cold, replaced=replaced):
                current = ("id", "active", "running")
                states = [("id", "old", "stopped")] if cold else [current]
                self.env["transition"] = Mock(return_value="active")
                states.append(("id", "replacement", "running") if replaced else current)
                self.env["workspace"] = Mock(side_effect=states)
                process = Mock()
                process.poll.side_effect = [None, None, 1, 1]
                self.env["coder"] = Mock(return_value=process)
                with patch("requests.Session") as session:
                    response = session.return_value.__enter__.return_value.get.return_value
                    response.status_code = 200
                    response.json.return_value = {"webSocketDebuggerUrl": "ws://localhost"}
                    with self.helper["connect"]("test") as (uid, build, tunnel):
                        self.assertEqual((uid, build), current[:2])
                actions = [c.args[2] for c in self.env["transition"].call_args_list]
                self.assertEqual("start" in actions, cold)
                self.assertEqual("stop" in actions, cold and not replaced)
                process.terminate.assert_not_called()

    def test_transfer_boundaries(self):
        transfer = self.helper["transfer"]
        local = self.root / "document.pdf"
        local.write_bytes(b"fixture")
        self.env["coder"] = Mock()
        for invalid in ("../profile", "file;date", "-option", "/etc/passwd"):
            with self.assertRaises(RuntimeError):
                transfer("test", "upload", local, invalid)
        with self.assertRaises(FileExistsError):
            transfer("test", "download", local, "doc.pdf")
        self.env["coder"].assert_not_called()
        self.assertEqual(local.read_bytes(), b"fixture")


class TransitionTest(unittest.TestCase):
    def test_poll_selected_template(self):
        bridge = importlib.import_module("test_bridge.coder_bridge")
        grant = dict(url="https://coder.invalid", access="fixture")
        with patch.object(bridge, "credentials", return_value=grant), \
                patch.object(bridge.requests, "post") as post, \
                patch.object(bridge, "workspace", return_value=("uid", "build", "running")) as poll:
            post.return_value.status_code = 201
            post.return_value.json.return_value = {"id": "build"}
            self.assertEqual(bridge.transition("project", "uid", "start", "dev"), "build")
            poll.assert_called_once_with("project", "dev")


if __name__ == "__main__":
    unittest.main()
