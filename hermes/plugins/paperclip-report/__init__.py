"""Narrow profile-local tools for the official Paperclip Task Bridge."""
import json
import shutil
import subprocess
from uuid import UUID

import requests

from . import intake
from .assignment import ROOT, assignment, read, session_key


def evidence(comments, peer):
    reports = [c for c in comments if c.get("authorAgentId") == peer
               and c.get("createdByRunId") and not c.get("deletedAt")]
    return max(reports, key=lambda c: c["createdAt"], default={}).get("body")


def submission(args, **kwargs):
    try:
        config, row = assignment(session_key())
        peer = config["author"] if config["role"] == "reviewer" else config["reviewer"]
        result = {"task": row["identifier"]}
        if config["role"] == "developer" and row.get("blockedBy"):
            blocker, = row["blockedBy"]
            source = str(UUID(blocker["id"]))
            prior = read(config, source)
            state = prior.get("executionState") or {}
            if not (prior["id"] == source and prior["companyId"] == config["company"]
                    and prior["originKind"] == "task_bridge" and prior["originId"] == row["originId"]
                    and prior["projectId"] == row["projectId"] and prior["status"] == "done"
                    and prior["assigneeAgentId"] == peer and peer != config["agent"]
                    and state.get("status") == "completed" and state.get("lastDecisionOutcome") == "approved"
                    and state["returnAssignee"]["agentId"] == config["agent"]):
                raise ValueError("No matching accepted review")
            comments = read(config, source + "/comments")
            result["author_comment"] = evidence(comments, config["agent"])
            if not result["author_comment"] or not evidence(comments, peer):
                raise ValueError("Missing evidence")
            result["approved_task"] = prior["identifier"]
        else:
            comments = read(config, row["id"] + "/comments")
        result["peer_comment"] = evidence(comments, peer)
        return json.dumps(result)
    except Exception as exc:
        return json.dumps({"error": type(exc).__name__})


def report(args, **kwargs):
    try:
        config, row = assignment(session_key(), str(UUID(args["run_id"])))
        status = args["status"]
        comment = args["comment"].strip()
        review = config["role"] == "reviewer"
        allowed = ("done", "changes_requested") if review else ("done", "blocked")
        if status not in allowed or not 1 <= len(comment) <= 1000:
            return '{"error":"Invalid disposition or missing evidence"}'
        # Paperclip records an active reviewer's in_progress as a return for changes.
        target = "in_progress" if status == "changes_requested" else status
        if target == "blocked":
            # The upstream helper has no unblockDescriptor flag. Agents may
            # name only themselves as the owner of the recovery action.
            response = requests.patch(
                config["url"].rstrip("/") + "/api/issues/" + row["id"],
                headers={"Authorization": "Bearer " + config["key"]["token"],
                         "X-Paperclip-Run-Id": row["executionRunId"]},
                json={"status": target, "comment": comment, "unblockDescriptor": {
                    "owner": {"agentId": config["agent"]}, "action": comment}},
                timeout=18, allow_redirects=False,
            )
            if response.status_code != 200:
                return json.dumps({"error": "Report refused", "http": response.status_code})
            out = response.json()
            return json.dumps({"confirmed": out["id"] == row["id"] and out["status"] == target,
                               "task": row["identifier"], "status": out["status"]})
        result = subprocess.run(
            [shutil.which("node"), "paperclip-task.mjs", "update-status",
             "--issue", row["id"], "--status", target, "--comment-file", "-"],
            cwd=ROOT / "official", input=comment, text=True, capture_output=True, timeout=18,
            env={"PAPERCLIP_API_URL": config["url"].rstrip("/") + "/api",
                 "PAPERCLIP_BRIDGE_API_KEY": config["key"]["token"],
                 "PAPERCLIP_RUN_ID": row["executionRunId"],
                 "PAPERCLIP_AGENT_ID": config["agent"], "PAPERCLIP_COMPANY_ID": config["company"]},
        )
        if result.returncode:
            # API errors are JSON on stdout. Never echo helper or server text.
            try:
                code = json.loads(result.stdout)["status"]
            except (ValueError, KeyError, TypeError):
                code = None
            return json.dumps({"error": "Report refused", "http": code if isinstance(code, int) else None})
        out = json.loads(result.stdout)["issue"]
        expected = target
        if not review and status == "done" and (row.get("executionPolicy") or {}).get("stages"):
            expected = "in_review"
        confirmed = out["id"] == row["id"] and out["status"] == expected
        if expected in ("in_review", "in_progress"):
            peer = config["reviewer"] if expected == "in_review" else config["author"]
            confirmed = confirmed and out.get("assigneeAgentId") == peer
        return json.dumps({"confirmed": confirmed, "task": out["identifier"], "status": out["status"]})
    except Exception as exc:
        return json.dumps({"error": type(exc).__name__})


def register(ctx):
    if intake.SETTINGS.is_file():
        return intake.register(ctx)
    for name, handler, description, fields in [
        ("paperclip_submission", submission, "Read the latest peer evidence or feedback on this assignment.", {}),
        ("paperclip_report", report, "Report once per active Paperclip run. Developer done submits to review if configured. Reviewer done accepts, changes_requested returns to author.", {
            "run_id": {"type": "string", "description": "Current Paperclip Run ID"},
            "status": {"type": "string", "enum": ["done", "blocked", "changes_requested"]},
            "comment": {"type": "string", "description": "Evidence or actionable feedback. For blocked include the cause and next recovery action. No secrets, max 1000 characters"},
        }),
    ]:
        schema = {"name": name, "description": description, "parameters": {
            "type": "object", "additionalProperties": False, "properties": fields, "required": list(fields)}}
        ctx.register_tool(name=name, toolset="paperclip-report", schema=schema,
                          handler=handler, default_platforms=("api_server",), strict_args=True)
