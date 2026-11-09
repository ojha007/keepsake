# Search: per-photo scene + face vectors (made by the archiver) are stored and grouped into people.
#
#   archiver uploads <member>/items/<id>.item.json  (scene vector from jina-clip-v1, faces from InsightFace)
#   S3 event -> SQS -> indexer Lambda -> S3 Vectors "photos" + "faces", DynamoDB (timeline, people, links)

locals {
  embed_model = "jinaai/jina-clip-v1" # must match archiver/Dockerfile and api/Dockerfile
  embed_dim   = 768
}

# ---------- storage ----------
resource "aws_dynamodb_table" "photos" {
  name                        = "${var.project}-photos"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "pk"
  range_key                   = "sk"
  deletion_protection_enabled = true

  dynamic "attribute" {
    for_each = ["pk", "sk", "gsi1pk", "gsi1sk", "gsi2pk", "gsi2sk", "gsi3pk", "gsi3sk"]
    content {
      name = attribute.value
      type = "S"
    }
  }

  global_secondary_index {
    name            = "gsi1" # timeline per member
    hash_key        = "gsi1pk"
    range_key       = "gsi1sk"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "gsi2" # list of people
    hash_key        = "gsi2pk"
    range_key       = "gsi2sk"
    projection_type = "ALL"
  }

  global_secondary_index {
    name               = "gsi3" # photos with a location, for the map (sparse: only items with GPS)
    hash_key           = "gsi3pk"
    range_key          = "gsi3sk"
    projection_type    = "INCLUDE"
    non_key_attributes = ["id", "lat", "lon", "taken_at", "member"]
  }

  point_in_time_recovery {
    enabled = true
  }

  ttl { # sessions and in-flight sign-ins expire on their own
    attribute_name = "ttl"
    enabled        = true
  }
}

resource "aws_s3vectors_vector_bucket" "photos" {
  vector_bucket_name = "${var.project}-vectors-${random_id.suffix.hex}"
  force_destroy      = true # vectors are derived data; they can be rebuilt from items/*.item.json
}

resource "aws_s3vectors_index" "photos" {
  vector_bucket_name = aws_s3vectors_vector_bucket.photos.vector_bucket_name
  index_name         = "photos"
  data_type          = "float32"
  dimension          = local.embed_dim
  distance_metric    = "cosine"
}

resource "aws_s3vectors_index" "faces" {
  vector_bucket_name = aws_s3vectors_vector_bucket.photos.vector_bucket_name
  index_name         = "faces"
  data_type          = "float32"
  dimension          = 512 # ArcFace
  distance_metric    = "cosine"
}

resource "aws_ecr_repository" "api" {
  name                 = "${var.project}-api"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "api" {
  repository = aws_ecr_repository.api.name
  policy     = aws_ecr_lifecycle_policy.archiver.policy
}

# ---------- indexing queue (S3 event -> SQS) ----------
resource "aws_sqs_queue" "index_dlq" {
  name                      = "${var.project}-index-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "index" {
  name                       = "${var.project}-index"
  visibility_timeout_seconds = 900
  message_retention_seconds  = 1209600
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.index_dlq.arn, maxReceiveCount = 5 })
}

resource "aws_sqs_queue_policy" "index" {
  queue_url = aws_sqs_queue.index.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "s3.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.index.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_s3_bucket.archive.arn } }
    }]
  })
}

resource "aws_s3_bucket_notification" "archive" {
  bucket = aws_s3_bucket.archive.id
  queue {
    queue_arn     = aws_sqs_queue.index.arn
    events        = ["s3:ObjectCreated:*"]
    filter_suffix = ".item.json"
  }
  queue { # Apple's media types (Panoramas, Screenshots, ...) for photos already in Keepsake
    queue_arn     = aws_sqs_queue.index.arn
    events        = ["s3:ObjectCreated:*"]
    filter_suffix = ".tags.json"
  }
  depends_on = [aws_sqs_queue_policy.index]
}

