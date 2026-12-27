"""Hermes SSH terminal with a profile-scoped, authenticated Coder transport."""
import shlex
import shutil
import sys
from pathlib import Path

from agent.terminal_env_provider import TerminalEnvironmentProvider
from tools.environments.ssh import SSHEnvironment

from . import coder_bridge as bridge, ssh_proxy


class CoderSSH(SSHEnvironment):
    def __init__(self, cwd, timeout, persistent=True):
        target = ssh_proxy.destination(bridge)
        _, user, build = target
        args = [sys.executable, "-IB", str(Path(ssh_proxy.__file__).resolve()), str(bridge.STATE), *target]
        # OpenSSH expands percent tokens even inside shell quotes.
        self.proxy = shlex.join(args).replace("%", "%%")
        super().__init__(host="coder-" + build, user=user, cwd=cwd or "~", timeout=timeout,
                         sync_files=False, persistent=persistent)

    def _build_ssh_command(self, extra_args=None, send_env=()):
        # Coder authorizes the tunnel. Keep host identities and Hermes env local.
        cmd = super()._build_ssh_command(extra_args, send_env=())
        options = ["ProxyCommand=" + self.proxy, "IdentityAgent=none", "IdentityFile=none",
                   "IdentitiesOnly=yes", "ForwardAgent=no", "GlobalKnownHostsFile=/dev/null",
                   "UserKnownHostsFile=" + str(bridge.STATE / "known_hosts")]
        return [cmd[0], "-F", "/dev/null", *(v for opt in options for v in ("-o", opt)), *cmd[1:]]


class CoderSSHProvider(TerminalEnvironmentProvider):
    name = "coder_ssh"
    is_container = False
    default_cwd = "~"

    def is_available(self):
        return bool(shutil.which("ssh") and (bridge.STATE / "workspaces.json").is_file()
                    and (bridge.STATE / f"coder-{bridge.client.VERSION}").is_file())

    def create_environment(self, *, cwd, timeout, **kwargs):
        return CoderSSH(cwd, timeout, kwargs.get("persistent", True))
