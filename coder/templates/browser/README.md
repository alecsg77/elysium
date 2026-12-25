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
> Use synthetic data only. Cookies and existing credentials can persist.
> Anyone with workspace terminal or port-forward
> access can control the browser. Do not sign in, share ports, or use real cookies.

## Prerequisites

The Coder deployment needs wildcard app routing and a default storage class.
The runtime must allow Chromium to create unprivileged user namespaces and
install its seccomp filters. Check this again after runtime policy changes.
Use a trusted test namespace. Selkies and CDP trust processes inside the pod.
This template does not install a NetworkPolicy or restrict egress.

## Architecture

The Coder agent runs in its own container. The app bar shows Chromium and
the web terminal. Hiding desktop and CLI shortcuts does not change SSH or
port forwarding permissions. No IDE server or file manager is installed.

The Chromium container mounts the profile PVC at `/config` and uses a
memory-backed `/dev/shm`. Neither container
automatically mounts a Kubernetes service account token. The Coder agent proxies
the owner-only desktop on pod loopback. No Kubernetes Service or Ingress is
created. Selkies (3000 and 3001) and CDP (9222) bind to loopback without
their own authentication. Verify all three listeners after image updates.

Before starting LinuxServer's init process, the container removes the standalone
`--no-sandbox` argument from `wrapped-chromium` in its ephemeral filesystem.
Startup fails if the wrapper is missing or still contains that flag. This
preserves the desktop integration and leaves the persistent profile untouched.

`HARDEN_DESKTOP` restricts desktop terminals, privilege escalation and
Selkies commands, printing and file transfers. The Coder agent runs separately.
Machine policies disable saving new passwords and Google browser sync on
every start. They do not erase existing passwords or block website logins.

Stopping the workspace removes the deployment and preserves the PVC. Deleting
the workspace deletes the PVC. A site can expire a login independently of the
profile. The stop hook runs Bash as `abc` using `s6-setuidgid`. It uses
`curl` and `jq` to close page tabs over loopback CDP and waits for Chromium
to release its profile lock. Check these tools and recent cookie persistence
after image updates. On startup the init container removes stale Chromium
lock symlinks from the dedicated profile.

## File exchange

Each pod has one 256 MiB memory-backed `emptyDir` shared by both directions.
Only the init container mounts its root. The agent and browser user share a
numeric UID so private files are readable. Separate subpath mounts enforce
the write direction. The agent has no profile mount.

- Stream an approved file to `/exchange/uploads` via `coder ssh` without a
  terminal. Chromium reads it through a file input using CDP
  `DOM.setFileInputFiles`.
- Set CDP `Browser.setDownloadBehavior` to allow downloads into
  `/exchange/downloads` for the transfer. Restore the default afterwards.
  Wait for completion, then retrieve the expected file via the agent's
  read-only mount. Check size and type, reject links and verify the checksum.

Use unique names and trusted paths. Treat downloaded content as untrusted.
The directories survive a container restart and disappear with the pod.
Copy out any required documents before workspace stop or autostop.
Browser history and copies saved elsewhere in the profile can persist.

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
   to the pod IP. Open Chromium from the workspace. Check `chrome://sandbox`
   for PID and network namespaces and Seccomp-BPF. Verify the renderer
   processes have no `--no-sandbox` flag and report `Seccomp: 2` in
   `/proc/<pid>/status`. In `chrome://policy`, check that
   `PasswordManagerEnabled=false` and `SyncDisabled=true` are mandatory
   machine policies with status OK. Visit an approved test page and create a
   disposable bookmark. Keep the browser open.
2. From a trusted client authenticated to Coder, run
   `coder port-forward <workspace> --tcp 127.0.0.1:19222:9222`.
   Inspect `http://127.0.0.1:19222/json/list` and verify the visible page.
   CDP clients must attach to that page and disconnect without closing Chromium.
3. With automation paused, change the page manually. Re-read its state over CDP
   before resuming. Stop the tunnel when finished.
4. Stop and start the workspace. Confirm the bookmark persists and the tunnel
   reconnects. A second workspace must not have the bookmark.
5. Upload a synthetic PDF to a local test form, download the response and
   compare its SHA-256 with the original. Check the reverse writes fail on
   both mounts and the directories are empty after a stop and start.
6. Before any real use, validate renderer sandboxing, credential handling,
   workspace permissions, port sharing restrictions and an exclusive handoff.
