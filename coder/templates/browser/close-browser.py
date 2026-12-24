"""Ask Chromium to flush the profile before Kubernetes terminates Selkies."""

import json
import time
from pathlib import Path
from urllib.request import urlopen


def devtools(path):
    with urlopen("http://127.0.0.1:9222/json/" + path, timeout=2) as response:
        return response.read()


# SIGTERM alone can lose cookies written in the last few seconds. Closing
# the last tab normally lets Chromium finish writes and release its lock.
deadline = time.monotonic() + 25
try:
    for tab in json.loads(devtools("list")):
        if time.monotonic() >= deadline:
            break
        if tab["type"] == "page":
            devtools("close/" + tab["id"])
except OSError:
    # CDP also disappears when the user has already closed the window.
    pass

lock = Path("/config/browser-profile/SingletonLock")
while lock.is_symlink() and time.monotonic() < deadline:
    time.sleep(0.25)
