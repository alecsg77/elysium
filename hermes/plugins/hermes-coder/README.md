# hermes-coder

Install separately from the gateway. The plugin registers the portable
[Coder skill](skills/coder/SKILL.md), [browser skill](skills/coder-browser/SKILL.md),
`coder_browser` and an idle task. It leaves the default browser unchanged.
Use synthetic data only during commissioning.

## Install

Use a reviewed full Git SHA. Run as the gateway user in the persistent
Hermes profile, with the default in-process plugin mode. Host-isolated
plugins skip CLI subcommand registration in Hermes 0.23.5.

```bash
hermes plugins install alecsg77/elysium/hermes/plugins/hermes-coder --ref "$REVIEWED_SHA" --no-enable
hermes plugins enable hermes-coder
hermes coder install
```

The installer supports Linux amd64. It downloads the pinned GitHub release
into the profile, verifies the archive and CLI SHA-256 values and atomically
installs the executable without root. Allow about 500 MiB free during install
and 332 MiB per installed version. Run install again after updates. A cached
binary must pass verification. On checksum mismatch investigate before
removing the affected binary and reinstalling. Review both checksums against
the upstream release when changing the CLI pin in client.py.

## Authorize

Create an active dedicated Coder member without additional roles. Give it
only disposable browser workspaces, with finite autostop. Do not mix trust
domains. Use one confidential OAuth app per profile. No personal website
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
the intended profile. Preinstall the CLI before requesting a short-lived
code. Setup verifies or installs the binary and exchanges the code only
when no browser lease is active. It rejects different token scopes.
`hermes coder status` prints only non-secret identifiers and timestamps.
If setup fails, retire the unused client secret in Coder before retrying.
Re-enrollment creates another secret. Revoke obsolete grants and remove
the old secret after checking the new one. Do not revoke a shared app.

## Rotation and recovery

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
disable the plugin, revoke the dedicated app in Coder and remove its local
state. Git rollback alone cannot revoke credentials.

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
