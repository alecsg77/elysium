---
display_name: Developer
description: Run an unprivileged Linux workspace with persistent home and Nix storage, SSH, port forwarding and Docker clients.
verified: false
tags: [kubernetes, nix, development]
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
and the dependencies in the store. A cold start needs access to the two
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

The workspace runs without a privileged container, host mounts or a
mounted Kubernetes ServiceAccount token. It uses Coder's built-in SSH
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

## Docker and Dev Containers

The base image supplies Docker CLI, Compose and Buildx. For a tool image
or a test service, select an explicitly provisioned, isolated Docker engine
with an authenticated context. Treat access to that engine as privileged.
No daemon or connection credentials are provisioned by this template.

```sh
docker context ls
docker --context project-engine version
docker --context project-engine compose config --quiet
```

A remote engine resolves bind mounts on its own host and publishes ports
there. Send a build context or use named volumes for data. Check network
reachability separately before relying on workspace port forwarding.

For migration, keep the old workspace until the new one passes the same
build, tests and restart checks on a clean checkout.

- Map CLI-only Features and version pins to Nix packages. Move required
  lifecycle steps into explicit, repeatable project tasks.
- Review Dockerfile system changes, identity, network assumptions, mounts
  and environment variables individually. Keep secrets out of the flake.
- Where the project requires Docker Compose, local bind mounts or a nested
  development container, evaluate [Coder Dev Containers](https://coder.com/docs/admin/integrations/devcontainers)
  on a dedicated Docker-capable workspace. [Envbox](https://github.com/coder/envbox)
  bundles Sysbox and needs a privileged outer container in the existing
  template. It has a separate trust boundary and lifecycle.
- Retain Envbuilder for repositories that still need their image and Features
  built into the workspace. Developer does not interpret devcontainer.json.
