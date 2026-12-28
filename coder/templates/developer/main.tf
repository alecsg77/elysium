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
          run_as_user            = 1000
          run_as_group           = 1000
          run_as_non_root        = true
          fs_group               = 1000
          fs_group_change_policy = "OnRootMismatch"
          seccomp_profile {
            type = "RuntimeDefault"
          }
        }
        init_container {
          name    = "seed-nix"
          image   = "nixos/nix:2.36.1@sha256:c6d705b3a31501522d4492c4c136d785618a593ea0f30a6be1cbf3e5d8e0fc90"
          command = ["/bin/sh", "-ec", file("${path.module}/seed-nix.sh")]
          security_context {
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          volume_mount {
            name       = "nix"
            mount_path = "/seed"
          }
        }
        container {
          name    = "dev"
          image   = "codercom/enterprise-base:ubuntu-20261228"
          command = ["sh", "-c", coder_agent.main.init_script]
          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.main.token
          }
          env {
            name  = "PATH"
            value = "/nix/var/nix/gcroots/workspace-cli/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
          }
          env {
            name  = "NIX_CONFIG"
            value = "experimental-features = nix-command flakes\nmax-jobs = 1\ncores = ${data.coder_parameter.cpu.value}"
          }
          security_context {
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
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
            mount_path = "/nix"
            sub_path   = "nix"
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
