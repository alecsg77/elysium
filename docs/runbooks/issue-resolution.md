# Resolve a deployment issue

Use this procedure for a reported incident, from the first observation through
verification. Keep the record locally or in an authorized issue tracker. A
maintainer can pick up the same record halfway through an investigation.

Start with the symptom, impact, last known good state and time window. Use Git
and authorized read-only observations. If access is missing, mark the live
checks pending and identify the smallest observation needed from an operator.
Timing depends on the affected controllers' reconciliation intervals.

## 1. Find the first failing dependency

Search [known issues](../troubleshooting/known-issues.md) and prior reports by
resource kind and a sanitized error fragment. Check the version and failure
mode before reusing a fix. Use only the steps needed to distinguish the causes.

| Check | Evidence to collect | Decision |
| --- | --- | --- |
| Health | Scope of failures, source availability and revision, controller readiness | If several workloads share a failing source or controller, investigate it first. |
| Resource status | Follow ownership and dependencies from the symptom. Compare desired and observed generation, conditions and last applied revision where available. | A waiting dependency points upstream. A stale condition leaves the current result unknown. |
| Logs | Narrow the time range to the failing reconciliation. For a restart, inspect the previous container if available. | Keep the first relevant error and identify which component emitted it. |
| Timeline | Put changes, reconciliations, scheduling events and symptom onset in one time zone. | Test whether the suspected change actually reached the workload before onset. |
| Configuration | Compare the affected overlay at the deployed revision with the last good render and the proposed change. | Check differences against the [validation guide](../standards/validation.md). |

For example, with read access and the affected resource names set locally,
inspect the controller managing the failing stage. Use equivalent read-only
views if the CLIs are unavailable.

```sh
flux get kustomization "$KUSTOMIZATION" -n "$FLUX_NAMESPACE"
flux get helmrelease "$RELEASE" -n "$NAMESPACE"
kubectl get events -n "$NAMESPACE" --field-selector "involvedObject.name=$POD" --sort-by=.metadata.creationTimestamp
kubectl logs -n "$NAMESPACE" "$POD" -c "$CONTAINER" --since=15m --tail=80
```

Look for the expected revision and readiness, then correlate timestamps and
reasons. Events expire and log windows can miss the failure. Follow the
[redaction procedure](../security/secure-troubleshooting.md) before sharing.

### Investigation record

- **Impact and baseline** — expected behavior, observed symptom and time window.
- **Evidence** — resource, revision, time and minimal sanitized observation.
- **Assessment** — likely cause, downstream effects, confidence and supporting evidence.
- **Open question** — strongest alternative and the observation that would distinguish it.

For example, a source fetch failure followed by three waiting releases suggests
one shared cause. A pod that was already crashing at the last good revision
needs separate investigation. Track independent causes separately.

## 2. Choose a bounded correction

For each cause, record the proposed change, affected resources, prerequisites,
risks, success test, rollback trigger and recovery path. Preserve the known
good revision. Use the [maintenance decision table](cluster-maintenance.md)
to distinguish authorized direct recovery from a desired configuration change.
Diagnosis alone grants read access only.

For a lasting change, validate the smallest diff and follow the
[PR and approval policy](../ci/merge-and-automerge-policy.md). Record the
authorization and its scope. Follow the [protected resource procedure](destructive-gitops-change.md)
and [backup contract](backup-and-restore.md) where applicable. A Git revert
can restore configuration while a data migration may need separate recovery.

## 3. Verify and decide

After rollout, confirm the expected revision reached the relevant controller,
check dependencies and workload readiness, then repeat the original symptom
test safely. For a scheduled failure, check the next relevant execution.
A green PR or a Ready release alone cannot establish recovery.

| Outcome | Next step |
| --- | --- |
| Pending revision, missing access or inconclusive test | Record the pending observation. Avoid another change while the result is unknown. |
| Regression or risk to data or access | Stop immediately. Apply only an authorized recovery plan or escalate with the evidence. |
| Applied correction failed its success test | Record the hypothesis, revision or action, result and new evidence. Reassess the cause before proposing a different correction. |
| Original behavior restored and no observed regression | Record the passing test and revision. Close the issue only within the authorized scope. |

Count failed, applied corrections per cause across handoffs. CI failures,
polls and controller retries do not consume attempts. After three failures,
stop further repair attempts and request maintainer review. Include the
attempt history, common failure pattern, current impact, recovery options and
the decision needed. Escalate earlier if the next action is unsafe or no new
evidence supports it. Resume when the maintainer has reviewed the approach
and authorized the next step.

For a reusable fix, record symptoms, distinguishing evidence, applicable
versions and the verified result in [known issues](../troubleshooting/known-issues.md).
The [issue tracker guide](../troubleshooting/web-troubleshooting.md) describes
the optional candidate extraction workflow.
