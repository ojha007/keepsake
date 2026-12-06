# Email alerts (SNS): failed archive runs, stuck indexing, failing Lambdas

# ---------------------------------------------------------------------------
# Failure alerts by email (SNS). You must click the confirmation link AWS emails you.
# ---------------------------------------------------------------------------
resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "FailedRunEvents"
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.task_failed.arn } }
      },
      {
        Sid       = "CloudWatchAlarms"
        Effect    = "Allow"
        Principal = { Service = "cloudwatch.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.me.account_id } }
      }
    ]
  })
}

resource "aws_cloudwatch_event_rule" "task_failed" {
  name        = "${local.name}-task-failed"
  description = "Archiver task stopped with an error"
  event_pattern = jsonencode({
    source        = ["aws.ecs"]
    "detail-type" = ["ECS Task State Change"]
    detail = {
      clusterArn = [aws_ecs_cluster.this.arn]
      lastStatus = ["STOPPED"]
      # not failures, so no email: a run you stopped yourself (./keepsake stop), or Spot capacity AWS took back
      # (that run starts again by itself)
      stoppedReason = [{ "anything-but" = { prefix = ["Stopped with ./keepsake stop", "Your Spot Task was interrupted"] } }]
      "$or" = [
        { containers = { exitCode = [{ "anything-but" = 0 }] } },
        { stopCode = ["TaskFailedToStart"] }
      ]
    }
  })
}

resource "aws_cloudwatch_event_target" "task_failed" {
  rule = aws_cloudwatch_event_rule.task_failed.name
  arn  = aws_sns_topic.alerts.arn
  input_transformer {
    input_paths = {
      group  = "$.detail.group"
      code   = "$.detail.containers[0].exitCode"
      reason = "$.detail.stoppedReason"
    }
    input_template = "\"Keepsake archive run failed. Task: <group>. Exit code: <code>. Reason: <reason>. What the exit code means: 2 = Apple wants that iCloud account to sign in again (Keepsake > Settings > iCloud accounts > Reconnect). 3 = iCloud couldn't be listed or downloaded from (often temporary). 4 = an upload to the archive didn't verify. 5 = a few photos couldn't be downloaded; everything else was archived and they're retried next run. 6 = removing photos from iCloud kept failing. 7 = previews couldn't be made. 137 or 143 = the run was stopped (out of memory, or stopped by hand); everything finished is kept. Nothing is ever removed from iCloud unless it's verified in the archive. See Settings > iCloud accounts > Activity, or the CloudWatch log group ${local.log_group} in ${var.region}.\""
  }
}

# ---------------------------------------------------------------------------
# Search health: items stuck in the dead-letter queue, or Lambda errors
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_metric_alarm" "index_dlq" {
  alarm_name          = "${local.name}-index-stuck"
  alarm_description   = "Photos failed to index 5 times and are parked in the dead-letter queue. See docs/operations.md."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.index_dlq.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  for_each            = { indexer = aws_lambda_function.indexer.function_name, api = aws_lambda_function.api.function_name, purge = aws_lambda_function.purge.function_name, worker = aws_lambda_function.worker.function_name, search = aws_lambda_function.search.function_name }
  alarm_name          = "${local.name}-${each.key}-errors"
  alarm_description   = "The ${each.key} Lambda is failing repeatedly. Check its logs: ./keepsake logs ${each.key}"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = each.value }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 10
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
