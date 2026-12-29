"""Open a Coder stdio channel to the exact build selected by the terminal."""
import importlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import UUID


def project_agent(cwd):
    """Only explicit, canonical project directories select a sub-agent."""
    if not cwd:
        return ""
    normalized = os.path.normpath(cwd)
    if not any(path.lstrip("/").split("/")[0] == "workspaces" for path in (cwd, normalized)):
        return ""
    parts = cwd.split("/")
    if (not cwd.startswith("/workspaces/") or ".." in parts or
            not re.fullmatch(r"[a-z0-9][a-z0-9-]*", parts[2]) or parts[2] == "main"):
        raise ValueError("Specify /workspaces/<approved-agent> without traversal")
    return parts[2]


def destination(bridge, agent=""):
    targets = json.loads((bridge.STATE / "workspaces.json").read_text())
    selected = [(name, item) for name, item in targets.items() if item.get("ssh_user")]
    if len(selected) != 1:
        raise RuntimeError("Set ssh_user on exactly one approved workspace")
    name, item = selected[0]
    user = item["ssh_user"]
    agents = item.get("ssh_agents", {})
    if agent and agent != "main":
        if agent not in agents or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", agent):
            raise RuntimeError("Unapproved Dev Container agent")
        user = agents[agent]
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user) or bridge.current()["owner"] != item["owner"]:
        raise RuntimeError("Invalid SSH user or Coder owner")
    uid, build, status = bridge.workspace(name, item["template"])
    if uid != item["id"] or status != "running":
        raise RuntimeError("Check workspace identity and running state")
    target = name + "." + (agent or "main") if agents else name
    return target, user, str(UUID(build))


def connect(bridge, expected):
    if destination(bridge, expected[0].partition(".")[2]) != expected:
        raise RuntimeError("Workspace changed, reconnect from a fresh terminal")
    bridge.coder("ssh", "--disable-autostart", "--stdio", expected[0], stdio_proxy=True)


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parent))
    bridge = importlib.import_module(directory.name + ".coder_bridge")
    bridge.STATE = Path(sys.argv[1])
    connect(bridge, tuple(sys.argv[2:]))
