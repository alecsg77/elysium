"""Offline role, ownership and workflow checks."""
import importlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
tool = importlib.import_module("paperclip-report")
ctx = importlib.import_module("paperclip-report.assignment")


class Review(unittest.TestCase):
    def setUp(self):
        self.run_id = str(uuid4())
        self.cfg = dict(company="co", agent="dev", role="developer", reviewer="review",
                        projects={"demo": "project"}, url="https://example.invalid",
                        key=dict(id="source", token="synthetic"))
        self.row = dict(id=str(uuid4()), identifier="TEST-1", companyId="co", assigneeAgentId="dev",
                        projectId="project", originId="source", originKind="task_bridge",
                        status="in_progress", executionRunId=self.run_id)
        self.args = dict(status="done", comment="Verified", run_id=self.run_id)
        self.enterContext(patch.object(Path, "read_text", side_effect=lambda: json.dumps(self.cfg)))
        self.enterContext(patch.object(tool, "session_key", side_effect=lambda:
            f"paperclip:company:co:agent:{self.cfg['agent']}:issue:{self.row['id']}"))
        self.enterContext(patch.object(ctx, "read", return_value=self.row))
        self.invoke = self.enterContext(patch.object(tool.subprocess, "run"))
        self.invoke.return_value.returncode = 0

    def reply(self, status, agent):
        self.invoke.return_value.stdout = json.dumps({"issue": dict(
            self.row, status=status, assigneeAgentId=agent)})
        return json.loads(tool.report(self.args))["confirmed"]

    def reviewer(self):
        self.cfg.update(role="reviewer", agent="review", author="dev", origin="source",
                        key=dict(id="independent", token="test"))
        self.row.update(assigneeAgentId="review", status="in_review", executionState=dict(
            currentStageType="review", currentParticipant=dict(agentId="review"),
            returnAssignee=dict(agentId="dev")))

    def test_submit(self):
        self.row["executionPolicy"] = {"stages": [{"type": "review"}]}
        self.assertTrue(self.reply("in_review", "review"))
        self.assertFalse(self.reply("done", "dev"))
        self.assertFalse(self.reply("in_review", "wrong"))
        self.assertEqual(self.invoke.call_args.kwargs["env"]["PAPERCLIP_RUN_ID"], self.run_id)

    def test_stale_run_cannot_report(self):
        self.args["run_id"] = str(uuid4())
        self.assertIn("error", json.loads(tool.report(self.args)))
        self.invoke.assert_not_called()

    def test_binding_follows_the_active_issue(self):
        # A long-lived gateway may serve multiple projects from one profile.
        self.cfg["projects"]["second"] = "other-project"
        for project in self.cfg["projects"].values():
            self.row.update(projectId=project, id=str(uuid4()), executionRunId=str(uuid4()))
            self.args["run_id"] = self.row["executionRunId"]
            self.assertTrue(self.reply("done", "dev"))
            args = self.invoke.call_args
            self.assertIn(self.row["id"], args.args[0])
            self.assertEqual(args.kwargs["env"]["PAPERCLIP_RUN_ID"], self.args["run_id"])
            self.assertNotIn(self.cfg["key"]["token"], args.args[0])

    def test_foreign_session_cannot_report(self):
        with patch.object(tool, "session_key", return_value="paperclip:company:other"):
            self.assertIn("error", json.loads(tool.report(self.args)))
        self.invoke.assert_not_called()

    def test_no_review(self):
        self.assertTrue(self.reply("done", "dev"))

    def test_return_and_accept(self):
        self.reviewer()
        self.args["status"] = "changes_requested"
        self.assertTrue(self.reply("in_progress", "dev"))
        self.assertIn("in_progress", self.invoke.call_args.args[0])
        self.args["status"] = "done"
        self.assertTrue(self.reply("done", "review"))

    def test_refuse(self):
        for key in ("executionRunId", "checkoutRunId", "companyId", "originId",
                    "assigneeAgentId", "originKind", "projectId", "status"):
            with patch.dict(self.row, {key: "wrong"}):
                self.assertIn("error", tool.report(self.args))
        self.args["status"] = "changes_requested"
        self.assertIn("error", tool.report(self.args))
        self.reviewer()
        self.row["executionState"]["returnAssignee"]["agentId"] = "review"
        self.assertIn("error", tool.report(self.args))
        self.invoke.assert_not_called()

    def test_feedback(self):
        with patch.object(tool, "read", return_value=[
            dict(authorAgentId="review", createdByRunId="abc", createdAt="1", body="evidence"),
            dict(authorAgentId="other", createdByRunId="def", createdAt="2", body="ignored")]):
            self.assertEqual(json.loads(tool.submission({}))["peer_comment"], "evidence")
