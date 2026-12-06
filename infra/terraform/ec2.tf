# The instance, its EBS volumes and its public address (ADR 0008, ADR 0010).

data "aws_ssm_parameter" "al2023_ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-${var.architecture}"
}

resource "aws_instance" "app" {
  ami                    = data.aws_ssm_parameter.al2023_ami.value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.instance.name

  metadata_options {
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 2          # containers (boto3 in the backend) reach the role
  }

  root_block_device {
    volume_type           = var.ebs_volume_type
    volume_size           = var.root_volume_size_gb
    encrypted             = true
    delete_on_termination = true
  }

  user_data = templatefile("${path.module}/templates/user_data.sh.tftpl", {
    project_name           = var.project_name
    aws_region             = var.aws_region
    ssm_prefix             = local.ssm_prefix
    app_dir                = local.app_dir
    deploy_bucket          = aws_s3_bucket.deploy.bucket
    docker_compose_version = var.docker_compose_version
    swap_size_gb           = var.swap_size_gb
    data_volume_id         = aws_ebs_volume.data.id
    data_device            = local.data_device
    data_mount_path        = var.data_mount_path
    log_volume_id          = local.use_log_volume ? aws_ebs_volume.logs[0].id : ""
    log_device             = local.log_device
    log_dir                = local.log_dir
  })
  # cloud-init runs user data once, so a change to it needs a new instance. Data lives on the
  # separate volumes below and in S3, which survive the replacement.
  user_data_replace_on_change = true

  lifecycle {
    ignore_changes = [ami] # a newer AMI is picked up on the next replacement, not by itself
  }

  tags = { Name = local.name }

  depends_on = [
    aws_ssm_parameter.setting,
    aws_ssm_parameter.generated_secret,
    aws_s3_object.compose,
    aws_s3_object.deploy_script,
  ]
}

resource "aws_ebs_volume" "data" {
  availability_zone = var.availability_zone
  type              = var.ebs_volume_type
  size              = var.data_volume_size_gb
  encrypted         = true
  final_snapshot    = var.final_snapshot_on_destroy
  tags = {
    Name     = "${local.name}-data"
    Snapshot = "${local.name}-data" # selects it for backup.tf
  }
}

resource "aws_volume_attachment" "data" {
  device_name                    = local.data_device
  volume_id                      = aws_ebs_volume.data.id
  instance_id                    = aws_instance.app.id
  stop_instance_before_detaching = true # clean unmount when the instance is replaced
}

resource "aws_ebs_volume" "logs" {
  count             = local.use_log_volume ? 1 : 0
  availability_zone = var.availability_zone
  type              = var.ebs_volume_type
  size              = var.log_volume_size_gb
  encrypted         = true
  tags              = { Name = "${local.name}-logs" }
}

resource "aws_volume_attachment" "logs" {
  count                          = local.use_log_volume ? 1 : 0
  device_name                    = local.log_device
  volume_id                      = aws_ebs_volume.logs[0].id
  instance_id                    = aws_instance.app.id
  stop_instance_before_detaching = true
}

resource "aws_eip" "app" {
  domain     = "vpc"
  instance   = aws_instance.app.id
  tags       = { Name = local.name }
  depends_on = [aws_internet_gateway.main]
}
