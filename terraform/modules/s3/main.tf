# S3 Bucket for storing CloudWatch metrics
resource "aws_s3_bucket" "metrics" {
  bucket = "${var.project_name}-${var.environment}-metrics"

  tags = {
    Name = "${var.project_name}-${var.environment}-metrics"
  }
}

# Enable versioning (optional, for data history)
resource "aws_s3_bucket_versioning" "metrics" {
  bucket = aws_s3_bucket.metrics.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Enable server-side encryption
resource "aws_s3_bucket_server_side_encryption_configuration" "metrics" {
  bucket = aws_s3_bucket.metrics.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Block public access
resource "aws_s3_bucket_public_access_block" "metrics" {
  bucket = aws_s3_bucket.metrics.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets  = true
}

# Lifecycle policy - delete old metrics after 90 days (optional)
resource "aws_s3_bucket_lifecycle_configuration" "metrics" {
  bucket = aws_s3_bucket.metrics.id

  rule {
    id     = "delete-old-metrics"
    status = "Enabled"

    expiration {
      days = 90
    }
  }
}
