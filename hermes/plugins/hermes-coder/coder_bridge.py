"""Portable Coder CLI bridge. Keep one lease per runtime and one writer per grant."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

import requests

SETTINGS = Path(os.environ.get("CODER_BRIDGE_SETTINGS", "/etc/hermes-coder"))
SEED = Path(os.environ.get("CODER_BRIDGE_SEED", "/var/run/hermes-coder"))
STATE = Path(os.environ.get("CODER_BRIDGE_STATE", Path.home() / ".coder-browser"))
CODER = os.environ.get("CODER_BRIDGE_CLI", "/opt/coder-client/coder")
ENDPOINT = "http://127.0.0.1:19222"
MAX_BYTES = 64 * 1024 * 1024


def read(directory, name):
    path = directory / name
    if not path.is_file() or not (value := path.read_text().strip()):
        raise RuntimeError(f"Missing Coder setting: {name}")
    return value


def access_token(url, *, idle=False):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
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
    # Avoid exposing other host credentials to the CLI or printing its environment.
    command = [CODER, *args]
    if tunnel:
        return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = subprocess.run(command, stderr=subprocess.DEVNULL, env=env, check=False, timeout=180, **kwargs)
    if result.returncode:
        raise RuntimeError(f"Coder {args[0]} failed ({result.returncode})")
    return result.stdout


def workspace(name, template="browser"):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", name):
        raise RuntimeError("Specify a workspace name without an owner")
    rows = json.loads(coder("list", "--search", f"owner:me name:{name}", "-o", "json",
                            stdout=subprocess.PIPE))
    for row in rows:
        if (row["name"] == name and row["owner_name"] == read(SETTINGS, "coder-owner")
                and row["template_name"] == template):
            return row["id"], row["latest_build"]["id"], row["latest_build"]["status"]
    raise RuntimeError("Expected the requested workspace and template owned by the configured identity")


def transition(name, uid, action):
    # The interactive CLI also queries organization membership. The build API
    # accepts existing parameters with only workspace access + operation.
    target = {"start": "running", "stop": "stopped"}[action]
    url = read(SETTINGS, "coder-url").rstrip("/")
    response = requests.post(f"{url}/api/v2/workspaces/{uid}/builds",
                             headers={"Coder-Session-Token": access_token(url)},
                             json={"transition": action}, timeout=20, allow_redirects=False)
    if response.status_code != 201:
        raise RuntimeError(f"Coder {action} failed (HTTP {response.status_code})")
    build = response.json()["id"]
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        current, latest, status = workspace(name)
        if (current, latest) != (uid, build) or status in ("failed", "canceled", "deleted"):
            raise RuntimeError("Workspace build changed or failed")
        if status == target:
            return build
        time.sleep(2)
    raise RuntimeError("Workspace build timed out")


def renew():
    access_token(read(SETTINGS, "coder-url").rstrip("/"), idle=True)


@contextmanager
def connect(name):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / "tunnel.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        uid, build, status = workspace(name)
        if status not in ("running", "stopped"):
            raise RuntimeError(f"Workspace is {status}")
        if status == "stopped":
            build = transition(name, uid, "start")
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
            yield uid, build, process
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            # A user may have restarted the same workspace during handoff.
            if status == "stopped" and workspace(name) == (uid, build, "running"):
                transition(name, uid, "stop")


@contextmanager
def download_channel():
    """Keep the CDP client alive so Chromium retains the download directory."""
    from websockets.sync.client import connect as websocket

    with requests.Session() as client:
        client.trust_env = False
        url = client.get(ENDPOINT + "/json/version", timeout=5,
                         allow_redirects=False).json()["webSocketDebuggerUrl"]
    if urlsplit(url).netloc != urlsplit(ENDPOINT).netloc or urlsplit(url).scheme != "ws":
        raise RuntimeError("Unexpected browser endpoint")
    with websocket(url, proxy=None, open_timeout=5, close_timeout=3) as channel:
        channel.send(json.dumps({"id": 1, "method": "Browser.setDownloadBehavior",
                                 "params": {"behavior": "allow", "downloadPath": "/exchange/downloads"}}))
        reply = json.loads(channel.recv(timeout=5))
        if reply.get("id") != 1 or "result" not in reply:
            raise RuntimeError("Cannot configure browser downloads")
        yield channel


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
        return remote
    if action == "download":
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
        return str(local)
    raise ValueError("Unknown transfer direction")
