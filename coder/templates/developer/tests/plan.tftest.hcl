mock_provider "coder" {}
mock_provider "kubernetes" {}
override_data {
  target = data.coder_workspace.me
  values = { id = "test", start_count = 1 }
}
override_data {
  target = data.coder_workspace_owner.me
  values = { id = "owner" }
}
override_data {
  target = data.coder_parameter.cpu
  values = { value = "2" }
}
override_data {
  target = data.coder_parameter.memory
  values = { value = "2" }
}
override_data {
  target = data.coder_parameter.disk
  values = { value = "10" }
}
run "start" {
  command = plan
  assert {
    condition = length(kubernetes_persistent_volume_claim_v1.disk) == 2 && length(module.devcontainers-cli) == 1 && alltrue([for pod in kubernetes_deployment_v1.developer[0].spec[0].template[0].spec :
      !pod.automount_service_account_token &&
      pod.container[0].security_context[0].privileged &&
      pod.container[0].command[0] == "/envbox" &&
      one([for e in pod.container[0].env : e.value if e.name == "CODER_INNER_ENVS"]) == "CODER_AGENT_SOCKET_PATH,CODER_AGENT_SCRIPT_DATA_DIR" &&
      one([for e in pod.container[0].env : e.value if e.name == "CODER_AGENT_SCRIPT_DATA_DIR"]) == "/var/tmp" &&
      one([for e in pod.container[0].env : e.value if e.name == "CODER_AGENT_SOCKET_PATH"]) == "/home/coder/.coder/agent.sock" &&
      strcontains(pod.init_container[0].command[2], "containerd-snapshotter\":false") &&
      length(distinct([for m in pod.container[0].volume_mount : m.sub_path if m.name == "docker"])) == 4 &&
      alltrue([for v in pod.volume : length(v.host_path) == 0])
    ])
    error_message = "Expected an isolated Envbox daemon pair, two disks and the CLI"
  }
}
run "stop" {
  command = plan
  override_data {
    target = data.coder_workspace.me
    values = { id = "test", start_count = 0 }
  }
  assert {
    condition     = length(kubernetes_deployment_v1.developer) == 0 && length(module.devcontainers-cli) == 0 && length(kubernetes_persistent_volume_claim_v1.disk) == 2
    error_message = "Expected only disks to persist"
  }
}
