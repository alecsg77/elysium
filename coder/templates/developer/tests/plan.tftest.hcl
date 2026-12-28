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
    condition = (
      length(kubernetes_deployment_v1.developer) == 1 &&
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
