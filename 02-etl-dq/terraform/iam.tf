resource "aws_iam_role" "worker" {
  name = "urban-aqi-etl-worker-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "worker_logs" {
  role       = aws_iam_role.worker.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "worker_data" {
  name = "urban-aqi-etl-worker-data"
  role = aws_iam_role.worker.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "WritePipelineObjects"
        Effect = "Allow"
        Action = ["s3:PutObject"]
        Resource = [
          "${data.aws_s3_bucket.lakehouse.arn}/bronze/worker_messages/*",
          "${data.aws_s3_bucket.lakehouse.arn}/silver/aqi_weather/*",
          "${data.aws_s3_bucket.lakehouse.arn}/reports/data_quality/*"
        ]
      },
      {
        Sid      = "PublishQualityAlerts"
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = aws_sns_topic.data_quality_alerts.arn
      },
      {
        Sid    = "ConsumeIngestionQueue"
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes"
        ]
        Resource = data.aws_sqs_queue.ingestion.arn
      }
    ]
  })
}