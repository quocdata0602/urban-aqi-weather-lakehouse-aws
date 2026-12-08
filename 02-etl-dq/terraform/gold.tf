resource "aws_iam_role" "gold" {
  name = "urban-aqi-gold-role"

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

resource "aws_iam_role_policy_attachment" "gold_logs" {
  role       = aws_iam_role.gold.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "gold_data" {
  name = "urban-aqi-gold-data"
  role = aws_iam_role.gold.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = data.aws_s3_bucket.lakehouse.arn
        Condition = {
          StringLike = {
            "s3:prefix" = ["silver/aqi_weather/*"]
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${data.aws_s3_bucket.lakehouse.arn}/silver/aqi_weather/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${data.aws_s3_bucket.lakehouse.arn}/gold/city_daily_summary/*"
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "gold" {
  name              = "/aws/lambda/urban-aqi-gold"
  retention_in_days = 7
}

resource "aws_lambda_function" "gold" {
  function_name = "urban-aqi-gold"
  role          = aws_iam_role.gold.arn
  handler       = "gold_handler.lambda_handler"
  runtime       = "python3.12"
  architectures = ["x86_64"]

  filename         = "${path.module}/gold.zip"
  source_code_hash = filebase64sha256("${path.module}/gold.zip")

  memory_size = 1024
  timeout     = 120

  ephemeral_storage {
    size = 1024
  }

  layers = [
    "arn:aws:lambda:ap-southeast-2:336392948345:layer:AWSSDKPandas-Python312:32"
  ]

  environment {
    variables = {
      LAKEHOUSE_BUCKET = data.aws_s3_bucket.lakehouse.id
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.gold_logs,
    aws_iam_role_policy.gold_data,
    aws_cloudwatch_log_group.gold
  ]
}

output "gold_function_name" {
  value = aws_lambda_function.gold.function_name
}