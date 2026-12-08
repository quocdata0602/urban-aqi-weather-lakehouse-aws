resource "aws_lambda_event_source_mapping" "worker_sqs" {
  event_source_arn = data.aws_sqs_queue.ingestion.arn
  function_name    = aws_lambda_function.worker.arn

  enabled                            = true
  batch_size                         = 1
  maximum_batching_window_in_seconds = 0

  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2
  }

  depends_on = [
    aws_iam_role_policy.worker_data
  ]
}

output "worker_sqs_mapping_uuid" {
  value = aws_lambda_event_source_mapping.worker_sqs.uuid
}