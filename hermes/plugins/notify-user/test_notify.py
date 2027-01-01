import asyncio
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

spec = importlib.util.spec_from_file_location("notify", Path(__file__).with_name("__init__.py"))
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class NotificationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    async def test_concurrent_retry_and_replay(self):
        async def send(*args):
            await asyncio.sleep(0)
            return {"success": True, "raw_response": {"status": "sent", "sent": 1}}
        sender = AsyncMock(side_effect=send)

        async def call():
            return await plugin.deliver(self.home, sender, "release-1", "Ready")

        first, racing = await asyncio.gather(call(), call())
        self.assertEqual(first["sent"], 1)
        self.assertTrue(racing["duplicate"])
        self.assertEqual(await call(), dict(duplicate=True, status="sent", sent=1))
        sender.assert_awaited_once_with(None, "device", "Ready")

    async def test_no_evidence_or_failure(self):
        for i, response in enumerate([{"success": True}, {"error": "private"},
                                      {"success": True, "raw_response": {"status": "filtered", "sent": 0}},
                                      TimeoutError("private")]):
            sender = AsyncMock(side_effect=[response])
            args = (self.home, sender, str(i), "Ready")
            self.assertEqual(await plugin.deliver(*args), {"status": "unconfirmed", "sent": 0})
            self.assertTrue((await plugin.deliver(*args))["duplicate"])
            sender.assert_awaited_once()

    async def test_validation(self):
        sender = AsyncMock()
        for key, message in [("../key", "ok"), ("ok", " "), ("ok", "a" * 401)]:
            self.assertIn("error", await plugin.deliver(self.home, sender, key, message))
        sender.assert_not_called()
        self.assertIn("error", await plugin.deliver(self.home, None, "ok", "ok"))
