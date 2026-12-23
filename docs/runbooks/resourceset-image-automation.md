# Gitless ResourceSet Image Automation

## Purpose

Flux Operator `ResourceSetInputProvider` resources now select permitted OCI image tags and digests in-cluster. The selected image is written to a workload-local ConfigMap named `<workload>-image-auto`; the existing HelmRelease or Flux Kustomization consumes that ConfigMap. Normal image changes therefore do **not** create a Git commit or pull request.

Git remains the source of truth for image policy, charts, storage, networking, credentials, and rollback pins. ResourceSets own only the generated ConfigMaps, never the existing HelmRelease objects. This prevents a ResourceSet and the root `apps` Kustomization (which has pruning enabled) from competing for ownership of a workload.

## Scope

The Gitless adapter is active for these workloads:

- `arkham`: bazarr, configarr, flaresolverr, lidarr, msmtpd, pihole, plex, prowlarr, qbittorrent, radarr, sonarr, unmonitorr.
- `ai`: openclaw.
- `error-pages`: error-pages.
- `n8n`: n8n.
- `registry`: registry.
- `monitoring`: grafana-mcp.

RaiPlaySoundRSS has a staged provider manifest but is not active: its `apps/kyrion/raiplaysoundrss` overlay is not included by the `apps` root Kustomization, so no namespace, ResourceSet, ConfigMap consumer, or legacy-policy cleanup has been rolled out for it.

The active workloads that remain on Flux ImagePolicy/ImageUpdateAutomation are apprise-api and tautulli. Their current `filterTags.extract` semantics cannot be represented safely by Flux Operator `OCIArtifactTag` in version `v0.57.0`: tags such as `version-v1.10.0` cannot use the provider SemVer selector without losing numeric ordering. Do not convert them to lexical selection merely to remove the final Git writes. Seerr is pinned in Git during its migration from Overseerr; see [the migration runbook](seerr-migration.md) before re-enabling image automation.

SearXNG also has an extraction-based legacy manifest, but its base is not selected by the `ai` overlay, so it has no live ImagePolicy or workload in this rollout. `RomM` is not included because it has no ImagePolicy setter target.

## OpenClaw adapter-backed selection

Every 24 hours Flux calls the read-only `openclaw-promotion` Service.
Its namespace-scoped account can read the OpenClaw Deployment and HelmRelease
and list K8up Backups and Snapshots. It has no write access. For initial
installation or recovery, use a static ResourceSet input until the workload
exists and is healthy.

- Both controllers must have observed their current generation. Helm must be
  Ready and the single updated gateway replica must be available.
- Return the deployed digest for seven days after rollout completion and
  for ten minutes after availability returns. A configuration rollout can
  therefore delay the next promotion.
- Query the Fission adapter for the latest stable candidate. Keep the current
  digest on equal or older versions, including republished tags. A newer stable
  GitHub release must have been published for at least 72 hours. Frequent
  releases can extend the wait because only the latest version is considered.
- Before a change, require a successful latest scheduled backup started within
  eight hours (six-hour schedule plus two hours of margin) and a corresponding
  snapshot of the home PVC. This check does not replace restore drills.
- Missing evidence, failed health checks or upstream errors return HTTP 503.
  Investigate the provider and promotion logs before retrying. Never bypass
  a failed migration with an automatic image downgrade.

The internal Fission route `GET /openclaw/release` supplies the candidate.
The adapter in `functions/nodejs/openclaw-release-adapter.js` validates three fields.

- `repository` is the fixed `ghcr.io/openclaw/openclaw` repository.
- `tag` is the npm `openclaw` latest version after it matches GitHub's `/releases/latest` redirect. GitHub's required leading `v` is removed **only** for comparison and the emitted tag; no other tag rewriting is allowed.
- `digest` is the complete `sha256:` digest read from the matching GHCR manifest response.

The adapter fails with HTTP 502 rather than emitting a partial or mismatched input when either public-source crosscheck, stable-version validation, or manifest-digest validation fails. The provider intentionally has no `defaultValues`, so a failed adapter response cannot synthesize an image. Its `limit: 1` preserves the one validated response; the ResourceSet maps its `repository`, normalized stable `tag`, and complete `digest` into `ConfigMap/openclaw-image-auto`'s `values.yaml`. The existing OpenClaw HelmRelease remains the sole workload owner and consumer.

### OpenClaw retained-state activation

Keep `fsGroupChangePolicy: OnRootMismatch` and the sticky, setgid volume root together. The init container repairs private client permissions after any recursive ownership change.

Keep the official image entrypoint and default command. An explicit empty
`container.command: []` clears a legacy live override that Helm can retain when
the field is merely omitted; Kubernetes then uses the image entrypoint.
The entrypoint runs
`openclaw doctor --fix --non-interactive` under exclusive maintenance ownership
before starting the Gateway, including database migrations and their native
SQLite backups. Running `node /app/dist/index.js gateway run` directly bypasses
that activation. An upgrade can then exit with code 78 and report that an agent
database needs a session-identity migration, even though its memory limit is
adequate. See the [upstream container upgrade procedure](https://github.com/openclaw/openclaw/blob/v2026.10.10/docs/install/docker.md#upgrading-container-images).

The HelmRelease startup probe allows up to 12 minutes for activation before
liveness checks begin; the Helm timeout is 15 minutes. A failed migration must
remain visible rather than being bypassed by deleting state or lock files.
With a read-only container root, the optional full-state capture at the sibling
`<state-dir>.update-captures` path may be unavailable. Confirm a recent K8up
backup and free space first, preserve Doctor's required SQLite migration backups
beside the databases, and investigate any fatal Doctor error separately from an
optional capture warning. Follow the [backup and restore contract](backup-and-restore.md).

During a recovery, use a static input for the already deployed image to prevent
another version change during migration, following the rollback procedure below. The
provider can remain Ready while that input is pinned; its output is not consumed.
After Doctor completes, verify the HelmRelease and Gateway are Ready, sessions
are available, and there are no new restarts or OOM kills for at least 10 minutes.
Then restore `inputsFrom` in a separate PR, removing `inputs` entirely. Preserve
the entrypoint and startup probe. A downgrade after migration requires matching
state recovery as well as an image pin; do not roll back only the image.

## How it works

Each migrated workload has `resourceset-image-automation.yaml` next to its current manifest:

1. `ResourceSetInputProvider/<workload>-image` obtains a permitted image input at `fluxcd.controlplane.io/reconcileEvery`, normally from OCI and, for OpenClaw, from its promotion Service.
2. Its provider-specific selection emits one permitted tag (`limit: 1`) and immutable SHA256 digest.
3. `ResourceSet/<workload>-image` generates `ConfigMap/<workload>-image-auto` with repository/tag/digest keys; Helm adapters also include a `values.yaml` key.
4. The ConfigMap label `reconcile.fluxcd.io/watch: Enabled` triggers the consuming HelmRelease or Kustomization to reconcile promptly.

For Helm workloads, the generated `values.yaml` is appended to `spec.valuesFrom`; the local `onechart` preserves the `repository:tag@digest` image form. n8n uses `postBuild.substituteFrom` with only valid substitution-variable keys; OpenClaw updates both its gateway and init-container image from the same digest-pinned value.

## Normal operations

Inspect a workload without reading any Secret values:

```bash
kubectl -n <namespace> get resourceset,resourcesetinputprovider
kubectl -n <namespace> get configmap <workload>-image-auto
flux get helmreleases -A
flux get kustomizations -A
```

### OpenClaw read-only diagnostics

These commands read status and generated image values only; they do not reconcile, suspend, resume, or read Secrets:

```bash
kubectl -n ai get resourcesetinputprovider openclaw-image
kubectl -n ai get resourceset openclaw-image
kubectl -n ai get configmap openclaw-image-auto \
  -o jsonpath='{.data.values\.yaml}{"\n"}'
kubectl -n ai get helmrelease openclaw
kubectl -n ai get deployment openclaw openclaw-promotion
kubectl -n ai logs deployment/openclaw-promotion --tail=10
kubectl -n default get httptrigger openclaw-release-adapter
```

A trusted operator can use a local port-forward to inspect the adapter's current mapped response without exposing the in-cluster router:

```bash
kubectl -n fission port-forward service/router 8888:80
curl --fail --silent --show-error \
  http://127.0.0.1:8888/openclaw/release | jq .
```

Crosscheck the adapter's public release inputs without selecting or writing an image. The first command reads npm's latest package version; the second follows GitHub's latest-release redirect. Confirm the redirect ends in `/releases/tag/v<version>`, remove that one leading `v`, and require the two versions to match exactly:

```bash
npm_version="$(curl --fail --silent --show-error \
  https://registry.npmjs.org/openclaw/latest | jq -r .version)"
github_release="$(curl --fail --silent --show-error --location --output /dev/null \
  --write-out '%{url_effective}' \
  https://github.com/openclaw/openclaw/releases/latest)"
github_tag="${github_release##*/}"
case "$github_tag" in v*) github_version="${github_tag#v}" ;; *) exit 1 ;; esac
test "$npm_version" = "$github_version"
printf 'stable version: %s\n' "$npm_version"
```

A healthy image update has this ordering:

1. the input provider is Ready and exports the selected tag/digest;
2. the ResourceSet is Ready and refreshes its ConfigMap;
3. the HelmRelease or Kustomization is Ready;
4. the Deployment is available, or ConfigArr's scheduled Job completes successfully;
5. ResourceSet/provider and workload alerts remain clear for a full normal provider interval.

## Freeze an automatic update

Use the following only for incident response. Persist the chosen freeze immediately in Git after the emergency action.

```bash
kubectl -n <namespace> annotate resourceset <workload>-image \
  fluxcd.controlplane.io/reconcile=disabled --overwrite
kubectl -n <namespace> annotate resourcesetinputprovider <workload>-image \
  fluxcd.controlplane.io/reconcile=disabled --overwrite
```

The generated ConfigMap and deployed workload remain at their last applied image. Re-enable only after deciding whether to resume automation or pin a known-good image:

```bash
kubectl -n <namespace> annotate resourceset <workload>-image \
  fluxcd.controlplane.io/reconcile=enabled --overwrite
kubectl -n <namespace> annotate resourcesetinputprovider <workload>-image \
  fluxcd.controlplane.io/reconcile=enabled --overwrite
```

To freeze every Gitless target, annotate every ResourceSet and InputProvider selected by `app.kubernetes.io/component=image-automation`; then commit the matching annotation changes to Git. Do not re-enable `ImageUpdateAutomation/image-update` for a migrated workload: that would create a second writer.

## Roll back one workload

ResourceSet history and Helm release history are evidence, not an automatic functional rollback. A Pod may be Ready while the service is still broken. Alerting, application probes, and operator judgement decide the rollback.

1. Freeze the workload ResourceSet and provider.
2. Record the known-good `repository`, `tag`, and `digest` from the prior ConfigMap, ResourceSet history, HelmRelease history, or incident record. Use the digest as well as the tag.
3. In the workload's `resourceset-image-automation.yaml`, replace `spec.inputsFrom` with a single static `spec.inputs` item:

   ```yaml
   spec:
     inputs:
       - repository: example.registry/project/image
         tag: "known-good-tag"
         digest: "sha256:known-good-digest"
     wait: true
     resourcesTemplate: |
       # retain the existing ConfigMap template unchanged
   ```

   Remove `inputsFrom` entirely: inline `inputs` and dynamic `inputsFrom` are concatenated by default and are not a fallback relationship.
4. Commit the pin, reconcile through Git, then verify the ConfigMap, HelmRelease/Kustomization, workload availability, and application health.
5. Keep the pin until root cause is resolved. A separate reviewed change can restore `inputsFrom` and resume automatic selection.

For stateful workloads or images that run database migrations, do not rely on automatic Helm rollback. Pin the known-good digest and follow the workload-specific recovery procedure before attempting a downgrade.

## Alerting and validation

`monitoring/configs/resourceset-image-automation-rules.yaml` alerts when a ResourceSet or provider is non-ready, a migrated Deployment is unavailable, or a ConfigArr Job fails. `kube-state-metrics` is configured to export ResourceSet and provider readiness/revision metrics.

Before migrating a policy or changing its filter:

```bash
kustomize build apps/kyrion/<namespace>
flux build kustomization apps --path clusters/kyrion
kubectl apply --server-side --dry-run=server -f apps/base/<workload>/resourceset-image-automation.yaml
```

Validate the provider's selected tag and, where the legacy policy reflects one, digest against the prior ImagePolicy selection before removing a legacy policy. For tag formats that require extraction or non-standard ordering, retain the legacy ImagePolicy until equivalent behavior has been demonstrated.

## Recovery to Flux Image Automation

Use this only if the ResourceSet adapter itself is faulty:

1. Freeze the ResourceSet/provider.
2. Restore the workload's legacy ImageRepository, ImagePolicy, marker, and static image value from Git history, pinned first to the known-good image.
3. Remove the ConfigMap reference from the HelmRelease or Kustomization so the ResourceSet cannot update the workload.
4. Re-enable ImageUpdateAutomation only after it is the only image writer for that workload.
5. Do not delete ResourceSet CRDs, the Flux namespace, or registry Secrets as part of recovery.

## Related documentation

- [Flux Operator migration](flux-operator-migration.md)
- [HelmRelease recovery](helm-release-recovery.md)
- [Flux Operator ResourceSet image automation](https://fluxoperator.dev/docs/resourcesets/image-automation/)
