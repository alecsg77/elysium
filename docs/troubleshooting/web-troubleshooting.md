# Troubleshooting through GitHub Issues

1. Search [known issues](known-issues.md) and existing issues for the symptom.
   Open a **Troubleshooting Request** if the cause is unclear or a **Bug Report**
   if you can reproduce a specific defect.
2. Record the impact, expected behavior, onset, recent changes and checks already
   attempted. Follow the [redaction guide](../security/secure-troubleshooting.md)
   before sharing evidence in this public repository.
3. A maintainer with cluster access can use the
   [Flux troubleshooting workflow](../../.agents/skills/troubleshoot-flux/SKILL.md).
   Check Flux health and resource conditions, inspect relevant logs and events,
   then compare the deployed revision with the manifests. Record the first
   failing resource and distinguish it from downstream symptoms.
4. Link separate bugs for independent causes. Document the proposed fix,
   validation and rollback. Follow the [PR policy](../ci/merge-and-automerge-policy.md)
   for GitOps changes.
5. After reconciliation, check the affected resource and reproduce the original
   scenario. Record the result before closing the issue.

For recurring problems, run **Extract Knowledge Base Candidate** manually with
the issue number. Review and sanitize the generated entry before proposing an
update to [known issues](known-issues.md) through a documentation PR.
