"""One installation token per Git operation. Only Git's cache receives it via stdin."""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import shlex
import subprocess
import time

import requests

from . import coder_bridge as bridge, ssh_proxy

SCHEMA = {
    "name": "coder_git",
    "description": ("Run authenticated Git. Omit workspace and directory for mapped Kanban projects. Directory is a "
                    "single folder relative to workspace home. Clone a new directory, fetch one "
                    "origin tracking ref without checkout, or push a clean feature branch at its "
                    "exact 40-character HEAD after publication is authorized. No force or merge."),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["clone", "fetch", "push"]},
            "workspace": {"type": "string", "description": "Workspace name or owner/name"},
            "repository": {"type": "string", "description": "GitHub owner/name without .git"},
            "directory": {"type": "string"},
            "branch": {"type": "string"},
            "workflows": {"type": "boolean", "description": "Only for explicitly approved workflow pushes in enabled projects."},
            "sha": {"type": "string", "description": "Required for push"},
        },
        "required": ["action", "repository", "branch"],
        "additionalProperties": False,
    },
}


class Refused(Exception):
    pass


def validate(action, repository, directory, branch, sha):
    name = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}"
    if not (re.fullmatch(name + "/" + name, repository) and re.fullmatch(name, directory)
            and not repository.endswith(".git") and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]{0,199}", branch)
            and all(part and not part.startswith(".") and not part.endswith((".", ".lock"))
                    and ".." not in part for part in branch.split("/"))):
        raise Refused("Invalid repository, directory or branch")
    if action not in ("clone", "fetch", "push"):
        raise Refused("Unknown operation")
    if action == "push" and (branch.lower() in ("main", "master") or not re.fullmatch("[a-f0-9]{40}", sha)):
        raise Refused("Push requires a feature branch and its exact HEAD")


def app_credentials():
    from hermes_cli.mcp_config import _get_mcp_servers
    import jwt

    args = _get_mcp_servers()["github"]["args"]

    def option(flag):
        return args[args.index(flag) + 1]

    now = int(time.time())
    signed = jwt.encode({"iss": option("--app-id"), "iat": now - 60, "exp": now + 480},
                        Path(option("--app-private-key-path")).read_bytes(), algorithm="RS256")
    return int(option("--app-installation-id")), signed


@contextmanager
def installation(repository, write, workflows=False):
    installation_id, signed = app_credentials()
    root = "https://api.github.com"
    permission = "write" if write else "read"
    requested = {"contents": permission}
    if workflows:
        requested["workflows"] = "write"
    with requests.Session() as api:
        api.trust_env = False
        response = api.post(f"{root}/app/installations/{installation_id}/access_tokens",
                            headers={"Authorization": "Bearer " + signed},
                            json={"repositories": [repository.split("/")[1]],
                                  "permissions": requested},
                            allow_redirects=False, timeout=15)
        if response.status_code != 201:
            raise Refused(f"GitHub token issuance failed ({response.status_code})")
        grant = response.json()
        token = grant["token"]
        api.headers["Authorization"] = "Bearer " + token
        try:
            permissions = grant["permissions"]
            if (any(permissions.get(k) != v for k, v in requested.items())
                    or set(permissions) - set(requested) - {"metadata"}):
                raise Refused("Unexpected GitHub permissions")
            info = api.get(f"{root}/repos/{repository}", allow_redirects=False, timeout=15)
            if info.status_code != 200 or info.json()["full_name"].lower() != repository.lower():
                raise Refused("Cannot verify repository")
            if [r["id"] for r in grant["repositories"]] != [info.json()["id"]]:
                raise Refused("Unexpected repository scope")
            yield token, info.json()["default_branch"]
        finally:
            try:
                revoked = api.delete(root + "/installation/token", allow_redirects=False, timeout=15)
                revoked.raise_for_status()
                if revoked.status_code != 204:
                    raise Refused("Unexpected response")
            except Exception:
                raise Refused("Token revocation unconfirmed. Verify remote state before retrying.") from None


# Keep authenticated network operations outside the checkout: its Git config
# must not rewrite URLs or select additional credential helpers or hooks.
REMOTE = r"""
set -eu
umask 077
action=$1 repo=$2 dir=$3 branch=$4 sha=$5
url=https://github.com/$repo.git
dest=$HOME/$dir
ref=refs/heads/$branch
test ! -L "$dest"
tmp=$(mktemp -d)
sock=$tmp/socket
trap 'git credential-cache --socket="$sock" exit || true; rm -rf -- "$tmp"' EXIT
cd "$tmp"
export HOME=$tmp GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false
network_git() {
    git -c credential.helper= -c "credential.helper=cache --timeout=180 --socket=$sock" \
        -c credential.useHttpPath=true -c http.followRedirects=false -c core.hooksPath=/dev/null "$@"
}
network_git credential approve
if [ "$action" = clone ]; then
    test ! -e "$dest"
else
    test "$(git -C "$dest" remote get-url origin)" = "$url"
fi
git init -q --bare staging
if [ "$action" = push ]; then
    test "$(git -C "$dest" branch --show-current)" = "$branch"
    test "$(git -C "$dest" rev-parse HEAD)" = "$sha"
    test -z "$(git -C "$dest" status --porcelain)"
    git -C staging fetch -q --no-tags "$dest" "$ref" </dev/null
    test "$(git -C staging rev-parse FETCH_HEAD)" = "$sha"
fi
case "$action" in
    clone)
        network_git clone -q --single-branch -b "$branch" "$url" "$dest"
        git -C "$dest" remote set-url --push origin DISABLED
        git -C "$dest" rev-parse HEAD ;;
    fetch)
        network_git -C staging fetch -q --no-tags "$url" "$ref:$ref"
        git -C "$dest" -c core.hooksPath=/dev/null fetch -q --no-tags "$tmp/staging" "$ref:refs/remotes/origin/$branch"
        git -C "$dest" rev-parse "refs/remotes/origin/$branch" ;;
    push)
        network_git -C staging push "$url" "$sha:$ref"
        network_git ls-remote --exit-code "$url" "$ref" | cut -f1 ;;
esac
"""


def run(workspace, action, repository, directory, branch, sha="", workflows=False):
    validate(action, repository, directory, branch, sha)
    if action != "push":
        sha = ""
    owner = bridge.current()["owner"]
    workspace = workspace.removeprefix(owner + "/")
    targets = json.loads((bridge.STATE / "workspaces.json").read_text())
    target = targets.get(workspace)
    if not target or target["owner"] != owner:
        raise Refused("Workspace not configured")
    uid, build, status = bridge.workspace(workspace, target["template"])
    if uid != target["id"] or status != "running":
        raise Refused("Check workspace identity and running state")
    command = shlex.join(["sh", "-c", REMOTE, "git", action, repository, directory, branch, sha])
    with installation(repository, action == "push", workflows) as (token, default):
        if action == "push" and branch == default:
            raise Refused("Default branch push forbidden")
        credential = f"protocol=https\nhost=github.com\npath={repository}.git\nusername=x-access-token\npassword={token}\n\n"
        host = workspace + ".main" if target.get("ssh_agents") else workspace
        result = bridge.coder("ssh", "--disable-autostart", host, "--", command,
                              input=credential.encode(), stdout=subprocess.PIPE)
    head = result.decode().strip()
    if not re.fullmatch("[a-f0-9]{40}", head) or (action == "push" and head != sha):
        raise Refused("Unconfirmed SHA. Inspect remote state.")
    if bridge.workspace(workspace, target["template"]) != (uid, build, status):
        raise Refused("Workspace changed. Inspect remote state.")
    return {"action": action, "branch": branch, "sha": head}


def handle(args, **kwargs):
    try:
        args = dict(args)
        mapping = ssh_proxy.route(bridge)
        if args.get("workflows") and not (mapping and args["action"] == "push"
                                         and mapping[3].get("allow_workflows") is True):
            raise Refused("Workflow push is not enabled for this project")
        if mapping:
            _, name, item, spec = mapping
            if (args.get("workspace", name) not in (name, item["owner"] + "/" + name)
                    or args["repository"] != spec["repository"]
                    or args.get("directory", spec["directory"]) != spec["directory"]):
                raise Refused("Git target does not match the assigned project")
            args.update(workspace=name, directory=spec["directory"])
            validate(args["action"], args["repository"], spec["directory"], args["branch"], args.get("sha", ""))
            ssh_proxy.ensure_running(bridge, name, item)
        elif not args.get("workspace") or not args.get("directory"):
            raise Refused("Specify workspace and directory")
        return json.dumps(run(**args))
    except Refused as exc:
        return json.dumps({"error": str(exc)})
    except Exception as exc:
        return json.dumps({"error": type(exc).__name__, "hint": "Check workspace, grant, branch and remote state."})
