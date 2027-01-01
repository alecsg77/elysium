"""Open a Coder stdio channel to the exact build selected by the terminal."""
import importlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import subprocess
from contextlib import closing
import time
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


def task_project():
    """Only trust the dispatcher's task record, never a project in prompt text."""
    task = os.environ.get("HERMES_KANBAN_TASK")
    if not task:
        # Optional sibling plugin, loaded only from this profile's installed code.
        home = Path(__file__).resolve().parents[2]
        if (home / ".paperclip/bridge.json").is_file():
            from runpy import run_path
            resolver = home / "plugins/paperclip-report/assignment.py"
            return run_path(str(resolver))["project"]()
        return None
    db = Path(os.environ["HERMES_KANBAN_DB"]).as_uri()
    with closing(sqlite3.connect(db + "?mode=ro", uri=True)) as conn:
        row = conn.execute("SELECT project_id FROM tasks WHERE id=?", (task,)).fetchone()
    if not row or not row[0]:
        raise RuntimeError("An assigned Kanban project is required")
    return row[0]


def route(bridge, project=None):
    targets = json.loads((bridge.STATE / "workspaces.json").read_text())
    if not any("projects" in item for item in targets.values()):
        if (bridge.STATE.parent / ".paperclip/bridge.json").is_file():
            raise RuntimeError("Paperclip requires explicit project mappings")
        return None
    project = project or task_project()
    matches = [(name, item, item["projects"][project]) for name, item in targets.items()
               if project and project in item.get("projects", {})]
    if len(matches) != 1:
        raise RuntimeError("Expected one approved Kanban project mapping")
    name, item, spec = matches[0]
    agent = spec["agent"]
    if (not re.fullmatch(r"[a-z0-9][a-z0-9-]*", agent) or agent == "main"
            or agent not in item.get("ssh_agents", {}) or not item.get("ssh_user")
            or item["owner"] != bridge.current()["owner"]):
        raise RuntimeError("Invalid project environment")
    return project, name, item, spec


def resume_container(bridge, name, directory):
    # Match the existing Dev Container by its standard local-folder label.
    # "devcontainer up" can run initializeCommand from an unreviewed checkout.
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}", directory):
        raise RuntimeError("Invalid project directory")
    command = (
        'set -eu; set -- $(docker ps --all --quiet --no-trunc '
        f'--filter "label=devcontainer.local_folder=$HOME/{directory}"); '
        '[ "$#" -eq 1 ] || exit 1; '
        'case $(docker inspect -f "{{.State.Status}}" "$1") in '
        'running) ;; exited|created) docker start "$1" ;; *) exit 1 ;; esac'
    )
    bridge.coder("ssh", "--disable-autostart", "--wait=yes", name + ".main", "--",
                 command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def ensure_running(bridge, name, item, agent="main", directory=None):
    """Serialize starts across workers, and bind to the resulting build before SSH."""
    with bridge.locked("start-" + str(UUID(item["id"])) + ".lock"):
        deadline = time.monotonic() + 180
        while True:
            uid, build, status = bridge.workspace(name, item["template"])
            if uid != item["id"]:
                raise RuntimeError("Workspace identity changed")
            if status == "running":
                break
            if status == "stopped":
                build = bridge.transition(name, uid, "start", item["template"])
                break
            if status not in ("pending", "starting") or time.monotonic() >= deadline:
                raise RuntimeError("Workspace not ready")
            time.sleep(2)
        if directory is not None:
            if bridge.workspace(name, item["template"]) != (uid, build, "running"):
                raise RuntimeError("Workspace changed before container selection")
            resume_container(bridge, name, directory)

    # A running parent may still be discovering its Dev Containers. Probe before
    # Hermes starts its short SSH handshake timeout, never a different agent.
    deadline = time.monotonic() + 90
    while True:
        if bridge.workspace(name, item["template"]) != (uid, build, "running"):
            raise RuntimeError("Workspace changed during startup")
        try:
            bridge.coder("ssh", "--disable-autostart", "--wait=yes", name + "." + agent,
                         "--", "true", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         timeout=12)
            return build
        except (RuntimeError, subprocess.TimeoutExpired):
            if time.monotonic() >= deadline:
                raise RuntimeError("Coder agent not ready") from None
            time.sleep(3)


def destination(bridge, agent="", *, project=None, start=False):
    mapping = route(bridge, project)
    if mapping:
        _, name, item, spec = mapping
        if agent != spec["agent"]:
            raise RuntimeError("Agent does not match the assigned project")
    else:
        if project:
            raise RuntimeError("Project mapping removed")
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
    if start and mapping:
        build = ensure_running(bridge, name, item, agent, spec["directory"])
    else:
        uid, build, status = bridge.workspace(name, item["template"])
        if uid != item["id"] or status != "running":
            raise RuntimeError("Check workspace identity and running state")
    target = name + "." + (agent or "main") if agents else name
    return target, user, str(UUID(build))


def connect(bridge, expected, project=None):
    if destination(bridge, expected[0].partition(".")[2], project=project) != expected:
        raise RuntimeError("Workspace changed, reconnect from a fresh terminal")
    bridge.coder("ssh", "--disable-autostart", "--stdio", expected[0], stdio_proxy=True)


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parent))
    bridge = importlib.import_module(directory.name + ".coder_bridge")
    bridge.STATE = Path(sys.argv[1])
    connect(bridge, tuple(sys.argv[2:5]), *sys.argv[5:])
