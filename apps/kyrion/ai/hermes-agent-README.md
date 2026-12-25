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

## External documents

The overlay mounts the entire Curriculum tree read-write at `/mnt/curriculum`
in the gateway container only. Use this directory as the local career_sources
root. Keep the Git clone on the profile PVC. The host manages rclone, OAuth
and its write cache. The 1 GiB request sets the binding size. OneDrive enforces the cloud quota.

Before rollout, verify the host FUSE mount, UID/GID 10000 and access to
`.kbignore` and `Career Coach/`. Set the sealed Flux substitutions
`CURRICULUM_NODE_NAME` and `CURRICULUM_HOST_PATH` before binding.
An unavailable mount can delay gateway startup. Verify the claim is Bound
and test a disposable file as the gateway user, including remote confirmation
after write-back. For recovery use OneDrive version history and recycle bin.
To roll back, remove the workload patch first and retain both volume resources.
