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

    def test_blocked_has_bound_recovery_owner(self):
        self.args.update(status="blocked", comment="Unavailable. Verify connectivity.")
        with patch.object(tool.requests, "patch") as send:
            send.return_value.status_code = 200
            send.return_value.json.return_value = dict(self.row, status="blocked")
            self.assertTrue(json.loads(tool.report(self.args))["confirmed"])
            call = send.call_args
            self.assertTrue(call.args[0].endswith("/api/issues/" + self.row["id"]))
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["headers"]["X-Paperclip-Run-Id"], self.run_id)
            self.assertEqual(call.kwargs["json"]["unblockDescriptor"],
                             {"owner": {"agentId": "dev"}, "action": self.args["comment"]})
            send.return_value.status_code = 422
            self.assertEqual(json.loads(tool.report(self.args))["http"], 422)
            self.reviewer()
            self.assertIn("error", json.loads(tool.report(self.args)))
            self.assertEqual(send.call_count, 2)
        self.invoke.assert_not_called()

    def test_no_secret_or_retry_on_helper_error(self):
        helper = self.invoke.return_value
        helper.returncode = 1
        helper.stderr = "private"
        for stdout, expected in [('{"status":422,"details":"private"}', 422), ("", None)]:
            helper.stdout = stdout
            self.assertEqual(json.loads(tool.report(self.args)),
                             {"error": "Report refused", "http": expected})
        self.assertEqual(self.invoke.call_count, 2)

    def test_missing_run(self):
        self.args["run_id"] = None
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


class Handoff(unittest.TestCase):
    def setUp(self):
        self.dev = dict(role="developer", company="org", agent="author", reviewer="peer")
        self.source = dict(id=str(uuid4()), identifier="TEST-1", projectId="p", originId="key",
                           originKind="task_bridge", companyId="org", status="done", assigneeAgentId="peer",
                           executionState=dict(status="completed", lastDecisionOutcome="approved",
                                               returnAssignee={"agentId": "author"}))
        current = dict(identifier="TEST-2", projectId="p", originId="key", blockedBy=[{"id": self.source["id"]}])
        self.enterContext(patch.object(tool, "assignment", return_value=(self.dev, current)))
        self.enterContext(patch.object(tool, "session_key"))
        self.comments = [dict(authorAgentId=name, body=name, createdAt="1", createdByRunId="run")
                         for name in ("author", "peer")]

    def submit(self):
        with patch.object(tool, "read", side_effect=[self.source, self.comments]):
            return json.loads(tool.submission({}))

    def test_delivery(self):
        self.assertEqual(self.submit(), dict(task="TEST-2", approved_task="TEST-1",
                                             peer_comment="peer", author_comment="author"))

    def test_mismatch_or_missing_review(self):
        for key in ("companyId", "originId", "projectId", "status", "assigneeAgentId", "originKind"):
            with patch.dict(self.source, {key: "wrong"}):
                self.assertIn("error", self.submit())
        with patch.dict(self.source["executionState"], lastDecisionOutcome="changes_requested"):
            self.assertIn("error", self.submit())
        self.comments[1]["deletedAt"] = "2"
        self.assertIn("error", self.submit())


class Intake(unittest.TestCase):
    def setUp(self):
        self.args = dict(project="demo", mode="draft", request_key="one", title="Example", request="Change")
        settings = {"bridge": "bridge.json", "projects": {"demo": ["draft", "analysis"]}}
        cfg = dict(role="developer", agent="author", reviewer="peer", projects={"demo": "project"})
        self.enterContext(patch.object(Path, "read_text", side_effect=[json.dumps(settings), json.dumps(cfg)]))
        self.receipt = self.enterContext(patch.object(tool.intake, "receipt"))
        self.create = self.enterContext(patch.object(tool.intake, "create"))
        self.work = dict(identifier="TEST-1", id=str(uuid4()),
                         executionPolicy=dict(stages=[dict(type="review", participants=[dict(agentId="peer")])]))

    def test_delivery_depends_on_review(self):
        self.create.side_effect = [self.work, dict(identifier="TEST-2")]
        self.assertEqual(json.loads(tool.intake.submit(self.args)), dict(work="TEST-1", delivery="TEST-2"))
        self.assertFalse(self.receipt.call_args.args[-1])
        self.assertEqual(self.create.call_args.kwargs["blockedByIssueIds"], [self.work["id"]])

    def test_partial_failure_exposes_work_id(self):
        self.create.side_effect = [self.work, TimeoutError()]
        self.assertEqual(json.loads(tool.intake.submit(self.args)), dict(work="TEST-1", error="TimeoutError"))
        self.assertTrue(self.receipt.call_args.args[-1])

    def test_analysis_has_no_publication(self):
        self.create.return_value = self.work
        self.assertEqual(json.loads(tool.intake.submit(dict(self.args, mode="analysis"))), dict(work="TEST-1"))
        self.create.assert_called_once()

    def test_unknown_project(self):
        self.assertIn("error", json.loads(tool.intake.submit(dict(self.args, project="other"))))
        self.create.assert_not_called()
