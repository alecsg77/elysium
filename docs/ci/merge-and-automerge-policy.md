# Pull-request-only merge and auto-merge policy

## Purpose

Every normal repository change follows **branch → pull request → applicable user
authorization → native GitHub squash auto-merge**. This is a safety boundary for the
GitOps control plane: a commit must receive automated validation and the applicable
user authorization before Flux can reconcile it.

Opening a PR is allowed after applicable local validation, but it is a request for
review—not authorization to merge by itself. `PR Validate Simple / validate` and
`Flux Bootstrap Guard / guard` prove automated validation; neither replaces the
applicable user authorization described below.

## Authorization scope

User authorization has three deliberately narrow scopes:

1. **Approved plan.** Approval of an implementation plan automatically authorizes
   native squash auto-merge for a PR whose final changes wholly implement that
   plan. Record the plan reference and covered scope in the PR. No redundant
   per-PR or per-SHA approval is required.
2. **Approved PR.** Explicit approval of a PR authorizes that PR and every
   descendant head SHA created solely by a rebase onto, or a merge from, `main`.
   Mechanical branch synchronization does not require disabling auto-merge or
   requesting approval again.
3. **All other changes.** A substantive change outside an approved plan, or a
   substantive change added after PR approval, is not automatically authorized.
   The PR is the user's final opportunity to review that change: keep or return
   auto-merge to disabled until the user explicitly approves the updated PR.

These scopes do not authorize direct updates to `main`, manual merges, force
pushes, or `--admin` merge bypasses.

The rollout uses the existing `@alecsg77` administrative identity for both the
maintainer and coding agents. The server-side ruleset—not identity separation—blocks
direct updates to `main`; agents must still follow this policy even when an
administrative break-glass path exists. Repository settings may be altered only
through the documented break-glass event.

## Required agent flow

1. Create or update a non-`main` branch.
2. Run applicable local validation, commit, and push only that branch.
3. Open or update a PR targeting `main`. Identify in the PR template whether
   its authorization comes from an approved plan, an explicit PR approval, or is
   still pending. Leave auto-merge disabled while authorization is pending.
4. Report the PR URL, head SHA, validation scope, remaining operational risk, and
   authorization source. A PR wholly covered by an approved plan may proceed without
   a separate PR approval; otherwise wait for explicit PR approval after all
   substantive changes are visible in the PR.
5. Record the plan reference or PR approval in the PR template, then enable native
   squash auto-merge with:

   ```bash
   gh pr merge --auto --squash
   ```

6. Preserve approval and auto-merge through a head SHA created solely by rebasing
   onto, or merging from, `main`. For any other substantive post-approval change,
   disable auto-merge, return to step 3, and obtain final PR-level approval.
7. Never use `--admin`, force-push `main`, manually merge, or merge through a
   direct Git push.
8. Observe the PR until every required context succeeds—normally `PR Validate
   Simple / validate` and `Flux Bootstrap Guard / guard`—and auto-merge completes.
   Correct failures; do not bypass the ruleset.

GitHub review approvals remain optional. The agent-facing explicit approval above is
a separate authorization boundary, even when the ruleset requires zero reviews.

## Required validation

`PR Validate Simple / validate` is always present. It runs YAML lint, Gitleaks, and
the plaintext-Secret guard on every PR, then adds GitOps rendering/schema validation,
local-chart tests, Coder Terraform validation, or Actions/script checks only for
relevant paths.

`Flux Bootstrap Guard / guard` is also always present. It runs from trusted `main`
through `pull_request_target` and freezes the Flux root composition, FluxInstance
source files, and the guard workflow itself. A legitimate bootstrap recovery follows
the break-glass procedure rather than weakening the ordinary PR flow.

Do not make a path-filtered workflow required: a PR outside its paths would leave the
check pending. The simple workflow's one `validate` job and the always-run `guard` job
provide stable contexts for all PRs. See [PR validation](pr-validation.md) for the
complete matrix and known limits.

## Bot update policy

Renovate uses native GitHub squash auto-merge. The required checks and the
up-to-date branch requirement still apply. The following defaults cover stable
SemVer releases tracked by the custom regex and Terraform managers, plus
`actions/checkout` and `actions/upload-artifact` in the read-only knowledge-base
workflow. Examples include Coder CLI, GitHub CLI, Codex and Terraform modules.

| Change | Decision |
| --- | --- |
| Patch, including `0.x` | Auto-merge after CI with no age requirement. |
| Minor, including `0.x` | Auto-merge after CI once the release is at least 72 hours old. |
| Minor with no publication timestamp | Open a PR for review. Some container and Terraform registries omit this field. |
| Major, checksum-only or digest-only | Require review. |
| Prerelease | Ignore when tracking stable releases. |

The age starts at upstream publication. Renovate can pick an older eligible
release while a newer one waits. Check the [Dependency Dashboard](https://github.com/alecsg77/elysium/issues/23)
for pending checks. Keep patches separate from pending minors. Pre-1.0 releases
can break compatibility even on a minor bump. We accept that risk for the
eligible tools and rely on CI and the ability to revert the update.

Orca Worker follows the table above. Renovate updates the runtime version and
the Linux package SHA-256 together. CI validates the Coder template. Runtime
startup, pairing and browser compatibility remain untested by CI. Check them
when reviewing a major release or investigating a regression.

### Exceptions

- Review K3s, the grouped Fission platform, n8n hosting
  manifests and PostgreSQL. Dev Container features and project image base
  changes remain manual by default.
- In the [image catalog](../../images/README.md), only Orca Hub Ubuntu digest
  refreshes bypass digest review. Coder CLI archive version bumps include their
  matching SHA-256 and follow the SemVer table. The image must build and run
  `coder version` as the runtime user.
- Calendar tags have independent rules. Coder enterprise images can auto-merge
  within the same year. [OpenClaw](../runbooks/resourceset-image-automation.md#openclaw-uses-a-git-pin)
  keeps Monday version updates and manual digest-only review.
- Other Actions, including validation, publication and deployment, require
  review. The Flux Bootstrap Guard stays excluded. Renovate pins Actions to
  full SHAs and groups reviewed minor and patch releases separately from
  digest changes. Review releases first, then check which digest changes
  still apply. Dependabot handles security alerts separately.

The required workflow runs [policy tests](../../tests/ci/test-renovate.mjs)
when the policy or its tests change. They use the rule matcher and release
filter from the pinned Renovate image. Verify the internal module paths when
upgrading that image.

## Break-glass

A defective required check may be removed **temporarily** from the ruleset by the
repository owner only. Repair still occurs through a PR with the applicable local
validation recorded manually. Restore the check immediately and add an incident note
to issue #87. Never restore a permanent administrator bypass or use a direct push as
an emergency shortcut.

## Related documentation

- [PR validation](pr-validation.md)
- [Destructive GitOps changes](../runbooks/destructive-gitops-change.md)
- [GitHub break-glass](../runbooks/github-break-glass.md)
