"""Offline checks for the Coder browser helper. No credentials or cluster needed."""
import concurrent.futures
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch


class BrowserTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.helper = runpy.run_path(str(Path(__file__).with_name("coder_bridge.py")))
        self.env = self.helper["workspace"].__globals__
        self.env.update(STATE=self.root, SETTINGS=self.root, SEED=self.root)
        for key in ["coder-client-id", "client-secret", "refresh-token", "coder-owner"]:
            (self.root / key).write_text("fixture")

    def test_serialized_rotation_and_reuse(self):
        token = self.helper["access_token"]
        url = "https://coder.invalid"
        post = Mock()
        post.return_value.status_code = 200
        post.return_value.json.side_effect = [
            dict(access_token="first", refresh_token="replacement", expires_in=3600),
            dict(access_token="second", refresh_token="last", expires_in=3600),
        ]
        with patch("requests.post", post), patch("time.time", return_value=1000) as clock:
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                self.assertEqual(list(pool.map(token, [url, url])), ["first", "first"])
            post.assert_called_once()
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "fixture")
            clock.return_value += 3301
            self.assertEqual(token(url), "second")
            self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "replacement")
            path = self.root / "grant.json"
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            clock.return_value += 3600
            post.return_value.status_code = 401
            with self.assertRaises(RuntimeError):
                token(url)
            self.assertEqual(json.loads(path.read_text())["refresh"], "last")

    def test_idle_renewal_survives_restart(self):
        url = "https://coder.invalid"
        with patch("requests.post") as post, patch("time.time", return_value=1000) as clock:
            post.return_value.status_code = 200
            post.return_value.json.return_value = dict(
                access_token="fixture", refresh_token="rotated", expires_in=3600)
            self.helper["access_token"](url, idle=True)
            (self.root / "refresh-token").unlink()
            clock.return_value += 6 * 3600
            self.helper["access_token"](url, idle=True)
            post.assert_called_once()
            clock.return_value += 7 * 86400
            self.helper["access_token"](url, idle=True)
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
        (self.root / "coder-url").write_text("https://coder.invalid")
        self.env["access_token"] = Mock(return_value="fixture")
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


if __name__ == "__main__":
    unittest.main()
