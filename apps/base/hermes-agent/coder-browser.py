#!/opt/hermes/.venv/bin/python -I
"""Single active Coder browser for the Hermes gateway. Never print OAuth grants."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import requests

SETTINGS = Path("/etc/hermes-coder")
SEED = Path("/var/run/hermes-coder")
STATE = Path("/opt/data/.coder-browser")
CODER = "/opt/coder-client/coder"
ENDPOINT = "http://127.0.0.1:19222"
MAX_BYTES = 64 * 1024 * 1024


def read(directory, name):
    path = directory / name
    if not path.is_file() or not (value := path.read_text().strip()):
        raise RuntimeError(f"Missing Coder setting: {name}")
    return value


def access_token(url, *, idle=False):
    client = read(SETTINGS, "coder-client-id")
    if urlsplit(url).scheme != "https":
        raise RuntimeError("Coder requires HTTPS")
    with (STATE / "rotation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = STATE / "grant.json"
        grant = json.loads(path.read_text()) if path.exists() else {}
        if grant and (grant["client"] != client or grant["url"] != url):
            raise RuntimeError("Reauthorize the changed Coder client before use")
        now = time.time()
        # A long pause between tasks must not let the refresh grant expire.
        if idle and grant.get("renew_after", 0) > now:
            return
        if not idle and grant.get("expires", 0) > now + 300:
            return grant["access"]
        response = requests.post(url + "/oauth2/tokens", data={
            "grant_type": "refresh_token", "client_id": client,
            "client_secret": read(SEED, "client-secret"),
            "refresh_token": grant.get("refresh") or read(SEED, "refresh-token"),
        }, timeout=10, allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f"OAuth refresh failed (HTTP {response.status_code})")
        result = response.json()
        if not result.get("access_token") or not result.get("refresh_token") or int(result["expires_in"]) <= 0:
            raise RuntimeError("Invalid OAuth response")
        with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as tmp:
            json.dump(dict(client=client, url=url, renew_after=now + 7 * 86400, access=result["access_token"],
                           refresh=result["refresh_token"], expires=now + int(result["expires_in"])), tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
        return result["access_token"]


def coder(*args, tunnel=False, **kwargs):
    url = read(SETTINGS, "coder-url").rstrip("/")
    env = {"HOME": str(STATE), "PATH": os.defpath, "CODER_URL": url,
           "CODER_SESSION_TOKEN": access_token(url)}
    # Avoid exposing other Hermes credentials to the CLI or printing its environment.
    command = [CODER, *args]
    if tunnel:
        return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = subprocess.run(command, env=env, check=False, timeout=180, **kwargs)
    if result.returncode:
        raise RuntimeError(f"Coder {args[0]} failed ({result.returncode})")
    return result.stdout


def workspace(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", name):
        raise RuntimeError("Specify a workspace name without an owner")
    rows = json.loads(coder("list", "--search", f"owner:me name:{name}", "-o", "json",
                            stdout=subprocess.PIPE))
    for row in rows:
        if (row["name"] == name and row["owner_name"] == read(SETTINGS, "coder-owner")
                and row["template_name"] == "browser"):
            return row["id"], row["latest_build"]["id"], row["latest_build"]["status"]
    raise RuntimeError("Expected a browser workspace owned by the configured identity")


@contextmanager
def active_browser(name):
    # A previous pod can leave state on the PVC but cannot hold a kernel lock.
    with (STATE / "tunnel.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            active = STATE / "active"
            session = json.loads(active.read_text()) if active.exists() else {}
            if session.get("name") == name:
                yield active, session
                return
        raise RuntimeError("No matching active browser")


def connect(name):
    with (STATE / "tunnel.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        active = STATE / "active"
        active.unlink(missing_ok=True)
        uid, build, status = workspace(name)
        if status not in ("running", "stopped"):
            raise RuntimeError(f"Workspace is {status}")
        if status == "stopped":
            coder("start", name, "-y", stdout=subprocess.DEVNULL)
            started_uid, build, current = workspace(name)
            if started_uid != uid or current != "running":
                raise RuntimeError("Unexpected workspace after start")
        process = None
        try:
            process = coder("port-forward", "--disable-autostart", name, "--tcp",
                            "127.0.0.1:19222:9222", tunnel=True)
            with requests.Session() as session:
                session.trust_env = False
                for _ in range(60):
                    if process.poll() is not None:
                        raise RuntimeError("CDP tunnel exited")
                    try:
                        response = session.get(ENDPOINT + "/json/version", timeout=1, allow_redirects=False)
                        if response.status_code == 200 and response.json().get("webSocketDebuggerUrl"):
                            break
                    except requests.RequestException:
                        pass
                    time.sleep(1)
                else:
                    raise RuntimeError("CDP did not become ready")
            if process.poll() is not None:
                raise RuntimeError("CDP tunnel exited")
            active.write_text(json.dumps(dict(name=name, uid=uid, build=build)))
            print(f"Connected to {name}", flush=True)
            deadline = time.monotonic() + 1800
            while active.exists() and time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("CDP tunnel disconnected")
                time.sleep(1)
        finally:
            active.unlink(missing_ok=True)
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            # A user may have restarted the same workspace during handoff.
            if status == "stopped" and workspace(name) == (uid, build, "running"):
                coder("stop", name, "-y", stdout=subprocess.DEVNULL)


def transfer(name, action, local, filename):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", filename):
        raise RuntimeError("Expected a simple filename")
    ssh = ["ssh", "--disable-autostart", name, "--"]
    if action == "upload":
        if not local.is_file() or local.is_symlink() or local.stat().st_size > MAX_BYTES:
            raise RuntimeError("Expected a regular file up to 64 MiB")
        remote = "/exchange/uploads/" + filename
        with local.open("rb") as source:
            coder(*ssh, f"umask 077; set -C; cat > {remote}", stdin=source)
        print(remote)
    else:
        remote = "/exchange/downloads/" + filename
        # Both endpoints refuse overwrites. Limit the stream even if a file grows.
        with local.open("xb") as dest:
            try:
                coder(*ssh, f"test -f {remote} && test ! -L {remote} && "
                      f"head -c {MAX_BYTES + 1} {remote}", stdout=dest)
                if dest.tell() > MAX_BYTES:
                    raise RuntimeError("Download exceeds 64 MiB")
            except BaseException:
                local.unlink(missing_ok=True)
                raise
        print(local)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["connect", "status", "close", "upload", "download", "cdp", "renew"])
    parser.add_argument("workspace", nargs="?")
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    os.umask(0o077)
    STATE.mkdir(mode=0o700, exist_ok=True)
    if args.action == "renew":
        access_token(read(SETTINGS, "coder-url").rstrip("/"), idle=True)
        return
    name = args.workspace
    if not name:
        parser.error("Supply the workspace name")
    if args.action == "connect":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
        return connect(name)
    if args.action in ("upload", "download") and not args.file:
        parser.error("Supply the local file and optionally a remote basename")
    with active_browser(name) as (active, session):
        if args.action != "close":
            if workspace(name) != (session["uid"], session["build"], "running"):
                raise RuntimeError("Workspace changed, close the session and reconnect")
        operate(args, active)


def operate(args, active):
    name = args.workspace
    if args.action == "close":
        active.unlink()
    elif args.action == "status":
        print(f"Connected to {name}")
    elif args.action == "cdp":
        # Limit the override to this invocation, leaving other Hermes sessions alone.
        os.environ["BROWSER_CDP_URL"] = ENDPOINT
        sys.path.insert(0, "/opt/hermes")
        from tools.browser_cdp_tool import browser_cdp
        from tools.browser_session_cdp import get_cdp_override_raw
        if get_cdp_override_raw() != ENDPOINT:
            raise RuntimeError("Unexpected CDP configuration")
        request = json.load(sys.stdin)
        print(browser_cdp(request["method"], request.get("params"), target_id=request.get("target_id")))
    else:
        transfer(name, args.action, args.file, args.name or args.file.name)


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        sys.exit("Another browser task is active")
    except RuntimeError as error:
        sys.exit(str(error))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"Browser operation failed: {type(error).__name__}")
