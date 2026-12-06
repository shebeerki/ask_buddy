# Inputs for one environment. Values live in envs/<env>.tfvars; anything that sizes, names or
# places a resource has no default, so each environment states it (spec 006 AC-2).

# ---------------------------------------------------------------- identity and placement
variable "project_name" {
  description = "Short name used in resource names, tags and SSM paths."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project_name))
    error_message = "Lower-case letters, digits and dashes, 2-21 characters, starting with a letter."
  }
}

variable "environment" {
  description = "Environment name, e.g. dev or prod."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,9}$", var.environment))
    error_message = "Lower-case letters and digits, 2-10 characters."
  }
}

variable "aws_region" {
  description = "AWS region for every resource."
  type        = string
}

variable "availability_zone" {
  description = "AZ for the subnet, instance and EBS volumes (volumes can't move AZ)."
  type        = string
}

variable "app_env" {
  description = "The backend's APP_ENV: development or production."
  type        = string
  validation {
    condition     = contains(["development", "production"], var.app_env)
    error_message = "development or production."
  }
}

variable "extra_tags" {
  description = "Tags added to every resource."
  type        = map(string)
  default     = {}
}

# ---------------------------------------------------------------- network
variable "vpc_cidr" {
  description = "CIDR block of the environment's VPC."
  type        = string
}

variable "public_subnet_cidr" {
  description = "CIDR block of the public subnet (inside vpc_cidr)."
  type        = string
}

variable "ingress_cidrs" {
  description = "IPv4 ranges allowed to reach ports 80 and 443. [\"0.0.0.0/0\"] for a public app."
  type        = list(string)
}

# ---------------------------------------------------------------- instance
variable "instance_type" {
  description = "EC2 instance type. The local embedding model needs ~2 GB on top of Postgres."
  type        = string
}

variable "architecture" {
  description = "CPU architecture of instance_type and the images: x86_64 or arm64."
  type        = string
  validation {
    condition     = contains(["x86_64", "arm64"], var.architecture)
    error_message = "x86_64 or arm64."
  }
}

variable "root_volume_size_gb" {
  description = "Root disk size (OS, Docker images, local logs when log_storage = local)."
  type        = number
}

variable "swap_size_gb" {
  description = "Swap file on the root disk; 0 for none."
  type        = number
}

variable "docker_compose_version" {
  description = "Docker Compose plugin release installed on the instance, e.g. v2.40.3."
  type        = string
}

# ---------------------------------------------------------------- storage (ADR 0009, ADR 0010)
variable "ebs_volume_type" {
  description = "EBS type for the data and log volumes, e.g. gp3."
  type        = string
}

variable "data_volume_size_gb" {
  description = "Data volume: Postgres, Redis, model cache, and uploads when upload_storage = local."
  type        = number
}

variable "data_mount_path" {
  description = "Where the data volume is mounted on the instance."
  type        = string
}

variable "upload_storage" {
  description = "Where uploaded files go: s3 (bucket) or local (data volume)."
  type        = string
  validation {
    condition     = contains(["s3", "local"], var.upload_storage)
    error_message = "s3 or local."
  }
}

variable "s3_uploads_prefix" {
  description = "Key prefix for uploads in the bucket."
  type        = string
  default     = "uploads/"
}

variable "s3_uploads_versioning" {
  description = "Keep earlier versions of overwritten or deleted uploads."
  type        = bool
}

variable "s3_noncurrent_version_days" {
  description = "Days to keep non-current upload versions when versioning is on."
  type        = number
}

variable "log_storage" {
  description = "Where log files go: ebs (dedicated volume) or local (root disk)."
  type        = string
  validation {
    condition     = contains(["ebs", "local"], var.log_storage)
    error_message = "ebs or local."
  }
}

variable "log_volume_size_gb" {
  description = "Size of the log volume when log_storage = ebs."
  type        = number
}

variable "log_dir_path" {
  description = "Log directory on the instance (the log volume's mount point when log_storage = ebs)."
  type        = string
}

variable "log_file_max_mb" {
  description = "Backend log file size before rotation."
  type        = number
}

variable "log_file_backups" {
  description = "Rotated backend log files kept."
  type        = number
}

variable "final_snapshot_on_destroy" {
  description = "Snapshot the data volume when Terraform destroys it."
  type        = bool
}

variable "snapshot_retention_days" {
  description = "Daily data-volume snapshots kept by Data Lifecycle Manager."
  type        = number
}

variable "snapshot_time_utc" {
  description = "Time of the daily snapshot, HH:MM in UTC."
  type        = string
}

# ---------------------------------------------------------------- DNS and TLS (ADR 0008)
variable "domain_name" {
  description = "Name of the existing public Route53 hosted zone, e.g. example.com."
  type        = string
}

variable "app_subdomain" {
  description = "Host name label for the app (e.g. app, dev); empty for the bare domain."
  type        = string
}

variable "dns_ttl" {
  description = "TTL of the app's A record, in seconds."
  type        = number
}

variable "acme_email" {
  description = "Email Let's Encrypt uses for certificate notices."
  type        = string
}

# ---------------------------------------------------------------- images and app settings
variable "ecr_keep_images" {
  description = "Images kept per ECR repository."
  type        = number
}

variable "ecr_force_delete" {
  description = "Allow destroying ECR repositories that still hold images."
  type        = bool
}

variable "postgres_user" {
  description = "Database user created by the Postgres container."
  type        = string
}

variable "postgres_db" {
  description = "Database name."
  type        = string
}

variable "redis_maxmemory" {
  description = "Redis memory cap, e.g. 256mb."
  type        = string
}

variable "google_client_id" {
  description = "Google OAuth client id; empty to hide Google sign-in. Its secret is set in SSM."
  type        = string
  default     = ""
}

variable "app_settings" {
  description = "Other non-secret backend settings (see backend/app/config.py), e.g. EMBEDDING_PROVIDER."
  type        = map(string)
  default     = {}
}
