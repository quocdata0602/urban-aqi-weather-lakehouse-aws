terraform {
  required_version = ">= 1.5, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region              = "ap-southeast-2"
  profile             = "urban-aqi"
  allowed_account_ids = ["369904858402"]

  default_tags {
    tags = {
      Project   = "urban-aqi-weather-lakehouse"
      Component = "etl-dq"
      ManagedBy = "Terraform"
    }
  }
}