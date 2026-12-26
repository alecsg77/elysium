# Validate a GitOps change

Start with the affected resource and trace it from source to consumer.
Use the [repository layout](repository-structure.md) to identify ownership
and the [CI matrix](../ci/pr-validation.md) for path-specific checks.

## Render the affected scope

Run the applicable commands from the repository root with local variables
set to the target names. Inspect rendered output locally for sensitive values.

```sh
git diff --check
yamllint .
kustomize build "apps/base/$APP"
kustomize build "apps/$CLUSTER/$NAMESPACE"
```

For infrastructure, build the changed controller or configuration directory
and its [cluster wrapper](infrastructure-organization.md). For a shared base,
inspect every affected overlay. The aggregate application catalog can contain
duplicate names before namespace assignment. Use individual bases and the
actual Flux targets described in the CI matrix.

Compare the previous and proposed renders by API group, kind, namespace and
name. Investigate unexpected additions, removals and ownership transfers,
especially objects subject to pruning. Trace these checks as applicable.

| Layer | What to verify |
| --- | --- |
| Kustomize | Confirm each patch selects the intended objects. Check namespace placement, generated names and references inside custom resources. A renamed ConfigMap must still resolve from its consumer. |
| Flux | Check source, path and dependency order. A controller and its CRDs must be ready before dependent resources. Verify that substitution inputs exist and that expressions meant for the workload survive Flux substitution. |
| Helm | Check chart source, version, CRD prerequisites and upgrade notes. Trace each values reference to the correct namespace and key, then check inline overrides. Inspect the resulting workloads. |
| Kubernetes | Match workload selectors to pod labels, Service selectors to pods, target ports to listeners and ingress backends to Service ports. Check probe paths and startup timing against actual behavior. |
| State and access | Review volume identity, mounts, retention, workload identity and [access changes](../security/README.md#review-workload-access). Unexpected replacement warrants investigation before rollout. |

## Chart changes

For a new or upgraded chart, render the selected version with representative
non-sensitive values. Include the settings that exercise changed templates.

```sh
helm template "$RELEASE" "$CHART" --version "$VERSION" --namespace "$NAMESPACE" -f "$VALUES_FILE"
```

For a local chart, run `helm lint` and `helm unittest` on its directory and
check the [chart version policy](../ci/pr-validation.md). A rendered
HelmRelease describes the desired release. Its chart can still produce
invalid resources or ignore a misspelled value.

## Record the result

- Identify the revision, target, commands, results and any checks still pending.
- Define an observable success condition and rollback trigger before rollout.
  Follow the [retention procedure](../runbooks/destructive-gitops-change.md)
  for protected resources.
- After reconciliation, [verify the deployed revision and workload behavior](../runbooks/issue-resolution.md#3-verify-and-decide).
  Keep live observations distinct from local rendering and CI results.
