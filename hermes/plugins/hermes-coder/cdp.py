"""Invoke the native guard and CDP client in a short-lived, endpoint-local process."""
import json
import os
import sys


def cdp_endpoint():
    # The isolated helper starts without the gateway's legacy import aliases.
    try:
        from browser.session_cdp import get_cdp_override_raw
    except ModuleNotFoundError as exc:
        if exc.name not in ("browser", "browser.session_cdp"):
            raise
        from tools.browser_session_cdp import get_cdp_override_raw
    return get_cdp_override_raw()


if __name__ == "__main__":
    sys.path.insert(0, "/opt/hermes")
    from tools.browser_cdp_tool import browser_cdp

    if cdp_endpoint() != os.environ["BROWSER_CDP_URL"]:
        sys.exit("Unexpected browser endpoint")
    args = json.load(sys.stdin)
    print(browser_cdp(args["method"], args.get("params"), target_id=args.get("target_id")))
