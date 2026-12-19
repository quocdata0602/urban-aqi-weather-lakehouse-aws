resource "aws_cloudwatch_log_group" "worker" {
  name              = "/aws/lambda/urban-aqi-etl-worker"
  retention_in_days = 7
}

resource "aws_lambda_function" "worker" {
  function_name = "urban-aqi-etl-worker"
  description   = "Validate hourly AQI weather messages and write Parquet"

  role          = aws_iam_role.worker.arn
  handler       = "handler.lambda_handler"
  runtime       = "python3.12"
  architectures = ["x86_64"]

  filename         = "${path.module}/worker.zip"
  source_code_hash = filebase64sha256("${path.module}/worker.zip")

  memory_size = 1024
  timeout     = 30

  layers = [
    "arn:aws:lambda:ap-southeast-2:336392948345:layer:AWSSDKPandas-Python312:32"
  ]

  environment {
    variables = {
      LAKEHOUSE_BUCKET = data.aws_s3_bucket.lakehouse.id
      ALERT_TOPIC_ARN  = aws_sns_topic.data_quality_alerts.arn
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.worker_logs,
    aws_iam_role_policy.worker_data,
    aws_cloudwatch_log_group.worker
  ]
}

output "worker_function_name" {
  value = aws_lambda_function.worker.function_name
}