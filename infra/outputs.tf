output "web_url" {
  description = "Open this on your phone or computer"
  value       = local.web_url
}

output "workos_redirect_uri" {
  description = "Add this in the WorkOS dashboard: Redirects > Redirect URIs"
  value       = "${local.web_url}api/auth/callback"
}

output "workos_sign_out_redirect" {
  description = "Add this in the WorkOS dashboard: Redirects > Sign-out redirect"
  value       = "${local.web_url}signin"
}

output "workos_api_key_parameter" {
  value = aws_ssm_parameter.workos_api_key.name
}

output "region" {
  value = var.region
}

output "project" {
  value = var.project
}

output "archive_bucket" {
  value = aws_s3_bucket.archive.bucket
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}

output "archiver_repository_url" {
  value = aws_ecr_repository.archiver.repository_url
}

output "api_repository_url" {
  value = aws_ecr_repository.api.repository_url
}

output "cluster" {
  value = aws_ecs_cluster.this.name
}

output "subnets" {
  value = join(",", data.aws_subnets.default.ids)
}

output "security_group" {
  value = aws_security_group.task.id
}

output "log_group" {
  value = aws_cloudwatch_log_group.this.name
}

output "index_dlq_url" {
  value = aws_sqs_queue.index_dlq.url
}

output "index_queue_url" {
  value = aws_sqs_queue.index.url
}
