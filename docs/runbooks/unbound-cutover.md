# CoreDNS forwarding to Unbound

K3s imports the override before its default forward. Kubernetes injects
UNBOUND_SERVICE_HOST and UNBOUND_SERVICE_PORT at Pod creation when service
links are enabled and the port 53 Service already exists in kube-system.
A missing service link produces an unmatched glob warning and leaves the
node resolver in use. This protects bootstrap. It does not provide failover
when the Service has no ready endpoints.

## Activation

1. Confirm two ready Unbound endpoints, passing DNSSEC tests and successful
   Flux reconciliation of the networking configuration. Keep a working API
   connection for rollback. Check the CoreDNS rollout strategy and capacity.
2. A CoreDNS Pod older than the Service needs replacement. A reload alone
   cannot refresh environment variables. With one replica, arrange a
   maintenance window or an approved surge-only rollout before restarting.
3. After the rollout, check CoreDNS readiness and logs. Verify that
   coredns_proxy_request_duration_seconds_count increases for the current
   Unbound Service address using an uncached public name. Confirm that a
   signed answer validates and dnssec-failed.org returns SERVFAIL. Check
   Kubernetes discovery and each private zone from a normal workload.
4. Repeat these checks after restoring the cluster or recreating the Service.
   Replace stale CoreDNS Pods if its address changes.

## Rollback

Revert the forwarding change in Git and reconcile infrastructure configs.
Check that CoreDNS reloads and the node resolvers respond before removing
Unbound. Keep all existing private zone configuration intact.

## Interpreting DNS alerts

- CoreDNSResolutionFailures is a warning. The five-minute estimate from
  increase() can exceed the raw counter delta. Group the CoreDNS error logs
  by name, type and upstream to identify concentrated retries. Do not retry
  a known failing name in every monitoring cycle.
- CoreDNSMultipleDomainsFailing is critical when at least two of the three
  independent public A lookups fail for two minutes. These queries run once
  per minute through the cluster DNS service. They exercise the resolver path
  including its cache. They do not prove every upstream or private zone is healthy.
  Confirm from a second workload before attributing a failure to Unbound.
- CoreDNSChecksMissing warns after five minutes of incomplete probe data.
  Inspect the dns-checks pod, its PodMonitor and Prometheus scrape errors.
  A missing probe is not a DNS failure. The exporter only accepts scrapes
  from Prometheus pods in its namespace and needs egress to CoreDNS on port 53.

Use the following PromQL to compare the latest result for each name (1 is success).

```promql
max by (dns_check) (probe_success{dns_check!=""})
```
