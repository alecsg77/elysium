import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import promotion as gate

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
DIGEST = "sha256:" + "a" * 64


def ago(hours):
    return (NOW - timedelta(hours=hours)).isoformat()


class PromotionTest(unittest.TestCase):
    def setUp(self):
        self.ready = dict(type="Ready", status="True")
        self.available = dict(type="Available", status="True", lastTransitionTime=ago(1))
        self.progress = dict(type="Progressing", lastUpdateTime=ago(168))
        self.backup = {
            "metadata": {"creationTimestamp": ago(6), "ownerReferences": [
                {"kind": "Schedule", "name": "openclaw-backup"}]},
            "status": {"conditions": [dict(type="Completed", status="True", reason="Succeeded", lastTransitionTime=ago(4))]},
        }
        self.snap = dict(spec=dict(date=ago(5), paths=["/data/openclaw-home-pvc"]))
        self.deploy = {
            "metadata": dict(generation=1),
            "status": dict(observedGeneration=1, conditions=[self.available, self.progress],
                           replicas=1, readyReplicas=1, updatedReplicas=1, availableReplicas=1),
            "spec": {"template": {"spec": {"containers": [
                dict(name="gateway", image=f"{gate.REPO}:2026.12.9@{DIGEST}")]}}},
        }
        resources = {
            "deployments/openclaw": self.deploy,
            "helmreleases/openclaw": dict(metadata=dict(generation=1),
                                         status=dict(observedGeneration=1, conditions=[self.ready])),
            "backups": dict(items=[self.backup]), "snapshots": dict(items=[self.snap]),
        }
        self.candidate = dict(repository=gate.REPO, tag="2026.12.10", id="openclaw-stable",
                              digest="sha256:" + "b" * 64)
        self.release = dict(tag_name="v2026.12.10", draft=False, prerelease=False, published_at=ago(72))
        self.enterContext(patch.object(gate, "cluster", lambda api, name: resources[name]))
        self.enterContext(patch.object(gate, "fetch", lambda url: {"inputs": [self.candidate]}
                                       if url == gate.ADAPTER else self.release))

    def test_exact_thresholds(self):
        self.assertEqual(gate.select(NOW), (self.candidate, "eligible"))

    def test_hold_digest(self):
        for obj, key, value in [(self.progress, "lastUpdateTime", ago(167)),
                                (self.available, "lastTransitionTime", ago(0.1)),
                                (self.release, "published_at", ago(71)),
                                (self.candidate, "tag", "2026.12.8"),
                                (self.candidate, "tag", "2026.12.9")]:
            with self.subTest(value=value), patch.dict(obj, {key: value}):
                self.assertEqual(gate.select(NOW)[0]["digest"], DIGEST)

    def test_block(self):
        for obj, key, value in [(self.ready, "status", "False"),
                                (self.available, "status", "False"),
                                (self.deploy["status"], "readyReplicas", 0),
                                (self.deploy["status"], "observedGeneration", 0),
                                (self.snap["spec"], "paths", ["/data/other"]),
                                (self.snap["spec"], "date", ago(7)),
                                (self.snap["spec"], "date", ago(3)),
                                (self.backup["metadata"], "creationTimestamp", ago(9)),
                                (self.backup["status"]["conditions"][0], "reason", "Failed"),
                                (self.release, "prerelease", True),
                                (self.release, "tag_name", "v2026.12.11"),
                                (self.candidate, "digest", "invalid")]:
            with self.subTest(key=key), patch.dict(obj, {key: value}), self.assertRaises(ValueError):
                gate.select(NOW)
