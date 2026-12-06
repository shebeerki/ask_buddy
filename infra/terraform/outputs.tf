output "url" {
  description = "The app's address."
  value       = local.url
}

output "instance_id" {
  value = aws_instance.app.id
}

output "public_ip" {
  value = aws_eip.app.public_ip
}

output "ecr_repositories" {
  value = { for k, repo in aws_ecr_repository.app : k => repo.repository_url }
}

output "uploads_bucket" {
  value = local.use_s3_uploads ? aws_s3_bucket.uploads[0].bucket : null
}

output "deploy_bucket" {
  value = aws_s3_bucket.deploy.bucket
}

output "ssm_prefix" {
  description = "Where the instance's settings and secrets live."
  value       = local.ssm_prefix
}

output "operator_secrets" {
  description = "Parameters to set by hand after the first apply."
  value       = [for name in local.operator_secrets : "${local.ssm_prefix}/env/${name}"]
}

output "shell" {
  description = "Open a shell on the instance (needs the Session Manager plugin)."
  value       = "aws ssm start-session --region ${var.aws_region} --target ${aws_instance.app.id}"
}
