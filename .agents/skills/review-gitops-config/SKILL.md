---
name: 'review-gitops-config'
description: 'Review Kubernetes manifests, HelmRelease values, Flux resources, and Kustomize overlays in this repository. Use when asked to review GitOps config, inspect YAML changes, audit manifests, or check Flux and security best practices.'
---

# Review GitOps Config

## When To Use
- Use this skill for repository reviews of YAML, HelmRelease, Kustomization, or cluster config changes.
- Use it for pre-merge or pre-commit review requests focused on correctness, security, and regressions.

## Review Priorities
1. Security and plaintext secret exposure.
2. Flux dependency ordering and reconciliation behavior.
3. Kubernetes validity, resource safety, and health checks.
4. Helm values correctness and pinned versions.
5. Kustomize overlay hygiene and environment separation.
6. Missing validation or testing steps.

## Review evidence

Use the [validation guide](../../../docs/standards/validation.md) for affected
renders and [workload access checks](../../../docs/security/README.md#review-workload-access)
when permissions, credentials or exposure change. Compare the effective
resources before and after the patch. Trace a changed reference to its
consumer and identify any resources that would disappear.

## Output rules

- Order findings by severity. Give the source location, triggering condition,
  observed evidence, impact and smallest corrective action.
- Separate verified defects from untested assumptions and optional hardening.
  List checks run and residual gaps even when there are no findings.

## References
- `/docs/standards/repository-structure.md`
- `/docs/security/secret-management.md`
- `/docs/ci/pr-validation.md`
