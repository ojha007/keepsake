# Web API: API Gateway (HTTP API) -> api Lambda. CloudFront serves it under /api on the same domain as
# the web app, so sign-in can use a secure HttpOnly session cookie and the browser needs no CORS.
# Sign-in is WorkOS AuthKit (server-side code flow, see api/app/auth.py); the Lambda checks the session.

# ---------- Lambda roles ----------
data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

locals {
  common_lambda_statements = [
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "arn:aws:logs:${var.region}:${data.aws_caller_identity.me.account_id}:log-group:/aws/lambda/${var.project}-*:*" },
    { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query", "dynamodb:BatchGetItem", "dynamodb:BatchWriteItem"], Resource = [aws_dynamodb_table.photos.arn, "${aws_dynamodb_table.photos.arn}/index/*"] },
    { Effect = "Allow", Action = ["s3vectors:PutVectors", "s3vectors:GetVectors", "s3vectors:QueryVectors", "s3vectors:ListVectors"], Resource = [aws_s3vectors_index.photos.index_arn, aws_s3vectors_index.faces.index_arn] },
  ]
}

resource "aws_iam_role" "indexer" {
  name               = "${var.project}-indexer"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "indexer" {
  name = "indexer"
  role = aws_iam_role.indexer.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.common_lambda_statements, [
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${aws_s3_bucket.archive.arn}/*/items/*", "${aws_s3_bucket.archive.arn}/*/meta/*"] },
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"], Resource = aws_sqs_queue.index.arn },
    ])
  })
}

resource "aws_iam_role" "api" {
  name               = "${var.project}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "api" {
  name = "api"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.common_lambda_statements, [
      { Effect = "Allow", Action = ["s3:GetObject", "s3:RestoreObject"], Resource = "${aws_s3_bucket.archive.arn}/*" },
      { # Storage & savings: add up each account's archive
        Effect    = "Allow"
        Action    = ["s3:ListBucket"]
        Resource  = aws_s3_bucket.archive.arn
        Condition = { StringLike = { "s3:prefix" = ["households/*"] } }
      },
      # queue background jobs (and erasing, which the purge Lambda does), and run the tasks queue (worker Lambda)
      { Effect = "Allow", Action = ["sqs:SendMessage"], Resource = [aws_sqs_queue.tasks.arn, aws_sqs_queue.erase.arn] },
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"], Resource = aws_sqs_queue.tasks.arn },
      { # iCloud passwords (write/delete) and the WorkOS key (read)
        Effect = "Allow"
        Action = ["ssm:PutParameter", "ssm:DeleteParameter", "ssm:GetParameter"]
        Resource = ["arn:aws:ssm:${var.region}:${data.aws_caller_identity.me.account_id}:parameter/${var.project}/accounts/*",
          aws_ssm_parameter.workos_api_key.arn,
        "arn:aws:ssm:${var.region}:${data.aws_caller_identity.me.account_id}:parameter${local.media_key_param}"]
      },
      {
        Effect    = "Allow"
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${var.region}.amazonaws.com" } }
      },
      { # start archiver runs
        Effect    = "Allow"
        Action    = ["ecs:RunTask", "ecs:TagResource"]
        Resource  = ["${aws_ecs_task_definition.archiver.arn_without_revision}:*", "arn:aws:ecs:${var.region}:${data.aws_caller_identity.me.account_id}:task/${aws_ecs_cluster.this.name}/*"]
        Condition = { ArnLike = { "ecs:cluster" = aws_ecs_cluster.this.arn } }
      },
      { Effect = "Allow", Action = ["iam:PassRole"], Resource = [aws_iam_role.execution.arn, aws_iam_role.task.arn] },
      { # notice runs whose task has stopped without reporting back
        Effect   = "Allow"
        Action   = ["ecs:DescribeTasks"]
        Resource = "arn:aws:ecs:${var.region}:${data.aws_caller_identity.me.account_id}:task/${aws_ecs_cluster.this.name}/*"
      },
      # "reconnect soon" emails
      { Effect = "Allow", Action = ["sns:Publish"], Resource = aws_sns_topic.alerts.arn },
      { # the Activity panel: read an archiver run's log
        Effect   = "Allow"
        Action   = ["logs:GetLogEvents"]
        Resource = "${aws_cloudwatch_log_group.this.arn}:log-stream:run/archiver/*"
      },
      # last month's AWS bill for Storage & savings (once a month; each request costs US$0.01)
      { Effect = "Allow", Action = ["ce:GetCostAndUsage"], Resource = "*" },
      # turn search words into a vector (the search model's own Lambda)
      { Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = aws_lambda_function.search.arn },
    ])
  })
}

# The search model's Lambda can only write its own logs: it never touches photos, people or passwords.
resource "aws_iam_role" "search" {
  name               = "${var.project}-search"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "search" {
  name = "search"
  role = aws_iam_role.search.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.lambda["search"].arn}:*" },
    ]
  })
}

# ---------- Lambdas (container image built from api/; `./keepsake deploy` pushes it) ----------
locals {
  lambda_env = {
    TABLE          = aws_dynamodb_table.photos.name
    ARCHIVE_BUCKET = aws_s3_bucket.archive.bucket
    VECTOR_BUCKET  = aws_s3vectors_vector_bucket.photos.vector_bucket_name
    VECTOR_INDEX   = aws_s3vectors_index.photos.index_name
    FACES_INDEX    = aws_s3vectors_index.faces.index_name
    EMBED_MODEL    = local.embed_model
    PROJECT        = var.project
  }
  api_env = merge(local.lambda_env, {
    PUBLIC_URL           = "https://${aws_cloudfront_distribution.web.domain_name}"
    WORKOS_CLIENT_ID     = var.workos_client_id
    WORKOS_API_KEY_PARAM = aws_ssm_parameter.workos_api_key.name
    OWNER_EMAILS         = join(",", var.admin_users)
    OPEN_SIGNUP          = tostring(var.open_signup)
    DEFAULT_HOUSEHOLD    = "home"
    CLUSTER              = aws_ecs_cluster.this.name
    TASK_DEFINITION      = aws_ecs_task_definition.archiver.family
    SUBNETS              = join(",", data.aws_subnets.default.ids)
    SECURITY_GROUP       = aws_security_group.task.id
    DEFAULT_KEEP_DAYS    = tostring(var.keep_days)
    ALERTS_TOPIC         = aws_sns_topic.alerts.arn
    ARCHIVER_LOG_GROUP   = aws_cloudwatch_log_group.this.name
    ARCHIVER_SPOT        = tostring(var.archiver_spot)
    TASKS_QUEUE_URL      = aws_sqs_queue.tasks.url
    ERASE_QUEUE_URL      = aws_sqs_queue.erase.url
    TRASH_DAYS           = "30"
    MEDIA_KEY_ID         = aws_cloudfront_public_key.media.id
    MEDIA_KEY_PARAM      = local.media_key_param
  })
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = toset(["indexer", "api", "purge", "worker", "search"])
  name              = "/aws/lambda/${var.project}-${each.key}"
  retention_in_days = 30
}

resource "aws_lambda_function" "indexer" {
  function_name = "${var.project}-indexer"
  role          = aws_iam_role.indexer.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  timeout       = 120
  memory_size   = 512
  image_config {
    command = ["indexer.handler"]
  }
  environment {
    variables = local.lambda_env
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_event_source_mapping" "indexer" {
  event_source_arn        = aws_sqs_queue.index.arn
  function_name           = aws_lambda_function.indexer.arn
  batch_size              = 5
  function_response_types = ["ReportBatchItemFailures"]
  scaling_config {
    maximum_concurrency = 2 # low on purpose: face grouping works best one item at a time
  }
}

resource "aws_lambda_function" "api" {
  function_name = "${var.project}-api"
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  timeout       = 300  # web requests are still cut off at 30 s by API Gateway; background jobs get longer
  memory_size   = 1024 # the search model lives in its own Lambda now (it peaked at ~400 MB without it)
  image_config {
    command = ["api.handler"]
  }
  environment {
    variables = merge(local.api_env, { EMBED_FUNCTION = aws_lambda_function.search.function_name })
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
}

# ---------- Search model: words -> vector (api/app/embedder.py) ----------
# Its own Lambda so the web API stays small, kept warm by a schedule so the first search after a quiet spell
# answers in about a second instead of timing out while the model loads. Pings cost well under US$0.01 a month.
resource "aws_lambda_function" "search" {
  function_name = "${var.project}-search"
  role          = aws_iam_role.search.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  timeout       = 60
  memory_size   = 2048 # more memory is more CPU: loads and runs the model faster
  image_config {
    command = ["embedder.handler"]
  }
  environment {
    variables = { EMBED_MODEL = local.embed_model }
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_cloudwatch_event_rule" "search_warm" {
  name                = "${var.project}-search-warm"
  description         = "Keep the search model loaded"
  schedule_expression = "rate(5 minutes)"
}

resource "aws_cloudwatch_event_target" "search_warm" {
  rule  = aws_cloudwatch_event_rule.search_warm.name
  arn   = aws_lambda_function.search.arn
  input = jsonencode({ warm = true })
}

resource "aws_lambda_permission" "search_warm" {
  statement_id  = "warm"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.search.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.search_warm.arn
}

# ---------- Erasing Recently Deleted for good ----------
# Its own Lambda and role: the only part of Keepsake allowed to delete from the archive (every version, since
# the bucket is versioned). It only erases photos that are in Recently Deleted (see api/app/purge.py).
resource "aws_iam_role" "purge" {
  name               = "${var.project}-purge"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "purge" {
  name = "purge"
  role = aws_iam_role.purge.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.common_lambda_statements, [
      {
        Effect    = "Allow"
        Action    = ["s3:ListBucketVersions"]
        Resource  = aws_s3_bucket.archive.arn
        Condition = { StringLike = { "s3:prefix" = ["households/*"] } }
      },
      { Effect = "Allow", Action = ["s3:DeleteObject", "s3:DeleteObjectVersion"], Resource = "${aws_s3_bucket.archive.arn}/households/*" },
      { Effect = "Allow", Action = ["s3vectors:DeleteVectors"], Resource = [aws_s3vectors_index.photos.index_arn, aws_s3vectors_index.faces.index_arn] },
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"], Resource = aws_sqs_queue.erase.arn },
    ])
  })
}

resource "aws_lambda_function" "purge" {
  function_name = "${var.project}-purge"
  role          = aws_iam_role.purge.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  timeout       = 900
  memory_size   = 512
  image_config {
    command = ["purge.handler"]
  }
  environment {
    variables = merge(local.lambda_env, { TRASH_DAYS = "30" })
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
}

# ---------- API ----------
resource "aws_apigatewayv2_api" "web" {
  name          = "${var.project}-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.web.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

# Every /api route goes to the Lambda, which checks the session cookie itself (sign-in routes are public)
resource "aws_apigatewayv2_route" "api" {
  api_id    = aws_apigatewayv2_api.web.id
  route_key = "ANY /api/{proxy+}"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.web.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit = 50
    throttling_rate_limit  = 20
  }
}

resource "aws_lambda_permission" "api" {
  statement_id  = "apigw"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.web.execution_arn}/*/*"
}


# ---------- WorkOS secret key ----------
# Terraform creates a placeholder so permissions can point at it; `./keepsake deploy` stores the real key
# from KEEPSAKE_WORKOS_API_KEY (your .env) directly in SSM, so it never ends up in Terraform state.
resource "aws_ssm_parameter" "workos_api_key" {
  name        = "/${var.project}/workos-api-key"
  description = "WorkOS secret API key (set by ./keepsake deploy)"
  type        = "SecureString"
  value       = "SET_BY_KEEPSAKE_DEPLOY"
  lifecycle {
    ignore_changes = [value]
  }
}
