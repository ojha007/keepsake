"""Originals in deep storage: their status, and getting them back (a restore takes up to 12 hours)."""
from __future__ import annotations

import re

from botocore.exceptions import ClientError

import store
from services.links import url

RESTORE_DAYS = 7
DEEP = ("GLACIER", "DEEP_ARCHIVE")
SKIP_RESTORE_ERRORS = ("RestoreAlreadyInProgress", "InvalidObjectState", "NoSuchKey", "404")


def status(key: str) -> dict:
    name = key.rsplit("/", 1)[-1]
    try:
        h = store.client("s3").head_object(Bucket=store.ARCHIVE_BUCKET, Key=key)
    except ClientError:
        return {"name": name, "status": "missing"}
    sc = h.get("StorageClass", "STANDARD")
    restore = h.get("Restore", "")
    info = {"name": name, "size": h["ContentLength"], "storage_class": sc}
    if sc not in DEEP:
        return {**info, "status": "available", "url": url(key, name)}
    if 'ongoing-request="true"' in restore:
        return {**info, "status": "restoring"}
    if 'ongoing-request="false"' in restore:
        exp = re.search(r'expiry-date="([^"]+)"', restore)
        return {**info, "status": "restored", "url": url(key, name), "expires": exp.group(1) if exp else None}
    return {**info, "status": "archived"}


def restore(key: str) -> bool:
    """Ask S3 to bring one original back for RESTORE_DAYS days. False if there was nothing to do
    (already restoring or restored, not in deep storage, or a recent photo not archived yet)."""
    try:
        store.client("s3").restore_object(Bucket=store.ARCHIVE_BUCKET, Key=key, RestoreRequest={
            "Days": RESTORE_DAYS, "GlacierJobParameters": {"Tier": "Standard"}})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] in SKIP_RESTORE_ERRORS:
            return False
        raise
