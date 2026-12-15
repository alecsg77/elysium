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
