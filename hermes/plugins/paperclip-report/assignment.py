"""Resolve a live gateway assignment without reading the model's prompt."""
import json
from pathlib import Path
from uuid import UUID

import requests


ROOT = Path(__file__).resolve().parents[2] / ".paperclip"


def read(config, path):
    response = requests.get(
        config["url"].rstrip("/") + "/api/issues/" + path,
        headers={"Authorization": "Bearer " + config["key"]["token"]},
        timeout=8, allow_redirects=False,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Paperclip read refused ({response.status_code})")
    return response.json()


def assignment(session, run=None):
    config = json.loads((ROOT / "bridge.json").read_text())
    prefix = f"paperclip:company:{config['company']}:agent:{config['agent']}:issue:"
    if not session.startswith(prefix):
        raise ValueError("Not an assigned Paperclip session")
    issue = str(UUID(session[len(prefix):]))
    row = read(config, issue)
    active = row.get("executionRunId")
    if not (active and row["id"] == issue and row["companyId"] == config["company"]
            and row["assigneeAgentId"] == config["agent"]
            and row["originKind"] == "task_bridge"
            and row["originId"] == config.get("origin", config["key"]["id"])
            and row["projectId"] in config["projects"].values()
            and row.get("checkoutRunId") in (None, active)
            and (run is None or active == str(UUID(run)))):
        raise ValueError("Untrusted or inactive assignment")
    if config["role"] == "reviewer":
        state = row.get("executionState") or {}
        if not (row["status"] == "in_review" and state.get("currentStageType") == "review"
                and (state.get("currentParticipant") or {}).get("agentId") == config["agent"]
                and (state.get("returnAssignee") or {}).get("agentId") == config["author"]
                and config["agent"] != config["author"]):
            raise ValueError("Not the active independent reviewer")
    elif config["role"] != "developer" or row["status"] != "in_progress":
        raise ValueError("Not an active implementation")
    return config, row


def session_key():
    from gateway.session_context import bound_session_key

    raw = bound_session_key()
    return raw.removeprefix(f"agent:{ROOT.parent.name}:api_server:dm:")


def project():
    session = session_key()
    if not session.startswith("paperclip:"):
        return None
    config, row = assignment(session)
    if config["role"] != "developer":
        raise ValueError("Review does not use a development terminal")
    return "pc-" + row["projectId"]
