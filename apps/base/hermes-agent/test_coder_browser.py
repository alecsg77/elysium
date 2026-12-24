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
        self.helper = runpy.run_path(str(Path(__file__).with_name("coder-browser.py")))
        self.env = self.helper["main"].__globals__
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

    def test_owner_and_template(self):
        for owner, template in [("other", "browser"), ("fixture", "development")]:
            self.env["coder"] = Mock(return_value=json.dumps([
                dict(name="test", owner_name=owner, template_name=template)
            ]))
            with self.assertRaises(RuntimeError):
                self.helper["workspace"]("test")
        with self.assertRaises(RuntimeError):
            self.helper["workspace"]("other/test")

    def test_reject_stale_tunnel(self):
        (self.root / "active").write_text("test")
        with self.assertRaises(RuntimeError):
            with self.helper["active_browser"]("test"):
                self.fail("A stale marker must not permit operations")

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
