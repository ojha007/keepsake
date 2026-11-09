# The app's photos through CloudFront: /media/households/<hh>/<account>/(previews|thumbs|videos)/... on the app's own
# domain, cached by browsers and CloudFront, unlocked by CloudFront signed cookies the API sets for one household.
#
# The signing key pair is made by `./keepsake deploy` (ensure_media_key): the private half goes straight into SSM,
# encrypted, and is never in Terraform state or this folder; only the public half is here (media-public-key.pem).

locals {
  media_public_key = "${path.module}/media-public-key.pem"
  media_key_param  = "/${var.project}/media-signing-key"
}

resource "aws_cloudfront_public_key" "media" {
  name_prefix = "${var.project}-media-"
  comment     = "Checks the signed cookies that unlock photos at /media/"
  encoded_key = fileexists(local.media_public_key) ? file(local.media_public_key) : ""
  lifecycle {
    create_before_destroy = true
    precondition {
      condition     = fileexists(local.media_public_key)
      error_message = "infra/media-public-key.pem is missing. Run ./keepsake deploy (it creates the key pair first)."
    }
  }
}

resource "aws_cloudfront_key_group" "media" {
  name  = "${var.project}-media"
  items = [aws_cloudfront_public_key.media.id]
}

# /media/<key> -> <key> in the archive bucket; anything but previews, thumbnails and videos is refused
resource "aws_cloudfront_function" "media" {
  name    = "${var.project}-media"
  runtime = "cloudfront-js-2.0"
  publish = true
  code    = <<-JS
    function handler(event) {
      var r = event.request;
      var m = r.uri.match(/^\/media\/(households\/[^\/]+\/[^\/]+\/(previews|thumbs|videos)\/.+)$/);
      if (!m || r.uri.indexOf('..') !== -1) {
        return { statusCode: 404, statusDescription: 'Not Found' };
      }
      r.uri = '/' + m[1];
      return r;
    }
  JS
}

# Browsers may keep a photo for a day (the address only changes if the photo does)
resource "aws_cloudfront_response_headers_policy" "media" {
  name = "${var.project}-media"
  custom_headers_config {
    items {
      header   = "Cache-Control"
      value    = "private, max-age=86400"
      override = true
    }
  }
  security_headers_config {
    content_type_options {
      override = true
    }
  }
}
