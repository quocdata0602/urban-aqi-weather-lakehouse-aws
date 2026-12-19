resource "aws_iam_role" "gold_scheduler" {
  name = "urban-aqi-gold-scheduler-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "scheduler.amazonaws.com"
      }
      Action = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = "369904858402"
        }
        ArnEquals = {
          "aws:SourceArn" = "arn:aws:scheduler:ap-southeast-2:369904858402:schedule-group/default"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "gold_scheduler" {
  name = "invoke-gold-lambda"
  role = aws_iam_role.gold_scheduler.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = aws_lambda_function.gold.arn
    }]
  })
}

resource "aws_scheduler_schedule" "gold_daily" {
  name                         = "urban-aqi-gold-daily"
  group_name                   = "default"
  schedule_expression          = "cron(15 0 * * ? *)"
  schedule_expression_timezone = "Asia/Ho_Chi_Minh"
  state                        = "ENABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.gold.arn
    role_arn = aws_iam_role.gold_scheduler.arn
    input    = "{}"

    retry_policy {
      maximum_event_age_in_seconds = 3600
      maximum_retry_attempts       = 2
    }
  }

  depends_on = [
    aws_iam_role_policy.gold_scheduler
  ]
}