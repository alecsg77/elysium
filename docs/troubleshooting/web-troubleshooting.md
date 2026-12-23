# Troubleshooting through GitHub Issues

1. Search [known issues](known-issues.md) and existing issues for the symptom.
   Open a **Troubleshooting Request** if the cause is unclear or a **Bug Report**
   if you can reproduce a specific defect.
2. Follow the [issue resolution runbook](../runbooks/issue-resolution.md).
   Use its investigation record for the issue description or a follow-up.
   Apply the [redaction guide](../security/secure-troubleshooting.md) before posting.
3. Link separate bugs for independent causes. Link the proposed PR to its issue
   and record the verification result or pending check in the same thread.
   Keep the attempt history visible across handoffs.

For recurring problems, run **Extract Knowledge Base Candidate** manually with
the issue number. Review and sanitize the generated entry before proposing an
update to [known issues](known-issues.md) through a documentation PR.
