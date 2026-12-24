---
display_name: Browser
description: Run an on-demand Chromium desktop with a separate persistent profile per Kubernetes workspace.
verified: false
tags: [kubernetes, chromium, browser]
---
# Browser

This proof of concept runs LinuxServer Chromium with Selkies in one Kubernetes
pod per workspace. Use a separate workspace for each test identity.

> [!WARNING]
> Use synthetic data only. The upstream launcher disables the Chromium sandbox
> and uses basic password storage. Anyone with workspace terminal or port-forward
> access can control the browser. Do not sign in, share ports, or use real cookies.

## Prerequisites

The Coder deployment needs wildcard app routing and a default storage class.
Use a trusted test namespace. Selkies and CDP trust processes inside the pod.
This template does not install a NetworkPolicy or restrict egress.

## Architecture

The Coder agent runs in its own container. The Chromium container mounts the
profile PVC at `/config` and uses a memory-backed `/dev/shm`. Neither container
automatically mounts a Kubernetes service account token. The Coder agent proxies
the owner-only desktop on pod loopback. No Kubernetes Service or Ingress is
created. Selkies (3000 and 3001) and CDP (9222) bind to loopback without
their own authentication. Verify all three listeners after image updates.

Stopping the workspace removes the deployment and preserves the PVC. Deleting
the workspace deletes the PVC. A site can expire a login independently of the
profile. The stop hook requests a clean Chromium exit. On startup the init container removes stale Chromium lock symlinks from the dedicated profile.

## Updates

Renovate's Terraform manager reads the literal Chromium image in the pod
spec. The `latest` tag selects the upstream channel for update checks. The
SHA-256 digest pins the actual image, even on a cold start. LinuxServer has
reset its build numbers in the past. Review digest updates manually, repeat
the acceptance test and check `chrome://sandbox` after image changes.

The repository rules detect Alpine image literals automatically. Renovate's
Terraform manager tracks the Terraform and provider constraints. The Coder
server supplies the workspace agent. Chromium and Selkies ship together in
the LinuxServer image.

## Acceptance test

1. Verify the desktop and CDP respond on loopback and refuse connections
   to the pod IP. Open Chromium from the workspace. Visit an approved test page and create a
   disposable bookmark. Keep the browser open.
2. From a trusted client authenticated to Coder, run
   `coder port-forward <workspace> --tcp 127.0.0.1:19222:9222`.
   Inspect `http://127.0.0.1:19222/json/list` and verify the visible page.
   CDP clients must attach to that page and disconnect without closing Chromium.
3. With automation paused, change the page manually. Re-read its state over CDP
   before resuming. Stop the tunnel when finished.
4. Stop and start the workspace. Confirm the bookmark persists and the tunnel
   reconnects. A second workspace must not have the bookmark.
5. Before any real use, validate renderer sandboxing, credential handling,
   workspace permissions, port sharing restrictions and an exclusive handoff.
