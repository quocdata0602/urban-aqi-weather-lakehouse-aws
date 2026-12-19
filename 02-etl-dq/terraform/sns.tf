variable "alert_email" {
  description = "Email nhan canh bao loi chat luong du lieu"
  type        = string
}

resource "aws_sns_topic" "data_quality_alerts" {
  name = "urban-aqi-data-quality-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.data_quality_alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

output "data_quality_topic_arn" {
  value = aws_sns_topic.data_quality_alerts.arn
}