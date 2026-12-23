# Pull-request validation

The repository has two required pull-request checks:

- **`PR Validate Simple / validate`** validates ordinary repository configuration
  with direct, maintained tools.
- **`Flux Bootstrap Guard / guard`** freezes the small set of files that defines the
  Flux reconciliation trust root.

`PR Validate Simple` is a `pull_request` workflow: its token is read-only, checkout
credentials do not persist, and it receives no repository or environment secrets,
kubeconfig, or cluster access. The workflow deliberately treats a pull request as
reviewable homelab configuration rather than hostile code. A contributor can change
the workflow in the same PR; that risk is accepted in exchange for a simple,
maintained validation path and is bounded by the read-only token, no privileged
credentials, the separate bootstrap guard, and human approval of the current diff.

## `PR Validate Simple / validate`

These checks run on every pull request:

| Check | Purpose |
| --- | --- |
| `yamllint .` | YAML syntax and repository formatting policy. |
| Gitleaks | Detects secrets in the pull-request diff using `.gitleaks.toml`. |
| Plaintext Secret guard | Rejects changed YAML `kind: Secret` manifests under GitOps and Fission paths, except for the verified service-account-token scaffold described below. |

Additional checks are selected from the pull-request file list:

| Changed path | Additional validation |
| --- | --- |
| `apps/`, `clusters/`, `infrastructure/`, `monitoring/`, `.github/schemas/` | Build `clusters/kyrion/`; render the five Flux apply surfaces; validate each with strict kubeconform using Kubernetes defaults, local schemas, and the commit-pinned CRD catalog. |
| `charts/`, chart version guard or its tests | Check chart version increases, then run `helm lint` and `helm unittest` for `charts/cron-job` and `charts/onechart`. |
| `coder/templates/` | Browser parameter validation, then `terraform fmt -check`, `init -backend=false`, `validate` and available tests for every current template root. |
| `images/`, image publication workflow/helpers/tests | Validate stable SemVer increments, test image selection and registry guards, then build only new/changed `images/<name>/context` inputs for Linux amd64, without publishing. |
| `.github/workflows/`, `scripts/` | actionlint plus shell syntax checks. |

Local HelmReleases use `ChartVersion`. Increase the affected chart's top-level
`Chart.yaml` version whenever packaged files change, including vendored dependencies,
templates, defaults and schemas. CI compares the proposed merge with the PR base
using SemVer precedence. Both charts exclude their top-level `tests/` via
`.helmignore`. Application values in HelmReleases can change independently.
Changes elsewhere in the repository no longer produce a new local chart version.

The five Flux surfaces are `apps`, `infra-controllers`, `infra-configs`,
`monitoring-controllers`, and `monitoring-configs`. The aggregate `apps/base` catalog
is intentionally not rendered: some base HelmRelease names collide before an overlay
assigns namespaces.

Fission specifications receive the always-on YAML and Secret checks. There is no
separate policy engine or cluster-backed Fission validation in the required check.

## `Flux Bootstrap Guard / guard`

The bootstrap guard is a deliberately narrow, trusted-base `pull_request_target`
workflow. It uses a read-only token and GitHub's pull-request file-list API only; it
does not check out or execute proposed content.

It rejects normal pull requests that change any of these immutable paths:

- `.github/workflows/flux-bootstrap-guard.yml`;
- `clusters/kyrion/kustomization.yaml`, `apps.yaml`, `infrastructure.yaml`, or
  `monitoring.yaml`;
- `infrastructure/configs/flux-instance/kustomization.yaml`, `repository.yaml`, or
  `release.yaml`;
- `infrastructure/controllers/system-upgrade/controller.yaml`.

Those files define the Flux root composition, child reconciliation paths, FluxInstance
chart and `instance.sync` source, and the System Upgrade controller's independent
GitRepository/Kustomization source boundary. Freezing whole files keeps this guard
small and prevents a syntactically valid PR from moving future Flux reconciliation to
an unreviewed source. It deliberately does not restore the retired critical-resource
diff engine, quality ratchet, Checkov scans, report parsers, or R1/R2 intent protocol.

A legitimate bootstrap recovery or source change uses
[GitHub break-glass](../runbooks/github-break-glass.md), keeping `validate` required
while temporarily removing only `guard`. Ordinary application and infrastructure
changes are unaffected.

## Secret handling

Plain Kubernetes `Secret` manifests are not permitted in GitOps or Fission source.
The only exception is
`infrastructure/configs/ci/copilot-agent-rbac/secret.yaml`, which must remain a
`kubernetes.io/service-account-token` scaffold with the verified name, namespace, and
service-account annotation and without `data` or `stringData`.

`.gitleaks.toml` permits a complete Bitnami SealedSecret ciphertext-shaped scalar
line. Gitleaks evaluates lines rather than YAML structure, so a deliberately crafted
plaintext value with exactly that shape is an accepted narrow residual risk. Ordinary
plaintext adjacent to ciphertext remains scanned. The tracked
`apps/base/coder/secret.yaml` is historical plaintext-Secret debt: do not change it
until its credential has been rotated and migrated to a SealedSecret or native Secret
reference.

## Runtime protection for destructive changes

The CI checks are not a general resource-diff policy engine. High-impact data,
namespace, and recovery-access resources instead use Flux/Kubernetes/Helm retention
annotations. Those annotations can leave intentionally removed resources orphaned;
this is a conscious tradeoff against automatic loss of data or access.

Follow [Destructive GitOps changes](../runbooks/destructive-gitops-change.md): first
remove the applicable runtime protection in one healthy PR and allow Flux to
reconcile, then make the removal or destructive change in a later PR. Backup and
restore evidence remains an operational requirement for persistent data.

## What green checks mean—and do not mean

Green required checks mean the selected source validation, Flux/Kustomize rendering,
Kubernetes schema validation, and immutable bootstrap-path guard completed
successfully. They do **not** certify:

- production-grade hardening or a generic Kubernetes security posture;
- remote Helm chart rendering or runtime behavior of a HelmRelease;
- successful Flux reconciliation in the cluster;
- application-level tests, backup restore drills, Sealed Secrets key recovery, or
  out-of-band administrator access.

Use Flux status and the relevant application/runbook checks after merge for those
operational guarantees.

## Local equivalents

Run the smallest applicable set before opening a PR:

```bash
yamllint .
kustomize build clusters/kyrion/
flux build kustomization apps --path clusters/kyrion --dry-run
flux build kustomization infra-controllers --path clusters/kyrion --dry-run
flux build kustomization infra-configs --path clusters/kyrion --dry-run
flux build kustomization monitoring-controllers --path clusters/kyrion --dry-run
flux build kustomization monitoring-configs --path clusters/kyrion --dry-run
# Requires python3-yaml and python3-semver. Compare committed changes against the base.
/usr/bin/python3 tests/ci/test-chart-versions.py
/usr/bin/python3 scripts/ci/check-chart-versions.py origin/main
helm lint charts/cron-job
helm lint charts/onechart
helm unittest charts/cron-job
helm unittest charts/onechart
actionlint .github/workflows/pr-validate-simple.yml
actionlint .github/workflows/flux-bootstrap-guard.yml
```

For a changed Coder template, run `terraform fmt -check -recursive`,
`terraform init -backend=false`, and `terraform validate -no-color` in the template
directory. The workflow verifies the local schema checksum before kubeconform and
fails when a rendered resource has no schema; do not add `-ignore-missing-schemas`.
