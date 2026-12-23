---
name: 'troubleshoot-flux'
description: 'Troubleshoot Flux, HelmRelease, Kustomization, and Kubernetes deployment issues in this repository. Use when diagnosing failed reconciliation, pod errors, HelmRelease timeouts, variable substitution failures, or other GitOps deployment problems.'
---

# Troubleshoot Flux

## When To Use
- Use this skill for on-demand diagnostics of Flux or Kubernetes deployment failures.
- Use it when the user provides a failing resource, namespace, issue number, or error message.

## Diagnostic flow

Use the [diagnostic table and investigation record](../../../docs/runbooks/issue-resolution.md#1-find-the-first-failing-dependency).
Start at the named resource and follow the first failing dependency. Use
[historical matches](../knowledge-base-search/SKILL.md) as hypotheses.

- Compare the deployed revision with symptom onset before attributing a failure
  to a recent change. Distinguish stale status from a current failure.
- If access is limited to Git, inspect the affected render and state which
  live condition or event would confirm or disprove the suspected cause.
- Report the minimal sanitized evidence, downstream symptoms, confidence and
  next discriminating check. For a requested resolution plan or repair,
  pass that record to the [resolution workflow](../resolve-issue/SKILL.md).

## Boundaries
- Stay read-only unless the user explicitly changes mode or asks for implementation.
- For an authorized repair, distinguish desired configuration from direct operations using `/docs/runbooks/cluster-maintenance.md`; do not commit disposable maintenance resources solely to remove them later.
- Redact secrets, tokens, kubeconfig data, and private network details.
- Prefer the smallest diagnostic snippet that proves the failure.

## References
- `/docs/troubleshooting/web-troubleshooting.md`
- `/docs/troubleshooting/known-issues.md`
- `/docs/security/secure-troubleshooting.md`
