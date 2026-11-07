terraform {
  required_version = ">= 1.10"

  # State lives in a private, versioned S3 bucket in your account (created by `./keepsake deploy`,
  # settings in backend.hcl), so losing your computer doesn't lose track of what Keepsake created.
  backend "s3" {}

  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = var.project }
  }
}

data "aws_caller_identity" "me" {}

# Random suffix keeps bucket names globally unique
resource "random_id" "suffix" {
  byte_length = 3
}

