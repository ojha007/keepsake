"""Links to files in the archive."""
from __future__ import annotations

import re

import media
import store

URL_TTL = 3600


def url(key: str, download_name: str | None = None) -> str:
    """Link for the signed-in app: previews, thumbnails and videos through CloudFront (cacheable, unlocked by the
    household's media cookies); anything else, or a download, as a signed S3 link."""
    if not download_name and media.enabled() and any(f"/{k}" in key for k in media.KINDS):
        return media.path(key)
    return signed(key, download_name)


def signed(key: str, download_name: str | None = None) -> str:
    """A signed S3 link (originals, shared albums), valid for an hour."""
    params = {"Bucket": store.ARCHIVE_BUCKET, "Key": key}
    if download_name:  # the name goes into a header: no quotes, backslashes or line breaks
        safe = re.sub(r'[\x00-\x1f\x7f"\\]', "_", download_name)[:200]
        params["ResponseContentDisposition"] = f'attachment; filename="{safe}"'
    return store.client("s3").generate_presigned_url("get_object", Params=params, ExpiresIn=URL_TTL)
