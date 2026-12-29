terraform {
  required_version = ">= 1.9"
  required_providers {
    coder = {
      source  = "coder/coder"
      version = ">= 2.13, < 3.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.2"
    }
  }
}
provider "coder" {}
provider "kubernetes" {}

variable "namespace" {
  type        = string
  default     = "coder"
  description = "Existing workspace namespace."
}

data "coder_workspace" "me" {}
data "coder_workspace_owner" "me" {}

data "coder_parameter" "cpu" {
  name         = "cpu"
  display_name = "CPU cores"
  type         = "number"
  default      = "4"
  mutable      = true
  validation {
    min = 1
    max = 8
  }
}

data "coder_parameter" "memory" {
  name         = "memory"
  display_name = "Memory (GiB)"
  type         = "number"
  default      = "6"
  mutable      = true
  validation {
    min = 2
    max = 16
  }
}

data "coder_parameter" "disk" {
  for_each     = { home = "Home", docker = "Docker storage" }
  name         = "${each.key}_disk_size"
  display_name = "${each.value} (GiB)"
  type         = "number"
  default      = each.key == "home" ? "10" : "30"
  mutable      = false
  validation {
    min = 5
    max = 100
  }
}

locals {
  # Keep the inner daemon's data separate from Envbox's own daemon.
  docker_paths = {
    outer-docker     = "/var/lib/docker"
    outer-containers = "/var/lib/containers"
    inner-docker     = "/var/lib/coder/docker"
    inner-containers = "/var/lib/coder/containers"
  }
  name = "developer-${data.coder_workspace.me.id}"
  labels = {
    "app.kubernetes.io/name" = "coder-developer"
    "coder.workspace_id"     = data.coder_workspace.me.id
    "coder.owner"            = data.coder_workspace_owner.me.id
  }
}

resource "coder_agent" "main" {
  os   = "linux"
  arch = "amd64"
  dir  = "/home/coder"
  display_apps {
    vscode                 = false
    vscode_insiders        = false
    ssh_helper             = true
    port_forwarding_helper = true
    web_terminal           = true
  }
  metadata {
    key          = "cpu"
    display_name = "CPU"
    script       = "coder stat cpu"
    interval     = 15
    timeout      = 3
  }
  metadata {
    key          = "memory"
    display_name = "Memory"
    script       = "coder stat mem"
    interval     = 15
    timeout      = 3
  }
}

module "devcontainers-cli" {
  count                     = data.coder_workspace.me.start_count
  source                    = "registry.coder.com/coder/devcontainers-cli/coder"
  version                   = "2.0.1"
  agent_id                  = coder_agent.main.id
  devcontainers_cli_version = "0.93.0"
  start_blocks_login        = true
}

resource "kubernetes_persistent_volume_claim_v1" "disk" {
  for_each         = data.coder_parameter.disk
  wait_until_bound = false
  metadata {
    name      = "${local.name}-${each.key}"
    namespace = var.namespace
    labels    = local.labels
  }
  spec {
    access_modes = ["ReadWriteOnce"]
    resources {
      requests = { storage = "${each.value.value}Gi" }
    }
  }
  lifecycle {
    ignore_changes = all
  }
}

resource "kubernetes_deployment_v1" "developer" {
  count = data.coder_workspace.me.start_count
  metadata {
    name      = local.name
    namespace = var.namespace
    labels    = local.labels
  }
  spec {
    replicas = 1
    strategy {
      type = "Recreate"
    }
    selector {
      match_labels = local.labels
    }
    template {
      metadata {
        labels = local.labels
      }
      spec {
        automount_service_account_token = false
        enable_service_links            = false
        node_selector                   = { "kubernetes.io/arch" = "amd64" }
        # Configure only the inner engine before it starts. Docker 29's
        # containerd store otherwise loses snapshots on pod replacement.
        init_container {
          name    = "docker-config"
          image   = "busybox:1.38.0"
          command = ["/bin/sh", "-ec", "printf '%s\\n' '{\"features\":{\"containerd-snapshotter\":false}}' > /config/daemon.json"]
          security_context {
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          volume_mount {
            name       = "docker-config"
            mount_path = "/config"
          }
        }
        container {
          name    = "dev"
          image   = "ghcr.io/coder/envbox:0.6.10"
          command = ["/envbox", "docker"]
          security_context {
            privileged = true
          }
          resources {
            requests = { cpu = "250m", memory = "512Mi" }
            limits   = { cpu = data.coder_parameter.cpu.value, memory = "${data.coder_parameter.memory.value}Gi" }
          }
          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.main.token
          }
          env {
            name  = "CODER_INNER_IMAGE"
            value = "codercom/enterprise-node:ubuntu-20261228"
          }
          env {
            name  = "CODER_BOOTSTRAP_SCRIPT"
            value = coder_agent.main.init_script
          }
          dynamic "env" {
            for_each = {
              # Late /tmp mounts can hide both the sync socket and the CLI installer's working directory.
              CODER_AGENT_SOCKET_PATH     = "/home/coder/.coder/agent.sock"
              CODER_AGENT_SCRIPT_DATA_DIR = "/var/tmp"
              CODER_INNER_ENVS            = "CODER_AGENT_SOCKET_PATH,CODER_AGENT_SCRIPT_DATA_DIR"
              CODER_AGENT_URL             = data.coder_workspace.me.access_url
              CODER_INNER_USERNAME        = "coder"
              CODER_INNER_HOSTNAME        = data.coder_workspace.me.name
              CODER_MOUNTS                = "/home/coder:/home/coder,/etc/coder-inner-docker:/etc/docker:ro"
              CODER_ADD_FUSE              = "false"
              CODER_ADD_TUN               = "false"
              CODER_CPUS                  = data.coder_parameter.cpu.value
              CODER_MEMORY                = tostring(tonumber(data.coder_parameter.memory.value) * 1073741824)
            }
            content {
              name  = env.key
              value = env.value
            }
          }
          volume_mount {
            name       = "home"
            mount_path = "/home/coder"
          }
          volume_mount {
            name       = "docker-config"
            mount_path = "/etc/coder-inner-docker"
          }
          volume_mount {
            name       = "sysbox"
            mount_path = "/var/lib/sysbox"
          }
          dynamic "volume_mount" {
            for_each = local.docker_paths
            content {
              name       = "docker"
              mount_path = volume_mount.value
              sub_path   = volume_mount.key
            }
          }
        }
        volume {
          name = "docker-config"
          empty_dir {}
        }
        volume {
          name = "sysbox"
          empty_dir {}
        }
        dynamic "volume" {
          for_each = kubernetes_persistent_volume_claim_v1.disk
          content {
            name = volume.key
            persistent_volume_claim {
              claim_name = volume.value.metadata[0].name
            }
          }
        }
      }
    }
  }
}

resource "coder_metadata" "developer" {
  count       = data.coder_workspace.me.start_count
  resource_id = kubernetes_deployment_v1.developer[0].id
  item {
    key   = "CPU"
    value = data.coder_parameter.cpu.value
  }
  item {
    key   = "Memory"
    value = "${data.coder_parameter.memory.value} GiB"
  }
  dynamic "item" {
    for_each = data.coder_parameter.disk
    content {
      key   = item.key
      value = "${item.value.value} GiB"
    }
  }
}
