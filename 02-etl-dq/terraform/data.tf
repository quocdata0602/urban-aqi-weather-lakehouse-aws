data "aws_s3_bucket" "lakehouse" {
  bucket = "urban-aqi-weather-lakehouse-369904858402"
}

data "aws_sqs_queue" "ingestion" {
  name = "urban-aqi-ingestion-queue"
}

output "lakehouse_bucket" {
  value = data.aws_s3_bucket.lakehouse.id
}

output "ingestion_queue_arn" {
  value = data.aws_sqs_queue.ingestion.arn
}

output "ingestion_queue_url" {
  value = data.aws_sqs_queue.ingestion.url
}