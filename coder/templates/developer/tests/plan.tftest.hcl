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
override_data {
  target = data.coder_parameter.docker
  values = { value = "false" }
}
run "start" {
  command = plan
  assert {
    condition = (
      length(kubernetes_deployment_v1.developer) == 1 &&
      !kubernetes_deployment_v1.developer[0].spec[0].template[0].spec[0].container[0].security_context[0].privileged &&
      length(kubernetes_deployment_v1.developer[0].spec[0].template[0].spec[0].volume) == 2 &&
      length(kubernetes_persistent_volume_claim_v1.disk) == 2 &&
      !kubernetes_deployment_v1.developer[0].spec[0].template[0].spec[0].automount_service_account_token &&
      alltrue([for volume in kubernetes_deployment_v1.developer[0].spec[0].template[0].spec[0].volume :
        length(volume.host_path) == 0
      ])
    )
    error_message = "Expected an isolated deployment and two disks"
  }
}
run "stop" {
  command = plan
  override_data {
    target = data.coder_workspace.me
    values = { id = "test", start_count = 0 }
  }
  assert {
    condition     = length(kubernetes_deployment_v1.developer) == 0 && length(kubernetes_persistent_volume_claim_v1.disk) == 2
    error_message = "Expected only disks to persist"
  }
}

run "docker" {
  command = plan
  override_data {
    target = data.coder_parameter.docker
    values = { value = "true" }
  }
  assert {
    condition = alltrue([for pod in kubernetes_deployment_v1.developer[0].spec[0].template[0].spec :
      !pod.automount_service_account_token &&
      pod.container[0].security_context[0].privileged &&
      pod.container[0].command[0] == "/envbox" &&
      pod.init_container[0].security_context[0].run_as_user == "101000" &&
      pod.init_container[0].security_context[0].run_as_non_root &&
      contains([for m in pod.container[0].volume_mount : m.mount_path], "/home/nix") &&
      length([for v in pod.volume : v if length(v.empty_dir) > 0]) == 6 &&
      alltrue([for v in pod.volume : length(v.host_path) == 0])
    ])
    error_message = "Expected Envbox with shifted Nix ownership, temporary Docker data and no host mounts"
  }
}
