"""Narrow profile-local tools for the official Paperclip Task Bridge."""
import json
import shutil
import subprocess

from .assignment import ROOT, assignment, read, session_key


def submission(args, **kwargs):
    try:
        config, row = assignment(session_key())
        peer = config["author"] if config["role"] == "reviewer" else config["reviewer"]
        comments = read(config, row["id"] + "/comments")
        evidence = [c for c in comments if c.get("authorAgentId") == peer
                    and c.get("createdByRunId") and not c.get("deletedAt")]
        latest = max(evidence, key=lambda c: c["createdAt"], default={})
        return json.dumps({"task": row["identifier"], "peer_comment": latest.get("body")})
    except Exception as exc:
        return json.dumps({"error": type(exc).__name__})


def report(args, **kwargs):
    try:
        config, row = assignment(session_key(), args["run_id"])
        status = args["status"]
        comment = args["comment"].strip()
        review = config["role"] == "reviewer"
        allowed = ("done", "changes_requested") if review else ("done", "blocked")
        if status not in allowed or not 1 <= len(comment) <= 1000:
            return '{"error":"Invalid disposition or missing evidence"}'
        # Paperclip records an active reviewer's in_progress as a return for changes.
        target = "in_progress" if status == "changes_requested" else status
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
            return json.dumps({"error": "Report refused", "http": json.loads(result.stderr).get("status")})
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
    for name, handler, description, fields in [
        ("paperclip_submission", submission, "Read the latest peer evidence or feedback on this assignment.", {}),
        ("paperclip_report", report, "Report once per active Paperclip run. Developer done submits to review if configured. Reviewer done accepts, changes_requested returns to author.", {
            "run_id": {"type": "string", "description": "Current Paperclip Run ID"},
            "status": {"type": "string", "enum": ["done", "blocked", "changes_requested"]},
            "comment": {"type": "string", "description": "Evidence or actionable feedback, no secrets, max 1000 characters"},
        }),
    ]:
        schema = {"name": name, "description": description, "parameters": {
            "type": "object", "additionalProperties": False, "properties": fields, "required": list(fields)}}
        ctx.register_tool(name=name, toolset="paperclip-report", schema=schema,
                          handler=handler, default_platforms=("api_server",), strict_args=True)
