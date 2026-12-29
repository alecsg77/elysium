"""Hermes adapter. The bridge itself knows nothing about agent frameworks."""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import threading

from hermes_constants import get_hermes_home
from . import coder_bridge as bridge, mcp_setup

ROOT = Path(__file__).parent
SCHEMA = {
    "name": "coder_browser",
    "description": "Use the project's named Coder browser. Connect first, close when done. "
                   "Use a simple filename under the profile's coder-documents for file exchange.",
    "parameters": {
        "type": "object",
        "properties": {
            "workspace": {"type": "string"},
            "action": {"type": "string", "enum": ["connect", "status", "close", "cdp", "upload", "download"]},
            "filename": {"type": "string"},
            "method": {"type": "string", "description": "CDP method, e.g. Target.getTargets"},
            "params": {"type": "object"},
            "target_id": {"type": "string"},
        },
        "required": ["workspace", "action"],
        "additionalProperties": False,
    },
}


class Browser:
    def __init__(self, home):
        self.documents = home / "coder-documents"
        self.lock = threading.Lock()
        self.owner = None
        self.stack = ExitStack()

    def _close(self):
        self.owner = None
        self.stack.close()

    def unload(self):
        with self.lock:
            self._close()

    def _expire(self, process):
        with self.lock:
            if self.owner and self.process is process:
                self._close()

    def handle(self, args, session_id=None, task_id=None, **kwargs):
        identity = session_id or task_id
        if not identity:
            return json.dumps({"error": "Missing conversation identity"})
        try:
            with self.lock:
                return json.dumps(self._run(args, (identity, args["workspace"])))
        except BlockingIOError:
            return json.dumps({"error": "Another Coder browser is active"})
        except Exception as exc:
            # Never include subprocess output, OAuth payloads or network URLs.
            return json.dumps({"error": "Coder operation failed", "kind": type(exc).__name__})

    def _run(self, args, owner):
        action, name = args["action"], owner[1]
        if self.owner and self.owner != owner:
            return {"error": "Another Coder browser is active"}
        if action == "connect" and not self.owner:
            self.uid, self.build, self.process = self.stack.enter_context(bridge.connect(name))
            try:
                self.downloads = self.stack.enter_context(bridge.download_channel())
            except Exception:
                self._close()
                raise
            self.owner = owner
            timer = threading.Timer(1800, self._expire, args=(self.process,))
            timer.daemon = True
            self.stack.callback(timer.cancel)
            timer.start()
            return {"connected": name}
        if not self.owner:
            return {"error": "Connect the named browser first"}
        if action == "close":
            self._close()
            return {"closed": name}
        if (self.process.poll() is not None or self.downloads.close_code is not None
                or bridge.workspace(name) != (self.uid, self.build, "running")):
            self._close()
            return {"error": "Browser changed or disconnected. Reconnect explicitly."}
        if action in ("status", "connect"):
            return {"connected": name}
        if action in ("upload", "download"):
            filename = args["filename"]
            if self.documents.is_symlink():
                return {"error": "Invalid staging directory"}
            self.documents.mkdir(mode=0o700, exist_ok=True)
            return {"path": bridge.transfer(name, action, self.documents / filename, filename)}
        if action == "cdp":
            if args["method"] in ("Browser.setDownloadBehavior", "Page.setDownloadBehavior"):
                return {"error": "The connector manages the download directory"}
            # Never set a global endpoint or fall back to another browser.
            child = subprocess.run([sys.executable, "-I", str(ROOT / "cdp.py")],
                                   input=json.dumps(args), capture_output=True, text=True,
                                   timeout=60, check=True, env={"BROWSER_CDP_URL": bridge.ENDPOINT,
                                                               "HERMES_HOME": str(self.documents.parent)})
            return json.loads(child.stdout)
        return {"error": "Unknown action"}


def configure(parser):
    parser.add_argument("action", choices=["install", "setup", "status"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--git", action="store_true", help="Set up the Git CLI grant")
    mode.add_argument("--browser", action="store_true", help="Set up the optional browser CLI instead of MCP")


def manage(args):
    """Operator-only CLI. Credentials must never become model arguments."""
    try:
        if args.git or args.browser:
            home = Path(get_hermes_home())
            mode = "git" if args.git else "browser"
            other = "browser" if args.git else "git"
            if (home / (".coder-" + other) / "grant.json").is_file():
                sys.exit("Use separate Hermes profiles for Git and browser CLI grants")
            bridge.STATE = home / (".coder-" + mode)
        if args.action == "install":
            bridge.client.install(bridge.STATE)
            print(f"Installed Coder {bridge.client.VERSION}")
        elif args.action == "setup":
            if sys.stdin.isatty():
                sys.exit("Pipe the enrollment from the operator workstation")
            bundle = json.load(sys.stdin)
            if bundle["purpose"] != (mode if args.git or args.browser else "mcp"):
                sys.exit("Use matching enrollment and setup modes")
            if args.browser or args.git:
                bridge.setup(bundle)
            else:
                mcp_setup.setup(bundle)
            print("Coder authorization saved")
        else:
            status = {"mcp_configured": mcp_setup.configured(), "browser": None}
            if (bridge.STATE / "grant.json").is_file():
                grant = bridge.current()
                status[bridge.STATE.name.removeprefix(".coder-")] = {key: grant[key] for key in
                                     ("url", "owner", "client", "secret_id", "expires", "renew_after")}
            print(json.dumps(status))
    except Exception as exc:
        sys.exit(f"Coder {args.action} failed ({type(exc).__name__})")


def register(ctx):
    home = Path(get_hermes_home())
    bridge.STATE = home / ".coder-browser"
    ctx.register_cli_command("coder", "Install and authorize Coder for this profile", configure, manage)
    ctx.register_skill("coder", ROOT / "skills/coder/SKILL.md",
                       description="Manage Coder workspaces through native MCP tools.")
    if (home / ".coder-git" / "grant.json").is_file():
        if (bridge.STATE / "grant.json").is_file():
            raise RuntimeError("Separate Git and browser CLI grants by profile")
        from . import github_git
        bridge.STATE = home / ".coder-git"
        from .coder_ssh import CoderSSHProvider
        ctx.register_terminal_environment_provider(CoderSSHProvider())
        ctx.register_tool(name="coder_git", toolset="coder-git", schema=github_git.SCHEMA, handler=github_git.handle)
        ctx.register_skill("coder-git", ROOT / "skills/coder-git/SKILL.md",
                           description="Clone, fetch and push with ephemeral GitHub App credentials.")
        ctx.register_idle_task("renew", lambda run: bridge.renew(), interval_hours=6,
                               min_idle_hours=0, first_run="immediate")
        return
    if not (bridge.STATE / "grant.json").is_file():
        return
    browser = Browser(home)
    ctx.register_tool(name="coder_browser", toolset="coder-browser", schema=SCHEMA, handler=browser.handle)
    ctx.register_skill("coder-browser", ROOT / "skills/coder-browser/SKILL.md",
                       description="Operate a named Coder browser and exchange documents safely.")
    ctx.on_unload(browser.unload)
    ctx.register_idle_task("renew", lambda run: bridge.renew(), interval_hours=6,
                           min_idle_hours=0, first_run="immediate")
