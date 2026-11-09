# Archive bucket (your photos, previews, item metadata) and state bucket (iCloud sessions, run manifests)

locals {
  name           = var.project
  archive_bucket = "${var.project}-archive-${random_id.suffix.hex}"
  state_bucket   = "${var.project}-state-${random_id.suffix.hex}"
  log_group      = "/ecs/${var.project}"
}

# ---------------------------------------------------------------------------
# S3: archive bucket (your photos) + state bucket (login session, manifests)
# ---------------------------------------------------------------------------
resource "aws_s3_bucket" "archive" {
  bucket = local.archive_bucket
  lifecycle {
    prevent_destroy = true # protects your photos from `terraform destroy`
  }
}

resource "aws_s3_bucket" "state" {
  bucket = local.state_bucket
}

locals {
  buckets = {
    archive = aws_s3_bucket.archive
    state   = aws_s3_bucket.state
  }
}

resource "aws_s3_bucket_public_access_block" "b" {
  for_each                = local.buckets
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "b" {
  for_each = local.buckets
  bucket   = each.value.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "b" {
  for_each = local.buckets
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "b" {
  for_each = local.buckets
  bucket   = each.value.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "archive" {
  bucket = aws_s3_bucket.archive.id
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "expire-old-cookie-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

data "aws_iam_policy_document" "tls_only" {
  for_each = local.buckets
  # The app's photos through CloudFront (media.tf): previews, thumbnails and videos only, never originals or metadata
  dynamic "statement" {
    for_each = each.key == "archive" ? [1] : []
    content {
      sid       = "CloudFrontReadsPreviews"
      effect    = "Allow"
      actions   = ["s3:GetObject"]
      resources = [for kind in ["previews", "thumbs", "videos"] : "${each.value.arn}/households/*/*/${kind}/*"]
      principals {
        type        = "Service"
        identifiers = ["cloudfront.amazonaws.com"]
      }
      condition {
        test     = "StringEquals"
        variable = "AWS:SourceArn"
        values   = [aws_cloudfront_distribution.web.arn]
      }
    }
  }
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value.arn, "${each.value.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "b" {
  for_each   = local.buckets
  bucket     = each.value.id
  policy     = data.aws_iam_policy_document.tls_only[each.key].json
  depends_on = [aws_s3_bucket_public_access_block.b]
}

