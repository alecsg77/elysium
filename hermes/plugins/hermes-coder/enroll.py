"""Operator-side OAuth bootstrap. Only pipe the one-time exchange to the intended profile."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import secrets
import sys
from urllib.parse import parse_qs, urlsplit

import requests

MCP_PATH = "/api/experimental/mcp/http"
CALLBACK = "http://127.0.0.1:17864/callback"
SCOPE = "coder:workspaces.access coder:workspaces.operate"


def origin(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Expected HTTPS origin")
    return url.rstrip("/")


def tokens(config, **fields):
    url = origin(config["url"])
    response = requests.post(url + "/oauth2/tokens", data={
        "client_id": config["client"], "client_secret": config["secret"], **fields,
    }, timeout=15, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f"Coder OAuth failed (HTTP {response.status_code})")
    result = response.json()
    if (set(result.get("scope", "").split()) != set(SCOPE.split())
            or not result.get("access_token") or not result.get("refresh_token")
            or int(result["expires_in"]) <= 0):
        raise RuntimeError("Invalid OAuth response or scopes")
    return result


def authorize(url, client, session, resource):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(32)
    response = requests.post(url + "/oauth2/authorize", headers={"Coder-Session-Token": session},
                             params=dict(client_id=client, response_type="code", redirect_uri=CALLBACK,
                                         resource=resource, scope=SCOPE, state=state, code_challenge=challenge,
                                         code_challenge_method="S256"), allow_redirects=False, timeout=15)
    target = response.headers.get("Location", "")
    values = parse_qs(urlsplit(target).query)
    if (response.status_code != 302 or not target.startswith(CALLBACK + "?")
            or values.get("state") != [state] or len(values.get("code", [])) != 1):
        raise RuntimeError("Coder refused the authorization request")
    return dict(code=values["code"][0], code_verifier=verifier, redirect_uri=CALLBACK)


def prepare(url, owner, app_name, admin, browser=False):
    def api(path, method="GET", **body):
        response = requests.request(method, url + "/api/v2/" + path,
                                    headers={"Coder-Session-Token": admin}, timeout=15,
                                    allow_redirects=False, json=body or None)
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f"Coder {method} failed (HTTP {response.status_code})")
        return response.json() if response.content else None

    user = api("users/" + requests.utils.quote(owner, safe=""))
    if user["username"] != owner or user["roles"] or user["status"] != "active":
        raise RuntimeError("Expected an active dedicated member without additional roles")
    apps = "oauth2-provider/apps"
    app = next((item for item in api(apps) if item["name"] == app_name), None)
    if app is None:
        app = api(apps, "POST", name=app_name, redirect_uris=[CALLBACK], scope=SCOPE)
    if (app["client_type"] != "confidential" or app["redirect_uris"] != [CALLBACK]
            or set(app["scope"].split()) != set(SCOPE.split())):
        raise RuntimeError("Check OAuth application type, callback and scope")
    client = app["id"]
    keys = "users/" + user["id"] + "/keys/"
    session = api(keys + "tokens", "POST", lifetime=180_000_000_000,
                  token_name="enroll-" + secrets.token_hex(6))["key"]
    try:
        exchange = authorize(url, client, session, None if browser else url + MCP_PATH)
    finally:
        api(keys + session.split("-")[0], "DELETE")
    secret = api(f"{apps}/{client}/secrets", "POST")
    return dict(purpose="browser" if browser else "mcp", url=url, owner=owner, client=client, secret=secret["client_secret_full"],
                secret_id=secret["id"], **exchange)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--git", action="store_true", help="Separate CLI grant for Git")
    mode.add_argument("--browser", action="store_true", help="Separate grant for the optional CLI")
    parser.add_argument("--url", help="Trusted HTTPS origin of the same Coder deployment")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--app", required=True)
    parser.add_argument("--config-dir", type=Path, default=Path.home() / ".config/coderv2")
    args = parser.parse_args()
    if sys.stdout.isatty():
        parser.error("Pipe directly to hermes coder setup")
    server = origin(args.url or (args.config_dir / "url").read_text().strip())
    token = (args.config_dir / "session").read_text().strip()
    try:
        bundle = prepare(server, args.owner, args.app, token, args.browser or args.git)
        if args.git:
            bundle["purpose"] = "git"
        json.dump(bundle, sys.stdout)
    except requests.RequestException:
        sys.exit("Coder enrollment request failed")
