"""Open a Coder stdio channel to the exact build selected by the terminal."""
import importlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import UUID


def destination(bridge):
    targets = json.loads((bridge.STATE / "workspaces.json").read_text())
    selected = [(name, item) for name, item in targets.items() if item.get("ssh_user")]
    if len(selected) != 1:
        raise RuntimeError("Set ssh_user on exactly one approved workspace")
    name, item = selected[0]
    user = item["ssh_user"]
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user) or bridge.current()["owner"] != item["owner"]:
        raise RuntimeError("Invalid SSH user or Coder owner")
    uid, build, status = bridge.workspace(name, item["template"])
    if uid != item["id"] or status != "running":
        raise RuntimeError("Check workspace identity and running state")
    return name, user, str(UUID(build))


def connect(bridge, expected):
    if destination(bridge) != expected:
        raise RuntimeError("Workspace changed, reconnect from a fresh terminal")
    bridge.coder("ssh", "--disable-autostart", "--stdio", expected[0], stdio_proxy=True)


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parent))
    bridge = importlib.import_module(directory.name + ".coder_bridge")
    bridge.STATE = Path(sys.argv[1])
    connect(bridge, tuple(sys.argv[2:]))
