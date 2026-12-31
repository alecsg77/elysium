"""Hermes SSH terminal with a profile-scoped, authenticated Coder transport."""
import os
import shlex
import shutil
import sys
from pathlib import Path

from agent.terminal_env_provider import TerminalEnvironmentProvider
from tools.environments.ssh import SSHEnvironment

from . import coder_bridge as bridge, ssh_proxy


class CoderSSH(SSHEnvironment):
    def __init__(self, cwd, timeout, persistent=True, *, agent="", parent=None):
        mapping = ssh_proxy.route(bridge)
        self.initial_cwd = cwd
        self.project_root = None
        if mapping:
            project, _, _, spec = mapping
            agent = spec["agent"]
            self.project_root = cwd = "/workspaces/" + agent
        target = ssh_proxy.destination(bridge, agent, start=bool(mapping))
        address, user, build = target
        workspace, _, suffix = address.partition(".")
        self.pinned = (workspace, build)
        self.agent = agent
        if parent and self.pinned != parent:
            raise RuntimeError("Workspace changed, reopen the terminal")
        args = [sys.executable, "-IB", str(Path(ssh_proxy.__file__).resolve()), str(bridge.STATE), *target]
        if mapping:
            args.append(project)
        # OpenSSH expands percent tokens even inside shell quotes.
        self.proxy = shlex.join(args).replace("%", "%%")
        super().__init__(host="coder-" + build + ("-" + suffix if suffix else ""), user=user, cwd=cwd or "~", timeout=timeout,
                         sync_files=False, persistent=persistent)

    def execute(self, command, cwd="", **kwargs):
        agent = ssh_proxy.project_agent(cwd)
        if self.project_root:
            if agent and agent != self.agent:
                raise RuntimeError("Workdir belongs to a different project")
            # Hermes passes the launch cwd again on execute. Only translate
            # inherited defaults, never redirect an explicit workdir on failure.
            inherited = kwargs.get("allow_cwd_fallback", False)
            if inherited and cwd in (self.initial_cwd, os.environ.get("HERMES_KANBAN_WORKSPACE")):
                cwd = self.project_root
            kwargs["allow_cwd_fallback"] = False
        if self.agent or not agent:
            return super().execute(command, cwd=cwd, **kwargs)
        # One foreground command per child connection. Never change the shared
        # terminal's target, inherit another project's cwd or retry on main.
        child = CoderSSH(cwd, self.timeout, persistent=False, agent=agent, parent=self.pinned)
        try:
            kwargs.update(allow_cwd_fallback=False, yield_handler=None)
            return child.execute(command, cwd=cwd, **kwargs)
        finally:
            child.cleanup()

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
