terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "ap-southeast-2"
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "bronze_lakehouse" {
  bucket        = "urban-aqi-weather-lakehouse-${data.aws_caller_identity.current.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "bronze_lakehouse" {
  bucket                  = aws_s3_bucket.bronze_lakehouse.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "s3_bronze_uri" {
  value = "s3://${aws_s3_bucket.bronze_lakehouse.bucket}/bronze/"
}