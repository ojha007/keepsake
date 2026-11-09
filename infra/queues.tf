# Background work goes through queues, never inside a web request (see api/app/services/tasks.py):
#   tasks  FIFO, in order per household -> worker Lambda (big hide/delete batches, album clean-up, merges, counts)
#   erase  -> the purge Lambda, the only part of Keepsake allowed to delete from the archive
# Each has a dead-letter queue; anything that lands there sends an alert email.

resource "aws_sqs_queue" "tasks_dlq" {
  name                      = "${var.project}-tasks-dlq.fifo"
  fifo_queue                = true
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "tasks" {
  name                       = "${var.project}-tasks.fifo"
  fifo_queue                 = true
  visibility_timeout_seconds = 960 # longer than the worker's 15 minutes
  message_retention_seconds  = 345600
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.tasks_dlq.arn, maxReceiveCount = 3 })
}

resource "aws_sqs_queue" "erase_dlq" {
  name                      = "${var.project}-erase-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "erase" {
  name                       = "${var.project}-erase"
  visibility_timeout_seconds = 960 # longer than the purge Lambda's 15 minutes
  message_retention_seconds  = 345600
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.erase_dlq.arn, maxReceiveCount = 3 })
}

# The worker runs with the API's role: it does what the API could do, just later.
resource "aws_lambda_function" "worker" {
  function_name = "${var.project}-worker"
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  timeout       = 900
  memory_size   = 1024
  image_config {
    command = ["worker.handler"]
  }
  environment {
    variables = local.api_env
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_event_source_mapping" "worker" {
  event_source_arn        = aws_sqs_queue.tasks.arn
  function_name           = aws_lambda_function.worker.arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]
}

resource "aws_lambda_event_source_mapping" "purge" {
  event_source_arn        = aws_sqs_queue.erase.arn
  function_name           = aws_lambda_function.purge.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
}

resource "aws_cloudwatch_metric_alarm" "job_dlq" {
  for_each            = { tasks = aws_sqs_queue.tasks_dlq.name, erase = aws_sqs_queue.erase_dlq.name }
  alarm_name          = "${local.name}-${each.key}-dlq"
  alarm_description   = "A background job (${each.key}) failed 3 times and was set aside. Check: ./keepsake logs ${each.key == "tasks" ? "worker" : "purge"}"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = each.value }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
