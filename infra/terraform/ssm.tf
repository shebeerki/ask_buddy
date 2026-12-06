# Settings and secrets for the instance, under /<project>/<env>/ (spec 006 AC-5, ADR 0008).
#   env/<NAME>     written to the stack's .env by deploy.sh (backend settings and compose values)
#   deploy/IMAGE_TAG  the released version, set by infra/scripts/release.sh
#
# Generated secrets are created here (they are in state: keep the state bucket private).
# Secrets the operator supplies start as a placeholder and are set outside Terraform:
#   aws ssm put-parameter --overwrite --type SecureString --name /<project>/<env>/env/ANTHROPIC_API_KEY --value ...

resource "random_password" "jwt_secret" {
  length  = 64
  special = false
}

resource "random_password" "postgres" {
  length  = 32
  special = false
}

locals {
  ecr_registry = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.aws_region}.amazonaws.com"
  log_dir      = var.log_dir_path

  # Non-secret values. app_settings come first so the values Terraform derives win.
  env_settings = merge(var.app_settings, {
    APP_ENV             = var.app_env
    STORAGE_BACKEND     = var.upload_storage
    S3_PREFIX           = var.s3_uploads_prefix
    AWS_REGION          = var.aws_region
    LOG_FILE_MAX_MB     = tostring(var.log_file_max_mb)
    LOG_FILE_BACKUPS    = tostring(var.log_file_backups)
    CORS_ORIGINS        = local.url
    FRONTEND_URL        = local.url
    GOOGLE_REDIRECT_URI = "${local.url}/api/v1/auth/google/callback"
    POSTGRES_USER       = var.postgres_user
    POSTGRES_DB         = var.postgres_db
    # Used by deploy/docker-compose.prod.yml, ignored by the backend.
    PROJECT_NAME    = var.project_name
    ENVIRONMENT     = var.environment
    ECR_REGISTRY    = local.ecr_registry
    APP_DOMAIN      = local.host
    ACME_EMAIL      = var.acme_email
    DATA_DIR        = var.data_mount_path
    LOG_DIR         = local.log_dir
    REDIS_MAXMEMORY = var.redis_maxmemory
    },
    local.use_s3_uploads ? { S3_BUCKET = aws_s3_bucket.uploads[0].bucket } : {},
    var.google_client_id != "" ? { GOOGLE_CLIENT_ID = var.google_client_id } : {},
  )

  generated_secrets = {
    JWT_SECRET        = random_password.jwt_secret.result
    POSTGRES_PASSWORD = random_password.postgres.result
  }

  operator_secrets = toset(["ANTHROPIC_API_KEY", "GOOGLE_CLIENT_SECRET", "VOYAGE_API_KEY"])
}

resource "aws_ssm_parameter" "setting" {
  for_each = local.env_settings
  name     = "${local.ssm_prefix}/env/${each.key}"
  type     = "String"
  value    = each.value
}

resource "aws_ssm_parameter" "generated_secret" {
  for_each = nonsensitive(toset(keys(local.generated_secrets)))
  name     = "${local.ssm_prefix}/env/${each.key}"
  type     = "SecureString"
  value    = local.generated_secrets[each.key]
}

resource "aws_ssm_parameter" "operator_secret" {
  for_each = local.operator_secrets
  name     = "${local.ssm_prefix}/env/${each.key}"
  type     = "SecureString"
  value    = local.unset

  lifecycle {
    ignore_changes = [value] # set by the operator; never read back into state
  }
}

resource "aws_ssm_parameter" "image_tag" {
  name  = "${local.ssm_prefix}/deploy/IMAGE_TAG"
  type  = "String"
  value = local.unset

  lifecycle {
    ignore_changes = [value] # set by infra/scripts/release.sh
  }
}
