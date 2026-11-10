# Archiver: one Fargate task definition for every iCloud account. The web app starts it to connect an
# account or "archive now"; once a month EventBridge Scheduler invokes the API Lambda's dispatch job,
# which starts a run for every linked account.

# ---------------------------------------------------------------------------
# Container registry
# ---------------------------------------------------------------------------
resource "aws_ecr_repository" "archiver" {
  name                 = "${local.name}-archiver"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "archiver" {
  repository = aws_ecr_repository.archiver.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 2 images (the current one, and one to roll back to)"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 2 }
      action       = { type = "expire" }
    }]
  })
}

# ---------------------------------------------------------------------------
# IAM
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.me.account_id]
    }
  }
}

# Execution role: pull the image and write logs. (iCloud passwords are read by the task itself, per account.)
resource "aws_iam_role" "execution" {
  name               = "${local.name}-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Task role: what the archiver itself may do. It can add to the archive but never delete from it.
resource "aws_iam_role" "task" {
  name               = "${local.name}-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy" "task" {
  name = "archive-access"
  role = aws_iam_role.task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListBuckets"
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:ListBucketMultipartUploads"]
        Resource = [aws_s3_bucket.archive.arn, aws_s3_bucket.state.arn]
      },
      {
        Sid      = "AddToArchive"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
        Resource = ["${aws_s3_bucket.archive.arn}/*"]
      },
      {
        Sid      = "NeverDeleteFromArchive"
        Effect   = "Deny"
        Action   = ["s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutLifecycleConfiguration", "s3:PutBucketVersioning", "s3:DeleteBucket"]
        Resource = [aws_s3_bucket.archive.arn, "${aws_s3_bucket.archive.arn}/*"]
      },
      {
        Sid      = "SessionAndManifests"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
        Resource = ["${aws_s3_bucket.state.arn}/cookies/*", "${aws_s3_bucket.state.arn}/manifests/*"]
      },
      {
        Sid      = "ReadICloudPasswords"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.me.account_id}:parameter/${var.project}/accounts/*"
      },
      {
        Sid       = "DecryptViaSsm"
        Effect    = "Allow"
        Action    = ["kms:Decrypt"]
        Resource  = "*"
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${var.region}.amazonaws.com" } }
      },
      {
        Sid       = "ArchiveLedger" # one row per iCloud asset: what's archived where, what's been removed from iCloud
        Effect    = "Allow"
        Action    = ["dynamodb:Query", "dynamodb:BatchWriteItem", "dynamodb:PutItem", "dynamodb:GetItem"]
        Resource  = aws_dynamodb_table.photos.arn
        Condition = { "ForAllValues:StringLike" = { "dynamodb:LeadingKeys" = ["ASSET#*"] } }
      },
      {
        Sid       = "ReportStatus" # progress, 2FA code hand-off; only account records
        Effect    = "Allow"
        Action    = ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:PutItem"] # PutItem: run history
        Resource  = aws_dynamodb_table.photos.arn
        Condition = { "ForAllValues:StringLike" = { "dynamodb:LeadingKeys" = ["HH#*"] } }
      }
    ]
  })
}

# ---------------------------------------------------------------------------
# Networking: default VPC, public IP, no inbound access (avoids a NAT gateway)
# ---------------------------------------------------------------------------
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

resource "aws_security_group" "task" {
  name        = "${local.name}-task"
  description = "Outbound only for the Keepsake archiver"
  vpc_id      = data.aws_vpc.default.id
  egress {
    from_port        = 0
    to_port          = 0
    protocol         = "-1"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }
}

# ---------------------------------------------------------------------------
# ECS Fargate: one task definition; the account to work on is passed per run
# ---------------------------------------------------------------------------
resource "aws_ecs_cluster" "this" {
  name = local.name

  lifecycle {
    precondition {
      condition     = length(data.aws_subnets.default.ids) > 0
      error_message = "Your default VPC has no subnets, so Fargate has nowhere to run. Recreate them with:  for az in a b c; do ./keepsake aws ec2 create-default-subnet --availability-zone ${var.region}$az; done  then run ./keepsake deploy again."
    }
  }
}

resource "aws_cloudwatch_log_group" "this" {
  name              = local.log_group
  retention_in_days = 30
}

# Regular and Spot capacity for archiver runs (Spot is used when var.archiver_spot)
resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}

# When AWS takes Spot capacity back, start the run again (it saved its progress)
resource "aws_cloudwatch_event_rule" "spot_interrupted" {
  name        = "${local.name}-spot-interrupted"
  description = "An archive run on Fargate Spot was interrupted"
  event_pattern = jsonencode({
    source        = ["aws.ecs"]
    "detail-type" = ["ECS Task State Change"]
    detail = {
      clusterArn    = [aws_ecs_cluster.this.arn]
      lastStatus    = ["STOPPED"]
      stoppedReason = [{ prefix = "Your Spot Task was interrupted" }]
    }
  })
}

resource "aws_cloudwatch_event_target" "spot_interrupted" {
  rule = aws_cloudwatch_event_rule.spot_interrupted.name
  arn  = aws_lambda_function.api.arn
  input_transformer {
    input_paths    = { task = "$.detail.taskArn" }
    input_template = "{\"job\": \"resume_interrupted\", \"task\": \"<task>\"}"
  }
}

resource "aws_lambda_permission" "spot_interrupted" {
  statement_id  = "spot-interrupted"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.spot_interrupted.arn
}

resource "aws_ecs_task_definition" "archiver" {
  family                   = "${local.name}-archiver"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.archiver_vcpus * 1024            # one preview + analysis worker per CPU
  memory                   = max(8192, var.archiver_vcpus * 2048) # each worker holds the scene + face models (~1.5 GB)
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }

  ephemeral_storage {
    size_in_gib = var.ephemeral_storage_gib
  }

  container_definitions = jsonencode([{
    name      = "archiver"
    image     = "${aws_ecr_repository.archiver.repository_url}:${var.image_tag}"
    essential = true
    # time to save progress when stopped (SIGTERM) before ECS force-stops it
    stopTimeout = 120
    # Per run (set by the API when it starts a task): MODE, HOUSEHOLD_ID, ACCOUNT_ID, ICLOUD_USERNAME,
    # KEEP_DAYS, DELETE_FROM_ICLOUD
    environment = [
      { name = "PROJECT", value = var.project },
      { name = "TABLE", value = aws_dynamodb_table.photos.name },
      { name = "ARCHIVE_BUCKET", value = aws_s3_bucket.archive.bucket },
      { name = "STATE_BUCKET", value = aws_s3_bucket.state.bucket },
      { name = "AWS_REGION", value = var.region },
      { name = "STORAGE_CLASS", value = var.storage_class },
      { name = "FACES_ENABLED", value = tostring(var.faces_enabled) },
      { name = "ARCHIVER_ENGINE", value = var.archiver_engine },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "run"
      }
    }
  }])
}

# ---------------------------------------------------------------------------
# Monthly schedule: EventBridge Scheduler -> API Lambda {"job": "dispatch"} -> one run per linked account
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.me.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler" {
  name = "start-monthly-runs"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = aws_lambda_function.api.arn }]
  })
}

resource "aws_scheduler_schedule" "monthly" {
  name                         = "${local.name}-monthly"
  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = var.schedule_timezone

  flexible_time_window {
    mode                      = "FLEXIBLE"
    maximum_window_in_minutes = 60
  }

  target {
    arn      = aws_lambda_function.api.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ job = "dispatch" })
    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }
  }
}

# Daily: email a week before Apple's sign-in for an account runs out (about every 2 months), so archiving
# never stops unexpectedly, and update the Storage & savings numbers. Same Lambda and role as the monthly run.
resource "aws_scheduler_schedule" "session_check" {
  name                         = "${local.name}-session-check"
  schedule_expression          = "cron(17 9 * * ? *)"
  schedule_expression_timezone = var.schedule_timezone

  flexible_time_window {
    mode                      = "FLEXIBLE"
    maximum_window_in_minutes = 30
  }

  target {
    arn      = aws_lambda_function.api.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ job = "daily" })
    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }
  }
}
