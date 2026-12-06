# Uploads bucket (only with upload_storage = "s3", ADR 0009) and a small deploy bucket holding
# the files the instance runs (compose file, deploy script). Both private, encrypted, TLS only.

resource "random_id" "bucket_suffix" {
  byte_length = 4
}

# ---------------------------------------------------------------- uploads
resource "aws_s3_bucket" "uploads" {
  count  = local.use_s3_uploads ? 1 : 0
  bucket = "${local.name}-uploads-${random_id.bucket_suffix.hex}"
}

resource "aws_s3_bucket_public_access_block" "uploads" {
  count                   = local.use_s3_uploads ? 1 : 0
  bucket                  = aws_s3_bucket.uploads[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "uploads" {
  count  = local.use_s3_uploads ? 1 : 0
  bucket = aws_s3_bucket.uploads[0].id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uploads" {
  count  = local.use_s3_uploads ? 1 : 0
  bucket = aws_s3_bucket.uploads[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "uploads" {
  count  = local.use_s3_uploads ? 1 : 0
  bucket = aws_s3_bucket.uploads[0].id
  versioning_configuration {
    status = var.s3_uploads_versioning ? "Enabled" : "Suspended"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "uploads" {
  count  = local.use_s3_uploads ? 1 : 0
  bucket = aws_s3_bucket.uploads[0].id

  rule {
    id     = "abort-incomplete-multipart"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  rule {
    id     = "expire-noncurrent-versions"
    status = var.s3_uploads_versioning ? "Enabled" : "Disabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = var.s3_noncurrent_version_days
    }
  }

  depends_on = [aws_s3_bucket_versioning.uploads]
}

resource "aws_s3_bucket_policy" "uploads" {
  count  = local.use_s3_uploads ? 1 : 0
  bucket = aws_s3_bucket.uploads[0].id
  policy = data.aws_iam_policy_document.tls_only["uploads"].json

  depends_on = [aws_s3_bucket_public_access_block.uploads]
}

# ---------------------------------------------------------------- deploy files
resource "aws_s3_bucket" "deploy" {
  bucket        = "${local.name}-deploy-${random_id.bucket_suffix.hex}"
  force_destroy = true # holds only files Terraform uploads
}

resource "aws_s3_bucket_public_access_block" "deploy" {
  bucket                  = aws_s3_bucket.deploy.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "deploy" {
  bucket = aws_s3_bucket.deploy.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "deploy" {
  bucket = aws_s3_bucket.deploy.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "deploy" {
  bucket = aws_s3_bucket.deploy.id
  policy = data.aws_iam_policy_document.tls_only["deploy"].json

  depends_on = [aws_s3_bucket_public_access_block.deploy]
}

resource "aws_s3_object" "compose" {
  bucket = aws_s3_bucket.deploy.id
  key    = "docker-compose.prod.yml"
  source = "${path.module}/../../deploy/docker-compose.prod.yml"
  etag   = filemd5("${path.module}/../../deploy/docker-compose.prod.yml")
}

resource "aws_s3_object" "deploy_script" {
  bucket = aws_s3_bucket.deploy.id
  key    = "deploy.sh"
  source = "${path.module}/files/deploy.sh"
  etag   = filemd5("${path.module}/files/deploy.sh")
}

# ---------------------------------------------------------------- shared
locals {
  tls_only_buckets = merge(
    { deploy = aws_s3_bucket.deploy.arn },
    local.use_s3_uploads ? { uploads = aws_s3_bucket.uploads[0].arn } : {},
  )
}

data "aws_iam_policy_document" "tls_only" {
  for_each = local.tls_only_buckets

  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value, "${each.value}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}
