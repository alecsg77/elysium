---
display_name: Developer
description: Persistent home and Nix storage with SSH, port forwarding and optional local Docker via Envbox.
verified: false
tags: [kubernetes, nix, docker, development]
---
# Developer

Use one Kubernetes workspace per project or trust boundary. Keep the toolchain
in the project's reviewed Nix flake and commit its lockfile. A Coder SSH
session and the web terminal use the same environment.

## Prerequisites

Use a Linux amd64 node and an existing workspace namespace. The Coder
provisioner needs in-cluster access to manage Deployments and persistent
volume claims there. The default storage class must support ReadWriteOnce
and writable volumes for UID and GID 1000. Allow space for both the checkout
and the dependencies in the store. A cold start needs access to the selected
container images and the package sources required by the project.

## Architecture

A workspace owns two claims. Stopping removes the Deployment and keeps the
home and the single-user Nix store. Deleting the workspace can delete both
claims. Back up unpublished work before deletion. Each start runs an init
container to copy the Nix CLI and its dependencies from a digest-pinned
image. The offline copy trusts that image for the seed only. Normal Nix
downloads still use signature checks. Keep the image digest pinned and
review updates to the bootstrap, including the experimental read-only
store interface. The CLI is a garbage collection root.

The default mode runs as UID 1000 with all capabilities dropped. Both modes
omit host mounts and the Kubernetes ServiceAccount token and use Coder's SSH
transport. Supply repository credentials through the project's approved
workflow. The template does not clone projects, inject personal GitHub
credentials or run checkout hooks automatically.

## Running a project

From the checkout, inspect the flake, its inputs and any shell hooks before
entering the environment. The following example keeps the flake source
separate from the rest of the checkout. Adjust the path and commands to
the repository. Run commands explicitly in non-interactive sessions.

```sh
nix --version
nix develop path:./dev --no-update-lock-file --command npm ci
nix develop path:./dev --no-update-lock-file --command npm test
```

A warm store can serve a shell offline. A lockfile alone does not populate
the store. Store garbage collection can remove cached project dependencies.
A project requiring local sandboxed builds may need capabilities unavailable
in a restricted pod. Check the binary cache first.

## Local Docker

Choose Docker at creation time for builds, Compose, local bind mounts or
test services. Keep the default for projects that only need Nix. The mode
is fixed because the on-disk user IDs differ. Create a fresh workspace to
switch modes. Never attach disks from one mode directly to the other.

**Restrict template access to trusted users.** Anyone who can select Docker
can request a privileged outer [Envbox](https://github.com/coder/envbox)
container. The namespace must permit this. Envbox runs its own Sysbox and
starts the same base image with an inner Docker daemon. The agent runs as
the inner user. No host Docker socket or node runtime installation is needed.
The inner Docker configuration uses the classic image store for compatibility
with nested Docker 29. Allow extra memory and ephemeral storage for builds.
Images, containers and Docker volumes disappear when the pod is replaced.
Keep durable files under the workspace home.

The seed runs as UID 101000 in Docker mode. Envbox adds 100000 to inner
UID 1000 and assigns user ownership to mount sources directly under
`/home`. The outer `/home/nix` mount becomes `/nix` inside. Recheck
[the mapping](https://github.com/coder/envbox/blob/0.6.10/cli/docker.go)
and repeat the start and restart checks on upgrades.

In a disposable workspace, verify the server and a local bind mount before
running project code. Repeat after stopping and starting the workspace.
Confirm that the Nix shell still works and that Docker starts clean.

```sh
nix --version
test -w /nix/store
docker version
docker compose version
docker buildx version
mkdir -p "$HOME/docker-check"
printf 'ok\n' > "$HOME/docker-check/result"
docker run --rm -v "$HOME/docker-check:/check:ro" alpine cat /check/result
```

## Existing Dev Containers

With Docker enabled, use the [Dev Container CLI](https://github.com/devcontainers/cli)
inside the workspace. Include `devcontainer` in the project's locked Nix
shell for repeatable CLI access. For example, from that shell in a reviewed
checkout with a Dev Container definition, run the following commands.

```sh
devcontainer read-configuration --workspace-folder .
devcontainer up --workspace-folder .
devcontainer exec --workspace-folder . id
```

This runs a child container without Envbuilder. SSH still lands in the parent
workspace. Use `devcontainer exec` for commands in the child. Automatic
startup of discovered projects is disabled. [Coder UI integration](https://coder.com/docs/admin/integrations/devcontainers/integration)
also needs the CLI on the agent's PATH outside the project shell.

Review Features, Dockerfile, Compose, user IDs, hooks and required environment
variables first. Bind sources resolve inside the workspace. Remove or adapt
machine-specific mounts and credentials before startup. Never create a
blanket credential mount to satisfy an existing definition. Keep the previous
workspace until build, tests, port access and recreation work on a fresh
checkout. Projects needing only CLI tools can instead adopt Nix directly.
