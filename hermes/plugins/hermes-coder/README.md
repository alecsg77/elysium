# hermes-coder

Install separately from the gateway. The [Coder skill](skills/coder/SKILL.md)
uses the remote Coder MCP server directly. The optional
[browser skill](skills/coder-browser/SKILL.md) adds a conversation-bound
`coder_browser` tool, a local tunnel and an idle refresh task. Neither mode
changes the default browser. Use synthetic data during commissioning.

When selecting toolsets explicitly, use `coder` for the MCP server and
`coder-browser` for the optional browser tools. Hermes resolves plugin
toolsets first, so naming the browser toolset `coder` hides the MCP tools.

## Install

Use a reviewed full Git SHA. Run as the gateway user in the persistent
Hermes profile, with the default in-process plugin mode. Host-isolated
plugins skip CLI subcommand registration in Hermes 0.23.5.

```bash
hermes plugins install alecsg77/elysium/hermes/plugins/hermes-coder --ref "$REVIEWED_SHA" --no-enable
hermes plugins enable hermes-coder
```

## Authorize

Create an active dedicated Coder member without additional roles. Give it
only approved workspaces, with finite autostop. Do not mix trust
domains. Use one confidential OAuth app per profile **and mode**. No personal website
login or member password is needed for this flow.

On a trusted operator machine review `enroll.py` from the same commit.
It requires Python 3, requests and a Coder administrator CLI session.
It creates or verifies the named app, requests only
`coder:workspaces.access coder:workspaces.operate`, authorizes the named
member via a three-minute session, removes that temporary key, and creates
a client secret. The authorization uses state and PKCE S256.
The registered redirect URI is `http://127.0.0.1:17864/callback`.
The script checks the redirect without following it. No listener is required.

Pipe the result directly over a trusted channel to the profile. Never
display, redirect to disk, log or paste the stream into a conversation.
It contains a reusable client secret and short-lived authorization material.
The administrator session stays on the operator machine. Use the same
verified HTTPS origin as the administrator login. When the CLI config
already uses that origin, omit `--url`. An explicit override receives
the administrator session, so verify it independently.

Example from the repository root with operator access to a Kubernetes gateway:

```bash
set -o pipefail
python3 hermes/plugins/hermes-coder/enroll.py --url "$CODER_HTTPS_ORIGIN" \
  --owner "$DEDICATED_MEMBER" --app "$DEDICATED_APP" |
  kubectl -n "$NAMESPACE" exec -i deployment/hermes-agent -c hermes -- \
    /command/s6-setuidgid hermes env HERMES_HOME=/opt/data /opt/hermes/.venv/bin/hermes coder setup
```

For other deployments replace the right side with `hermes coder setup` in
the intended profile. Start a fresh session or restart the gateway to
load changes. Run `hermes coder status` for configuration presence and
non-secret browser identifiers. Confirm connectivity with an actual
workspace lookup. If enrollment fails retire the unused secret in Coder.
After re-enrollment verify the new credentials before retiring obsolete
secrets. Never revoke a shared app.

### Default setup (MCP only)

Enable the Coder HTTP MCP server first. Setup binds the authorization
and token request to the same `/api/experimental/mcp/http` resource.
Explicit scopes avoid an interactive discovery flow requesting every
advertised scope. Hermes stores client and tokens under `mcp-tokens`
and manages refresh. The `mcp_servers.coder` entry contains no secrets.
Resolve conflicting server settings manually before enrolling. Re-test
the Hermes configuration and token storage APIs after upgrades.

The plugin installs no Coder executable by default. Hermes exposes the
five tools for listing templates and workspaces, inspecting a workspace,
requesting a build and executing commands. Workspace creation and deletion
are outside this grant. Filters limit model tools, not server permissions.
Command execution can reach workspace files and local services, including
CDP. A browser lease coordinates conversations only within the browser
tool. Use separate identities and profiles for different trust domains.

### Optional browser setup

Coder rejects an MCP audience token for general CLI use. For interactive
CDP and binary transfers run `hermes coder install` in the profile first
to avoid timing out the short-lived code during download. Repeat the
enrollment pipeline with a **different app name** and append `--browser`
to **both** `enroll.py` and `hermes coder setup`. This authorizes only the
CLI adapter and preserves MCP. Setup also verifies or installs the CLI.
Restart the gateway to register the browser skill, tool and renewal task.
Closing a browser lease preserves an already-running workspace.

The installer supports Linux amd64. It downloads the pinned GitHub release
into the profile, verifies the archive and CLI SHA-256 values and atomically
installs the executable without root. Allow about 500 MiB free during install
and 332 MiB per installed version. Run install again after updates. A cached
binary must pass verification. On checksum mismatch investigate before
removing the affected binary and reinstalling. Review both checksums against
the upstream release when changing the CLI pin in client.py.

## Rotation and recovery

Protect both credential stores and backups. MCP renewal belongs to Hermes.
The following schedule only applies to the optional browser grant.

The gateway user owns `$HERMES_HOME/.coder-browser/grant.json` (0600).
This holds the client secret, rotating tokens and connection settings.
They are plaintext at rest. Protect the volume and any backups. Never share
the state between runtimes. Only one active profile should own each grant.
The plugin replaces the file atomically under a lock. It refreshes on
demand within five minutes of access expiry. The gateway polls every six
hours with a seven-day renewal threshold and no minimum idle period.
Allow a refresh lifetime longer than this threshold. Check
`hermes plugins idle-tasks hermes-coder` after the first housekeeping poll.

A normal rollout retains the profile. Loss of the profile, a stale restore,
a rebuilt Coder database or an outage beyond refresh expiry requires fresh
authorization. Recreate the member and workspaces as needed. Do not replay
a previously consumed refresh token. To decommission, close the lease,
disable the plugin, remove the native coder MCP entry and token cache,
revoke both dedicated apps in Coder if present and remove local browser state. Git rollback alone cannot revoke credentials.

## Portable contract

Package coder_bridge.py, client.py, enroll.py and the skills together.
The bridge imports no Hermes code. A second adapter needs Python 3.11+,
requests, websockets 15+, HTTPS to Coder and a private persistent directory.
Bind `STATE` to that directory, call `setup` with the enrollment payload
and keep operator functions outside agent tools.

Call `renew()` periodically outside model turns. Use `workspace(name, template)`
for exact lookup. Enter `connect(name)` and then `download_channel()` in the
same worker, and unwind them in reverse order. Retain the workspace and build
IDs, monitor the tunnel and revalidate both IDs before each operation.
Use `transfer(name, direction, local_path, basename)` only within the lease.
Use an adapter-owned staging directory. Never expose the generic CLI runner
or an arbitrary workspace transition as an agent tool.

The host binds a lease to its trusted conversation or job ID. It must release
on exit and enforce a deadline. An interrupted worker requires Coder autostop.
Do not mix mutually untrusted projects in this process. A loopback port and a
file lock prevent accidental overlap, not access by other local processes.

## Hermes adapter

One lease per gateway with a 30-minute limit. `connect` and `close` must run
in the same resident worker. The operator can take over through the Coder app
after pausing the agent. Uploaded documents and downloaded copies in the
profile survive workspace stop. Remove staged files after use. This is a
trusted plugin with access to logged-in pages and local credentials.

`cdp.py` isolates the endpoint override and delegates to Hermes' native CDP
guard. These internal imports are version-sensitive. Test them again on
Hermes upgrades. Keep `browser.cloud_provider` unchanged to avoid implicit
fallback. No other agent adapter is installed by this package.

Run `python3 test_coder_browser.py` for offline bridge tests. Verify the
plugin directory with `hermes plugins validate` and `hermes plugins doctor`.

## GitHub Git operations (optional)

Use a separate trusted developer profile with the official GitHub MCP server
configured for GitHub.com using its App ID, installation ID and private key
path flags. The installation must grant Contents read/write on the selected
repositories. The plugin uses the same key on Hermes via PyJWT and the
profile MCP configuration API. It never copies the key to Coder.

Keep the Coder MCP enrollment for workspace lifecycle and local commands.
For Git, repeat the CLI enrollment above with its own OAuth application.
Pipe `enroll.py --git` to `hermes coder setup --git` in the intended
profile. Browser and Git CLI grants require separate profiles. Place
`workspaces.json` in that profile's private `.coder-git` directory, e.g.

```json
{"example":{"owner":"developer","id":"<workspace-uuid>","template":"<template>"}}
```

Reload the plugin and start a fresh session. Use the coder-git skill.
The workspace needs a writable home, POSIX shell and Git with credential-cache.
Clone is single-branch. Fetch updates only the requested tracking ref.
For push, check authorization and review the outgoing history first. Use
GitHub rulesets for server-side protection. The tool accepts only a clean
branch at the specified SHA and checks the published SHA. Use MCP for PRs.

Each operation mints a fresh installation token limited to one repository
and Contents read (write for push). The CLI transports it on SSH stdin to
a temporary cache with a 180-second timeout. The plugin revokes it on exit.
If Hermes is interrupted before revocation the token may remain valid for
up to an hour. Only use trusted workspaces and profiles. Same-user processes
can access the live cache. The temporary bare repository used for fetch
and push requires space for Git history. Shell Git does not inherit a login.
After an ambiguous push check the remote before retrying.

Run `python3 -B -m unittest discover` here for offline tests.

### Optional SSH terminal for development

In a legacy single-workspace Git profile, set `"ssh_user": "coder"` on exactly one
approved entry in `workspaces.json`. Use the actual workspace username.
Set `terminal.backend` to `coder_ssh` and `terminal.cwd` to its absolute
home directory in the profile. Reload the plugin and start a fresh session.
For unmapped profiles start the workspace via Coder MCP before using the terminal. Check identity,
working directory and checkout before editing. Close the session before
stopping or rebuilding the workspace. Restore the previous terminal settings
and remove `ssh_user` to revert.

The provider uses Hermes SSHEnvironment and its private command builder
(tested with Hermes 0.23.5). Recheck terminal dispatch after upgrades.
It requires the SSH client on Hermes and Bash in the workspace. The Coder
agent supplies SSH over the CLI stdio proxy. New connections check the
owner, template, workspace ID and running build. First use trusts the host
key over the authenticated Coder connection and records it per build.
No agent forwarding, automatic profile file sync or SendEnv forwarding.
Existing file tool write restrictions still apply. Use coder_git for remote
Git operations. Keep browser profiles on the dedicated browser tool.


### Direct SSH for Dev Containers

For a workspace with a parent agent named `main`, add an optional
`ssh_agents` map to its existing approved entry in `workspaces.json`.
For example, `"ssh_agents": {"frontend": "node", "backend": "vscode"}`
maps Coder sub-agent names to their remote Unix users. A nonempty map
selects `.main` for the workspace terminal and authenticated Git. Without
the map the original single-agent address is preserved.

The foreground terminal routes an explicit working directory such as
`/workspaces/frontend/src` to the corresponding sub-agent via Coder SSH.
Each call opens a fresh project connection and checks the same workspace
and build as the parent. Use the standard `/workspaces/<agent>` layout,
Bash and distinct agent names. Other layouts need separate configuration
work. The map controls routing and does not isolate a user with Docker
access on the parent. Review the project definition before starting it.

### Project routing for Kanban workers

Enable mapping only in a dedicated Developer profile. An example private
`.coder-git/workspaces.json` for two existing Dev Containers follows.
Keep installation-specific values out of the repository.

```json
{
  "shared": {
    "owner": "example",
    "id": "00000000-0000-4000-8000-000000000001",
    "template": "development",
    "ssh_user": "coder",
    "ssh_agents": {"web": "node", "api": "dev"},
    "projects": {
      "p_example1": {"agent": "web", "directory": "frontend", "repository": "example/web"},
      "p_example2": {"agent": "api", "directory": "backend", "repository": "example/api"}
    }
  }
}
```

With any projects mapping present, use a dispatched task with a trusted
project ID. The adapter reads the task from the dispatcher-provided SQLite
database in read-only mode. An absent, unknown or ambiguous project fails
closed. Keep the Project without a primary folder for a remote checkout.
There is no implicit synchronization of Kanban scratch files.

The adapter serializes starts for each workspace within the profile, uses
the existing build API, checks the build again and resumes only an existing
container matching the parent checkout's local-folder label. It never runs
a checkout's initialization scripts to create a missing container. SSH
targets the approved agent at `/workspaces/<agent>`. For mapped tasks the
foreground terminal translates the inherited launch directory and Kanban
scratch directory to this root. An explicit workdir is never redirected.
After a Hermes upgrade, check the first terminal call without a workdir
and confirm that a missing explicit path fails (tested with Hermes 1.0.6).
Coder autostop owns
shutdown. Shared workspaces are suitable only for mutually trusted projects.
Concurrent writes to a checkout still need separate branches and worktrees.

Load the coder-git skill for the worker. Omit workspace and directory on
mapped Git calls. Workflow pushes additionally require an explicit
`allow_workflows: true` on that project, `workflows: true` on that push,
and Workflows write on the installation. Leave disabled by default.
Restore the previous profile and mapping together before reverting the plugin.
