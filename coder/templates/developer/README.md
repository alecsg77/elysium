---
display_name: Developer
description: Run multiple project Dev Containers in one Envbox workspace with persistent home and Docker storage.
verified: false
tags: [kubernetes, docker, devcontainers]
---
# Developer

Use one workspace per trust boundary. The parent Coder agent runs in an
Ubuntu workspace with Docker and the [Dev Containers CLI](https://registry.coder.com/modules/devcontainers-cli).
Choose languages, tools and optional [Nix support](https://github.com/devcontainers/features/tree/main/src/nix)
in each project's reviewed Dev Container definition.

## Prerequisites and trust

Restrict this template to trusted users. The namespace must allow a privileged
outer [Envbox](https://github.com/coder/envbox) container. The template uses
the bundled Sysbox runtime on Linux amd64. It mounts neither host directories
nor a Kubernetes service account token. The parent controls all projects
through its Docker daemon. Treat their contents as mutually accessible.
Keep credentials outside project definitions and avoid sharing personal
configuration or the parent Docker socket with children.

The provisioner needs access to manage Deployments and persistent volume
claims in the workspace namespace. Provide a default storage class with
ReadWriteOnce support and registry access for the images and CLI.

## Running projects

Place each Git checkout in a separate directory under the workspace home.
Review its Dockerfile, Features, lifecycle commands and mounts. Start each
approved project from the dashboard or the main agent. Discovery and automatic
startup follow Coder defaults.

The inner image can mount tmpfs over `/tmp` during startup. Envbox forwards
`CODER_AGENT_SOCKET_PATH` and `CODER_AGENT_SCRIPT_DATA_DIR` so both the sync
socket and the CLI installer's working directory remain visible. Script data
lives under `/var/tmp` in the inner container, outside the persistent home.
On first start and after restart, check that the agent is ready and run
`coder exp sync ping` and `devcontainer --version` in the parent workspace.

```sh
coder ssh example.main
docker info --format '{{.Driver}}'
devcontainer --version
devcontainer up --workspace-folder "$HOME/projects/demo"
```

Wait for the project agent to connect. From the client, use
`coder ssh example.demo` for direct access. Check the actual agent name,
remote user and checkout directory. Images need a trusted CA bundle for
TLS and must allow Coder to install its agent. Shell automation may also
require Bash. See [Coder Dev Containers](https://coder.com/docs/workspaces/devcontainers).

## Storage and restart checks

Separate claims hold the home directory and Docker storage. Inner and
outer engines have distinct data directories. The inner daemon uses the
classic Docker image store so image layers and container metadata survive
pod replacement together. Verify this setting again on Docker upgrades.

Use named volumes for project state such as a Nix store. Keep the tool
version and user IDs compatible across rebuilds. Check disk use with
`docker system df -v` and storage metrics. Image layers and build cache
can overlap. Requested capacity may not be a hard quota.

Before adopting an upgrade, stop and start a disposable workspace with
two projects. Check both claims, image IDs, named volume data, files and
direct SSH after starting the projects again. Inspect container status
before rebuilding. Back up unpublished work and volume data before
deleting a workspace, which can remove both claims.
