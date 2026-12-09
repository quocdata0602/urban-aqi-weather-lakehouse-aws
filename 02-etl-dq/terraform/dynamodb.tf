resource "aws_iam_role_policy" "worker_dynamodb" {
  name = "urban-aqi-etl-worker-dynamodb"
  role = aws_iam_role.worker.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "UpdateCityCurrentAndHistory"
      Effect = "Allow"
      Action = [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem"
      ]
      Resource = "arn:aws:dynamodb:ap-southeast-2:369904858402:table/aqi_city"
    }]
  })
}