locals {
  name       = "${var.project_name}-${var.environment}"
  host       = var.app_subdomain == "" ? var.domain_name : "${var.app_subdomain}.${var.domain_name}"
  url        = "https://${local.host}"
  ssm_prefix = "/${var.project_name}/${var.environment}"
  app_dir    = "/opt/${var.project_name}"

  use_s3_uploads = var.upload_storage == "s3"
  use_log_volume = var.log_storage == "ebs"

  # Placeholder for secrets the operator sets with `aws ssm put-parameter`; deploy.sh skips it.
  unset = "__UNSET__"

  # EBS device names as requested at attach time; Nitro instances expose them as NVMe devices,
  # found by volume id in user data.
  data_device = "/dev/sdf"
  log_device  = "/dev/sdg"
}
