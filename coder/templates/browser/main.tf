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

data "coder_parameter" "memory" {
  name         = "memory"
  display_name = "Browser memory (GiB)"
  type         = "number"
  default      = "3"
  mutable      = true
  validation {
    min = 2
    max = 8
  }
}

data "coder_parameter" "disk" {
  name         = "disk"
  display_name = "Browser profile (GiB)"
  type         = "number"
  default      = "5"
  mutable      = false
  validation {
    min = 2
    max = 20
  }
}

locals {
  # Chromium may create mode 0600 downloads. Direction is enforced by read-only mounts.
  exchange_uid = 911
  name         = "browser-${data.coder_workspace.me.id}"
  labels = {
    "app.kubernetes.io/name" = "coder-browser"
    "coder.workspace_id"     = data.coder_workspace.me.id
    "coder.owner"            = data.coder_workspace_owner.me.id
  }
}

resource "coder_agent" "main" {
  os   = "linux"
  arch = "amd64"
  dir  = "/tmp"
  display_apps {
    vscode                 = false
    vscode_insiders        = false
    ssh_helper             = false
    port_forwarding_helper = false
    web_terminal           = true
  }
  metadata {
    key          = "cdp"
    display_name = "Chromium CDP"
    script       = "wget -qO- http://127.0.0.1:9222/json/version | grep -q webSocketDebuggerUrl && echo ready || echo offline"
    interval     = 15
    timeout      = 4
  }
}

resource "coder_app" "browser" {
  count        = data.coder_workspace.me.start_count
  agent_id     = coder_agent.main.id
  slug         = "browser"
  display_name = "Chromium"
  url          = "http://127.0.0.1:3000/"
  share        = "owner"
  subdomain    = true
  open_in      = "tab"
  healthcheck {
    url       = "http://127.0.0.1:3000/"
    interval  = 10
    threshold = 3
  }
}

resource "kubernetes_persistent_volume_claim_v1" "profile" {
  wait_until_bound = false
  metadata {
    name      = local.name
    namespace = var.namespace
    labels    = local.labels
  }
  spec {
    access_modes = ["ReadWriteOnce"]
    resources {
      requests = { storage = "${data.coder_parameter.disk.value}Gi" }
    }
  }
  lifecycle {
    ignore_changes = all
  }
}

resource "kubernetes_deployment_v1" "browser" {
  count = data.coder_workspace.me.start_count
  # A cold pull of the desktop image can exceed the default ten minutes.
  timeouts {
    create = "30m"
    update = "30m"
  }
  metadata {
    name      = local.name
    namespace = var.namespace
    labels    = local.labels
  }
  spec {
    replicas                  = 1
    progress_deadline_seconds = 1500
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
        automount_service_account_token  = false
        enable_service_links             = false
        termination_grace_period_seconds = 45
        hostname                         = local.name
        # The upstream launcher only cleans its default profile. A replacement
        # pod has no live browser sharing this workspace's single-writer PVC.
        init_container {
          name  = "prepare-browser"
          image = "alpine:3.25"
          command = ["sh", "-ec", <<-EOT
            mkdir -p -m 700 /exchange/uploads /exchange/downloads
            test ! -L /config/browser-profile
            for name in SingletonLock SingletonCookie SingletonSocket; do
              file="/config/browser-profile/$name"
              if test -L "$file"; then unlink "$file"; fi
            done
          EOT
          ]
          security_context {
            run_as_user                = local.exchange_uid
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          volume_mount {
            name       = "profile"
            mount_path = "/config"
          }
          volume_mount {
            name       = "exchange"
            mount_path = "/exchange"
          }
        }
        container {
          name    = "agent"
          image   = "alpine:3.25"
          command = ["sh", "-c", coder_agent.main.init_script]
          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.main.token
          }
          env {
            name  = "HOME"
            value = "/tmp"
          }
          # Coder SSH needs a user and shell for the numeric UID absent from Alpine's passwd file.
          env {
            name  = "USER"
            value = "coder"
          }
          env {
            name  = "SHELL"
            value = "/bin/sh"
          }
          security_context {
            run_as_user                = local.exchange_uid
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          resources {
            requests = { cpu = "50m", memory = "64Mi" }
            # Memory-backed uploads count against the writing container.
            limits = { memory = "512Mi" }
          }
          volume_mount {
            name       = "exchange"
            sub_path   = "uploads"
            mount_path = "/exchange/uploads"
          }
          volume_mount {
            name       = "exchange"
            sub_path   = "downloads"
            mount_path = "/exchange/downloads"
            read_only  = true
          }
        }
        container {
          name = "chromium"
          # Keep the literal here for Renovate's Terraform manager. LinuxServer resets build numbers.
          image             = "lscr.io/linuxserver/chromium:latest@sha256:0f5eaa917f8fbe5cfbf828f7e3951668babf4d9995aa851020d9cbeda31e8bfb"
          image_pull_policy = "IfNotPresent"
          # Both desktop autostart and the menu use this wrapper. Patch only the
          # ephemeral container layer, before s6 starts any desktop processes.
          command = ["sh", "-ec", <<-EOT
            launcher=/usr/bin/wrapped-chromium
            test -x "$launcher"
            sed -i '/^[[:space:]]*--no-sandbox[[:space:]]*\\$/d' "$launcher"
            if grep -q -- '--no-sandbox' "$launcher"; then
              echo "Unsupported Chromium launcher: sandbox disabled" >&2
              exit 1
            fi
            policies=/etc/chromium/policies/managed
            mkdir -p "$policies"
            printf '%s\n' '{"PasswordManagerEnabled":false,"SyncDisabled":true}' > "$policies/workspace.json"
            chmod 0644 "$policies/workspace.json"
            exec /init
          EOT
          ]
          lifecycle {
            pre_stop {
              exec {
                command = ["/usr/bin/s6-setuidgid", "abc", "/bin/bash", "-c", file("${path.module}/close-browser.sh")]
              }
            }
          }
          env {
            name  = "PUID"
            value = tostring(local.exchange_uid)
          }
          env {
            name  = "HARDEN_DESKTOP"
            value = "true"
          }
          env {
            name  = "SELKIES_ADDR"
            value = "127.0.0.1"
          }
          env {
            name  = "CHROME_CLI"
            value = "--remote-debugging-port=9222 --user-data-dir=/config/browser-profile --no-first-run about:blank"
          }
          resources {
            requests = { cpu = "250m", memory = "512Mi" }
            limits   = { cpu = "2", memory = "${data.coder_parameter.memory.value}Gi" }
          }
          volume_mount {
            name       = "profile"
            mount_path = "/config"
          }
          volume_mount {
            name       = "exchange"
            sub_path   = "uploads"
            mount_path = "/exchange/uploads"
            read_only  = true
          }
          volume_mount {
            name       = "exchange"
            sub_path   = "downloads"
            mount_path = "/exchange/downloads"
          }
          volume_mount {
            name       = "shm"
            mount_path = "/dev/shm"
          }
        }
        volume {
          name = "profile"
          persistent_volume_claim {
            claim_name = kubernetes_persistent_volume_claim_v1.profile.metadata[0].name
          }
        }
        volume {
          name = "exchange"
          empty_dir {
            medium     = "Memory"
            size_limit = "256Mi"
          }
        }
        volume {
          name = "shm"
          empty_dir {
            medium     = "Memory"
            size_limit = "1Gi"
          }
        }
      }
    }
  }
}

resource "coder_metadata" "browser" {
  count       = data.coder_workspace.me.start_count
  resource_id = kubernetes_deployment_v1.browser[0].id
  item {
    key = "Image"
    value = one([
      for c in kubernetes_deployment_v1.browser[0].spec[0].template[0].spec[0].container : c.image if c.name == "chromium"
    ])
  }
  item {
    key   = "Profile"
    value = "${data.coder_parameter.disk.value} GiB"
  }
}
