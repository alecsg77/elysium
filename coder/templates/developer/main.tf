terraform {
  required_version = ">= 1.9"
  required_providers {
    coder = {
      source  = "coder/coder"
      version = ">= 2.12, < 3.0"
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

data "coder_parameter" "docker" {
  name         = "docker"
  display_name = "Local Docker via Envbox"
  description  = "Requires a privileged outer container. Use only for trusted projects. Docker data is temporary."
  type         = "bool"
  default      = "false"
  mutable      = false
}

data "coder_parameter" "cpu" {
  name         = "cpu"
  display_name = "CPU cores"
  type         = "number"
  default      = "2"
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
  default      = "2"
  mutable      = true
  validation {
    min = 2
    max = 16
  }
}

data "coder_parameter" "disk" {
  for_each     = { home = "Home", nix = "Nix store" }
  name         = each.key == "home" ? "home_disk_size" : "nix_disk_size"
  display_name = "${each.value} (GiB)"
  type         = "number"
  default      = "10"
  mutable      = false
  validation {
    min = 5
    max = 100
  }
}

locals {
  docker = tobool(data.coder_parameter.docker.value)
  # Envbox 0.6.10 maps inner UID/GID 1000 to 101000 in the outer pod.
  seed_id        = local.docker ? 101000 : 1000
  base           = { image = "codercom/enterprise-base:ubuntu-20261228" }
  envbox         = { image = "ghcr.io/coder/envbox:0.6.10" }
  workspace_path = "/nix/var/nix/gcroots/workspace-cli/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
  bootstrap      = <<-SH
    export PATH=${local.workspace_path}
    export CODER_AGENT_DEVCONTAINERS_DISCOVERY_AUTOSTART_ENABLE=false
    ${coder_agent.main.init_script}
  SH
  docker_mounts = {
    inner-config     = "/etc/coder-inner-docker"
    inner-docker     = "/var/lib/coder/docker"
    inner-containers = "/var/lib/coder/containers"
    outer-docker     = "/var/lib/docker"
    outer-containers = "/var/lib/containers"
    sysbox           = "/var/lib/sysbox"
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
  env = {
    NIX_CONFIG = "experimental-features = nix-command flakes\nmax-jobs = 1\ncores = ${data.coder_parameter.cpu.value}"
  }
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
  metadata {
    key          = "nix"
    display_name = "Nix"
    script       = "nix --version"
    interval     = 120
    timeout      = 5
  }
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
        security_context {
          fs_group               = local.seed_id
          fs_group_change_policy = "OnRootMismatch"
        }
        init_container {
          name    = "seed-nix"
          image   = "nixos/nix:2.36.1@sha256:c6d705b3a31501522d4492c4c136d785618a593ea0f30a6be1cbf3e5d8e0fc90"
          command = ["/bin/sh", "-ec", file("${path.module}/seed-nix.sh")]
          security_context {
            run_as_user     = local.seed_id
            run_as_group    = local.seed_id
            run_as_non_root = true
            seccomp_profile {
              type = "RuntimeDefault"
            }
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          volume_mount {
            name       = "nix"
            mount_path = "/seed"
          }
          dynamic "volume_mount" {
            for_each = local.docker ? [1] : []
            content {
              name       = "inner-config"
              mount_path = "/config"
            }
          }
        }
        container {
          name    = "dev"
          image   = local.docker ? local.envbox.image : local.base.image
          command = local.docker ? ["/envbox", "docker"] : ["sh", "-c", local.bootstrap]
          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.main.token
          }
          dynamic "env" {
            for_each = local.docker ? tomap({
              CODER_AGENT_URL        = data.coder_workspace.me.access_url
              CODER_INNER_IMAGE      = local.base.image
              CODER_INNER_USERNAME   = "coder"
              CODER_INNER_HOSTNAME   = data.coder_workspace.me.name
              CODER_BOOTSTRAP_SCRIPT = local.bootstrap
              # Envbox assigns the user only to mount sources directly under /home.
              CODER_MOUNTS   = "/home/coder:/home/coder,/home/nix:/nix,/etc/coder-inner-docker:/etc/docker:ro"
              CODER_ADD_FUSE = "false"
              CODER_ADD_TUN  = "false"
              CODER_CPUS     = data.coder_parameter.cpu.value
              CODER_MEMORY   = tostring(tonumber(data.coder_parameter.memory.value) * 1073741824)
            }) : tomap({})
            content {
              name  = env.key
              value = env.value
            }
          }
          security_context {
            privileged                 = local.docker
            allow_privilege_escalation = local.docker
            run_as_user                = local.docker ? 0 : 1000
            run_as_group               = local.docker ? 0 : 1000
            run_as_non_root            = !local.docker
            dynamic "seccomp_profile" {
              for_each = local.docker ? [] : [1]
              content {
                type = "RuntimeDefault"
              }
            }
            dynamic "capabilities" {
              for_each = local.docker ? [] : [1]
              content {
                drop = ["ALL"]
              }
            }
          }
          resources {
            requests = { cpu = "250m", memory = "512Mi" }
            limits   = { cpu = data.coder_parameter.cpu.value, memory = "${data.coder_parameter.memory.value}Gi" }
          }
          volume_mount {
            name       = "home"
            mount_path = "/home/coder"
          }
          volume_mount {
            name       = "nix"
            mount_path = local.docker ? "/home/nix" : "/nix"
            sub_path   = "nix"
          }
          dynamic "volume_mount" {
            for_each = local.docker ? local.docker_mounts : {}
            content {
              name       = volume_mount.key
              mount_path = volume_mount.value
            }
          }
        }
        dynamic "volume" {
          for_each = local.docker ? local.docker_mounts : {}
          content {
            name = volume.key
            empty_dir {}
          }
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
