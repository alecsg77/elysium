# hermes-coder

[Provisioning and recovery](../../../apps/kyrion/ai/hermes-agent-README.md#coder-browser-integration)
covers the single-profile gateway. The plugin registers the portable [Coder skill](skills/coder/SKILL.md), the
[browser skill](skills/coder-browser/SKILL.md), `coder_browser` and an idle task.
It does not replace the default browser. Test with synthetic data only.

## Portable contract

The Git subdirectory must install on its own, so the shared module lives here.
`coder_bridge.py` imports no Hermes code. A second adapter can package this
file and the skill together. It needs Linux, Python 3, requests, websockets
15+, Coder CLI, HTTPS access to Coder and a private persistent state directory.
A skill alone cannot provision connectivity or safely hold credentials.

- `CODER_BRIDGE_SETTINGS` contains coder-url, coder-owner and coder-client-id.
- `CODER_BRIDGE_SEED` contains client-secret and refresh-token, read-only.
- `CODER_BRIDGE_STATE` defaults to ~/.coder-browser. Hermes binds this to
  the active profile. Each runtime needs its own grant and state. Never copy
  a consumed seed into a second profile.
- `CODER_BRIDGE_CLI` defaults to /opt/coder-client/coder.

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
