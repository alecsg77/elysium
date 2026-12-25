# Hermes Agent on Kyrion

Flux deploys one Hermes gateway in the `ai` namespace. The gateway API listens
on pod loopback. The image generates its API key on first boot and keeps it in
`/opt/data/.env`.

## Webapp

Open the Webapp at `https://hermes.<tailnet-dns-name>` from a device on the
tailnet. The Tailscale Ingress provides HTTPS. Its status reports the hostname
once the proxy registers.

```bash
kubectl -n ai get ingress hermes-agent-tailnet \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
```

The NetworkPolicy allows the dedicated Tailscale proxy to reach the Webapp
port. If that proxy moves outside the pod networks configured in
`hermes-agent-webapp-auth`, update the trusted proxy configuration and roll
the deployment through Git.

Choose **Self-Hosted OIDC** to sign in with your Tailscale identity through
`tsidp`. The dedicated confidential client in Secret `hermes-agent-oidc`
uses the Webapp URL followed by `/auth/callback` as its registered redirect
URI. Access follows the permissions configured in `tsidp`.

In Hermes Desktop, open **Settings → Gateways → Remote gateway** and enter
the same Webapp URL, then choose the OIDC sign-in and test the connection.

## Codex sign-in

Sign in with the ChatGPT account intended for this instance. Follow the
device-code instructions displayed in the terminal.

```bash
kubectl -n ai exec -it deployment/hermes-agent -c hermes -- hermes auth add openai-codex
```

Hermes writes its OAuth state to the PVC. To verify inference after sign-in:

```bash
kubectl -n ai exec deployment/hermes-agent -c hermes -- \
  hermes chat --toolsets memory -q 'Reply with exactly HERMES_OK.'
```

## Configuration ownership

On first boot only, [user defaults](hermes-agent-config.yaml) seed
`/opt/data/config.yaml`. Edit model, memory, plugins and personal preferences
through Hermes. Existing profiles keep their current values across pod replacements.
Changing the seed affects new profiles only. Back up the profile before migration.
Reverting to the former init container overwrites user edits on the next boot.

[Managed settings](hermes-agent-managed.yaml) and the trusted proxy fragment
form the read-only `/etc/hermes/config.yaml`. These settings take precedence
over matching keys already present on the volume. Keep listener, authentication
and concurrency constraints here. Apply infrastructure changes through Flux.
A managed setting is configuration precedence, not process isolation.

## Storage

The cluster operator owns the 5 GiB `hermes-agent-data` claim, mounted at
`/opt/data` on the default StorageClass. It holds memory, sessions, skills
and credentials. The single replica uses the `Recreate` strategy to keep
one writer per rollout. Flux prune protection retains the PVC if the app
is removed from the overlay.

Treat this trial data as disposable in a node or disk failure. The claim has
no backup schedule or verified recovery point. Recovery consists of
provisioning a fresh claim and signing in again, with loss of the existing
memory and sessions. Follow the
[backup and restore contract](../../../docs/runbooks/backup-and-restore.md)
before storing data that needs a recovery guarantee.

## Coder browser integration

The deployment provides the pinned CLI, browser helper and credential renewal
service. Install the [browser skill](../../../coder/skills/coder-browser/SKILL.md)
separately in the gateway profile. After the reviewed file is available on main,
run these commands in the Hermes terminal as the gateway user, using the same
Hermes home. Review the security scan before accepting installation.

```bash
hermes skills install https://raw.githubusercontent.com/alecsg77/elysium/main/coder/skills/coder-browser/SKILL.md
hermes skills check
hermes skills update coder-browser
```

The first command is for enrollment or recovery. Use the last two to check
and apply future changes. Review upstream changes before updating. Keep
the installed skill on the profile PVC. No pod rollout is required for
skill changes. The default browser configuration stays unchanged.

### Provisioning

1. Use a dedicated Coder member with no administrative roles. Only provision
   disposable workspaces from the `browser` template for that user. The helper checks
   owner and template as an additional guard. A shared Hermes gateway is one trust
   boundary. Any process running as Hermes can access the OAuth grant and the
   active browser. Do not mix unrelated trust domains or grant personal tokens.
2. Register a confidential Coder OAuth client restricted to workspace access and
   operation. Start with `coder:workspaces.access coder:workspaces.operate`.
   Check the effective scope at consent. Do not fall back to `coder:all`.
   Add the public `coder-client-id` literal next to `coder-owner` in the
   overlay's `hermes-agent-config`. Use the dedicated user's authorization
   code grant with state and PKCE. Keep the client secret and initial refresh
   token out of command history and Git.
3. Seal the two private fields as `client-secret` and `refresh-token` for
   `ai/hermes-coder-access` following the [secret procedure](../../../docs/security/secret-management.md).
   Include the SealedSecret in this overlay. The optional mount allows the gateway
   to start before enrollment. Connection attempts fail closed without credentials.
4. Create workspaces through Coder, one per project. Set a finite autostop TTL
   to cover abrupt gateway termination. Confirm the operator can reach the
   owner-only desktop before relying on manual MFA. No per-workspace PR is needed.

### Checks and recovery

Follow the [skill](../../../coder/skills/coder-browser/SKILL.md) on a synthetic workspace.
Verify the CDP browser version, a file round trip, and both cold and already-running
workspace behavior. Closing the tunnel should stop only a cold start. On a
connection failure check workspace status in Coder before retrying.

Access tokens renew on demand within five minutes of expiry. The built-in s6
supervisor checks every six hours and rotates idle grants after seven days.
The deployment must allow refresh tokens to live longer than this interval.
An outage past refresh expiry requires reauthorization. The gateway serializes
refreshes and atomically saves the rotated grant in `/opt/data/.coder-browser/grant.json`
with private permissions. Verify a later CLI operation succeeds after expiry and
after a pod replacement. Never print the grant. A consumed bootstrap token cannot
recover a lost PVC. To reauthorize, stop browser activity, revoke the old grant,
seal a fresh seed and retire the stale cache under supervised maintenance.
Rollback via a Git revert and revoke the dedicated grant in Coder. Check for any
running workspaces and preserve the existing Hermes PVC.
