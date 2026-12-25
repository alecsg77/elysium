"""Invoke the native guard and CDP client in a short-lived, endpoint-local process."""
import json
import os
import sys

if __name__ == "__main__":
    sys.path.insert(0, "/opt/hermes")
    from tools.browser_cdp_tool import browser_cdp
    from tools.browser_session_cdp import get_cdp_override_raw

    if get_cdp_override_raw() != os.environ["BROWSER_CDP_URL"]:
        sys.exit("Unexpected browser endpoint")
    args = json.load(sys.stdin)
    print(browser_cdp(args["method"], args.get("params"), target_id=args.get("target_id")))
