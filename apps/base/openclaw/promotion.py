"""Read-only ExternalService for the OpenClaw image ResourceSetInputProvider."""
import json
import re
import ssl
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
REPO = "ghcr.io/openclaw/openclaw"
ADAPTER = "http://router.fission.svc.cluster.local/openclaw/release"
RELEASES = "https://api.github.com/repos/openclaw/openclaw/releases/tags/v"


class Blocked(ValueError):
    """Fixed diagnostic safe to include in controller logs."""


def fetch(url, **kwargs):
    with urlopen(url, timeout=15, **kwargs) as response:
        return json.load(response)


def cluster(api, resource):
    namespace = (ACCOUNT / "namespace").read_text().strip()
    url = f"https://kubernetes.default.svc/apis/{api}/namespaces/{namespace}/{resource}"
    token = (ACCOUNT / "token").read_text().strip()
    return fetch(Request(url, headers={"Authorization": f"Bearer {token}"}),
                 context=ssl.create_default_context(cafile=str(ACCOUNT / "ca.crt")))


def condition(obj, name):
    return next(c for c in obj["status"]["conditions"] if c["type"] == name)


def healthy(obj, name):
    return (obj["metadata"]["generation"] == obj["status"]["observedGeneration"]
            and condition(obj, name)["status"] == "True")


def backup_ok(backups, snapshots, now):
    jobs = [b for b in backups if any(
        o["kind"] == "Schedule" and o["name"] == "openclaw-backup"
        for o in b["metadata"].get("ownerReferences", []))]
    if not jobs:
        return False
    latest = max(jobs, key=lambda b: b["metadata"]["creationTimestamp"])
    start = datetime.fromisoformat(latest["metadata"]["creationTimestamp"])
    done = condition(latest, "Completed")
    finish = datetime.fromisoformat(done["lastTransitionTime"])
    return (done["status"] == "True" and done["reason"] == "Succeeded"
            and timedelta() <= now - start <= timedelta(hours=8)
            and any(start <= datetime.fromisoformat(s["spec"]["date"]) <= finish <= now
                    and any(p.endswith("/openclaw-home-pvc") for p in s["spec"]["paths"])
                    for s in snapshots))


def version(tag):
    if not re.fullmatch(r"\d{4}\.\d{1,2}\.\d+(-\d+)?", tag):
        raise Blocked("invalid version")
    return tuple(map(int, re.split(r"[.-]", tag)))


def select(now):
    deploy = cluster("apps/v1", "deployments/openclaw")
    release = cluster("helm.toolkit.fluxcd.io/v2", "helmreleases/openclaw")
    if not (healthy(release, "Ready") and healthy(deploy, "Available")
            and all(deploy["status"].get(k) == 1 for k in
                    ("replicas", "availableReplicas", "updatedReplicas", "readyReplicas"))):
        raise Blocked("rollout not ready")
    gateway = next(c for c in deploy["spec"]["template"]["spec"]["containers"]
                   if c["name"] == "gateway")
    image, digest = gateway["image"].split("@")
    repo, tag = image.rsplit(":", 1)
    if repo != REPO or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise Blocked("invalid deployed image")
    current = dict(id="openclaw-stable", repository=repo, tag=tag, digest=digest)
    rollout = datetime.fromisoformat(condition(deploy, "Progressing")["lastUpdateTime"])
    available = datetime.fromisoformat(condition(deploy, "Available")["lastTransitionTime"])
    if now - rollout < timedelta(days=7) or now - available < timedelta(minutes=10):
        return current, "cooldown"

    candidate, = fetch(ADAPTER)["inputs"]
    if (candidate["repository"] != REPO or candidate["id"] != current["id"]
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", candidate["digest"])):
        raise Blocked("invalid candidate")
    if version(candidate["tag"]) <= version(tag):
        return current, "no newer version"
    info = fetch(RELEASES + candidate["tag"])
    if info["draft"] or info["prerelease"] or info["tag_name"] != "v" + candidate["tag"]:
        raise Blocked("release mismatch")
    if now - datetime.fromisoformat(info["published_at"]) < timedelta(hours=72):
        return current, "release too recent"
    if not backup_ok(cluster("k8up.io/v1", "backups")["items"],
                     cluster("k8up.io/v1", "snapshots")["items"], now):
        raise Blocked("backup unverified")
    return candidate, "eligible"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/release":
            self.send_error(404)
            return
        try:
            image, decision = select(datetime.now(timezone.utc))
        except Blocked as error:
            print("promotion blocked", str(error), flush=True)
            self.send_error(503)
            return
        except Exception as error:
            # Never include upstream responses or Kubernetes data in diagnostics.
            print("promotion blocked", type(error).__name__, flush=True)
            self.send_error(503)
            return
        print(decision, image["tag"], flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(json.dumps({"inputs": [image]}).encode())


if __name__ == "__main__":
    HTTPServer(("", 8080), Handler).serve_forever()
