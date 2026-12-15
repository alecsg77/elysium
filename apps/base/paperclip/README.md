# Paperclip

This catalog entry installs Paperclip with a dedicated Bitnami PostgreSQL release.
The database chart follows compatible `18.x` updates; a chart-major upgrade requires
an explicit backup-gated change. Flux Operator ResourceSet automation tracks the
upstream `latest-cloud` Paperclip tag by immutable digest and owns only the generated
`paperclip-image-auto` ConfigMap. The cloud image is a production-image variant with
pre-built sandbox-provider plugins; it does not make this private self-hosted instance
Cloud-managed, so `PAPERCLIP_MANAGED_CONFIG` must remain unset. Upstream currently
publishes this image lane for `linux/amd64` only, and the `ai` overlay pins the
Paperclip Pod to that architecture.

The `ai` overlay supplies namespace-bound SealedSecrets:

- `paperclip-db-auth` provides PostgreSQL's native `password` and
  `postgres-password` keys.
- `paperclip-secrets` provides Paperclip's database connection URL and runtime
  authentication secrets.
- `paperclip-coder-access` seeds the Coder OAuth client and its first refresh
  token for an identity with access to one workspace.

Paperclip state is persisted at `/paperclip`; the database is persisted by the
`paperclip-db-postgresql` release. Both PVCs use Helm's `resource-policy: keep`
annotation so a release uninstall does not delete persistent data; PostgreSQL also
sets Kubernetes StatefulSet PVC retention to `Retain` for scale-down and deletion.
They are still backup-required: issue #90 tracks the required off-cluster backup and
restore contract. Before a destructive storage change or chart-major upgrade, verify
a recorded restore drill and use a Git revert/new PR for rollback rather than deleting
PVCs.

The Paperclip Deployment is explicitly single-writer (`strategy: Recreate`) and
runs with a non-root uid/gid, dropped Linux capabilities, `RuntimeDefault` seccomp,
and no automatically mounted ServiceAccount token. In authenticated/private mode,
the `ai` overlay preserves the canonical `Host` header on readiness and liveness
requests because Paperclip rejects kubelet's Pod-IP host header.

OneChart only rolls a pod automatically when its generated ConfigMap or image changes;
SealedSecret-backed environment changes need an explicit controlled rollout. When
rotating `paperclip-secrets`, update a non-sensitive `podAnnotations` revision in the
Helm values in the same PR, verify a single successful replacement Pod, and retain the
previous SealedSecret manifest as the Git rollback point.

## Coder workspace execution

Create and start workspaces in Coder. In Paperclip, create an SSH execution
environment with host `coder-workspace.<workspace>` for a workspace owned by
the OAuth identity, or `coder-workspace.<owner>.<workspace>` to specify the
owner. Set the remote workspace directory and assign the environment to the
agent or project in Paperclip. Coder checks whether the OAuth identity can
access each workspace. The legacy alias `paperclip-coder-workspace` remains
available for existing environments during migration.

OpenSSH starts the Coder client for each connection. Coder authenticates the
workspace peer and connects to the SSH service built into its workspace agent.
The deployment mounts the Coder URL and OAuth client ID as files so SSH can
read them during runs that start with a restricted environment.
Keep task checkouts and results on the workspace volume.

The SSH client reuses a valid access token and automatically refreshes it when
the next connection needs one. A file lock serializes refreshes. The latest
rotating token stays in the private `/paperclip/.coder-oauth` directory on the
Paperclip volume. If the deployment is inactive long enough for the OAuth grant
to expire, authorize the dedicated identity again. Test both the allowed
workspace and a denied workspace after enrollment.
