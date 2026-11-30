# Hermes Agent on Kyrion

Flux deploys one Hermes gateway in the `ai` namespace. The gateway API listens
on pod loopback. The image generates its API key on first boot and keeps it in
`/opt/data/.env`.

## Webapp

Open the Webapp at `https://hermes.<private-domain>` from the private network.
Traefik terminates HTTPS with the cert-manager certificate. The NetworkPolicy
allows Traefik to reach the Webapp port. If Traefik moves outside the pod
network configured in `hermes-agent-webapp-auth`, update the trusted proxy
configuration and roll the deployment through Git. Apply the same rule if the
Tailscale ingress proxy moves outside the configured pod networks.

Sign in as `operator` with the password stored in Secret
`hermes-agent-webapp-auth`. Retrieve it in a trusted terminal or password
manager. The session signing key is stored in the same Secret.

## Hermes Desktop

The Tailscale ingress provides HTTPS for Hermes Desktop and the dashboard.
Find the MagicDNS hostname after the ingress is ready:

```bash
kubectl -n ai get ingress hermes-desktop -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
```

In Hermes Desktop, open **Settings → Gateways → Remote gateway** and enter
`https://<hostname>`. Sign in with the same `operator` account as the Webapp.
The NetworkPolicy allows the dedicated Tailscale proxy to reach port 9119.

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

Git controls the model configuration. The init container reapplies
[hermes-agent-config.yaml](hermes-agent-config.yaml) on every new pod, so make lasting configuration
changes in Git.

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
