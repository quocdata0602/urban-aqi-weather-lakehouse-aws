variable "aqi_api_key" {
  description = "AQICN (WAQI) API Token - truyen qua bien moi truong TF_VAR_aqi_api_key"
  type        = string
  sensitive   = true
}

# 1. S3 Lifecycle Rule: Chuyen file JSON tho trong bronze/ cu hon 90 ngay sang Glacier
resource "aws_s3_bucket_lifecycle_configuration" "bronze_glacier" {
  bucket = aws_s3_bucket.bronze_lakehouse.id

  rule {
    id     = "bronze-to-glacier-90d"
    status = "Enabled"

    filter {
      prefix = "bronze/"
    }

    transition {
      days          = 90
      storage_class = "GLACIER"
    }
  }
}

# 2. SSM Parameter Store (SecureString) luu API Key bao mat
resource "aws_ssm_parameter" "aqi_api_key" {
  name        = "/urban-aqi/aqicn-api-key"
  description = "API Token cho AQICN (WAQI) Hourly Ingestion"
  type        = "SecureString"
  value       = var.aqi_api_key
}

# 3. Amazon SQS + Dead-Letter Queue (maxReceiveCount = 3)
resource "aws_sqs_queue" "ingestion_dlq" {
  name                      = "urban-aqi-ingestion-dlq"
  message_retention_seconds = 1209600 # 14 ngay
}

resource "aws_sqs_queue" "ingestion_queue" {
  name                       = "urban-aqi-ingestion-queue"
  visibility_timeout_seconds = 180 # Gap 6 lan timeout Worker Lambda de tranh xu ly trung
  message_retention_seconds  = 345600 # 4 ngay

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.ingestion_dlq.arn
    maxReceiveCount     = 3
  })
}

# 4. CloudWatch Alarm canh bao ngay khi DLQ co >= 1 ban tin loi
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "urban-aqi-ingestion-dlq-alarm"
  alarm_description   = "Canh bao khi SQS DLQ co ban tin loi (sau 3 lan thu lai)"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 300
  statistic           = "Sum"
  threshold           = 1
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = aws_sqs_queue.ingestion_dlq.name
  }
}

# 5. Dong goi code Ingestion Lambda tu dong
data "archive_file" "ingestion_lambda_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../01-ingestion/lambda_ingestion"
  output_path = "${path.module}/build/ingestion_lambda.zip"
}

# 6. IAM Role & Least Privilege Policy cho Ingestion Lambda
resource "aws_iam_role" "ingestion_lambda_role" {
  name = "urban-aqi-ingestion-lambda-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_basic_logs" {
  role       = aws_iam_role.ingestion_lambda_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "ingestion_lambda_policy" {
  name = "urban-aqi-ingestion-lambda-least-privilege"
  role = aws_iam_role.ingestion_lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = aws_ssm_parameter.aqi_api_key.arn
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = aws_sqs_queue.ingestion_queue.arn
      }
    ]
  })
}

# 7. Ingestion Lambda Function (khong dat trong VPC de tranh phi NAT Gateway)
resource "aws_lambda_function" "ingestion" {
  function_name    = "urban-aqi-ingestion-lambda"
  role             = aws_iam_role.ingestion_lambda_role.arn
  handler          = "handler.lambda_handler"
  runtime          = "python3.12"
  timeout          = 30
  memory_size      = 128
  filename         = data.archive_file.ingestion_lambda_zip.output_path
  source_code_hash = data.archive_file.ingestion_lambda_zip.output_base64sha256

  environment {
    variables = {
      SSM_API_KEY_PARAM = aws_ssm_parameter.aqi_api_key.name
      SQS_QUEUE_URL     = aws_sqs_queue.ingestion_queue.url
    }
  }
}

# 8. EventBridge Scheduler (rate 1 hour) kich hoat Ingestion Lambda
resource "aws_iam_role" "scheduler_role" {
  name = "urban-aqi-eventbridge-scheduler-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler_invoke_lambda" {
  name = "urban-aqi-scheduler-invoke-lambda"
  role = aws_iam_role.scheduler_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = aws_lambda_function.ingestion.arn
    }]
  })
}

resource "aws_scheduler_schedule" "hourly_ingestion" {
  name       = "urban-aqi-hourly-ingestion"
  group_name = "default"

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression = "rate(1 hour)"

  target {
    arn      = aws_lambda_function.ingestion.arn
    role_arn = aws_iam_role.scheduler_role.arn
  }
}

# Outputs
output "sqs_queue_url" {
  value = aws_sqs_queue.ingestion_queue.url
}

output "sqs_queue_arn" {
  value = aws_sqs_queue.ingestion_queue.arn
}

output "sqs_dlq_arn" {
  value = aws_sqs_queue.ingestion_dlq.arn
}

output "ingestion_lambda_name" {
  value = aws_lambda_function.ingestion.function_name
}