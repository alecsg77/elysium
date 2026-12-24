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
Selkies listens on the pod network without authentication. The owner restriction
applies only through the Coder proxy. Use only in a trusted test namespace.
This template does not install a NetworkPolicy or restrict egress.

## Architecture

The Coder agent runs in its own container. The Chromium container mounts the
profile PVC at `/config` and uses a memory-backed `/dev/shm`. Neither container
automatically mounts a Kubernetes service account token. The Coder agent proxies
the owner-only desktop on pod loopback. No Kubernetes Service or Ingress is
created. CDP is a loopback listener without its own authentication.

Stopping the workspace removes the deployment and preserves the PVC. Deleting
the workspace deletes the PVC. A site can expire a login independently of the
profile. The stop hook requests a clean Chromium exit. On startup the init container removes stale Chromium lock symlinks from the dedicated profile.

## Acceptance test

1. Open Chromium from the workspace. Visit an approved test page and create a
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
