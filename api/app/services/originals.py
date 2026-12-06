"""Originals in deep storage: their status, and getting them back (a restore takes up to 12 hours)."""
from __future__ import annotations

import datetime as dt
import os
import re

from botocore.exceptions import ClientError

import store
from services.links import url
from web.http import HttpError

RESTORE_DAYS = 7
# Getting originals back costs money (about US$0.02/GB plus requests), so one household can ask for at most this much a
# day: plenty for real use, and a stolen session (or a stuck script) can't run up a bill restoring the whole archive.
RESTORE_GB_PER_DAY = float(os.environ.get("RESTORE_GB_PER_DAY", "50"))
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


def reserve(household: str, nbytes: int) -> None:
    """Count nbytes against today's restore allowance, or refuse (HTTP 429) if it would go over."""
    if nbytes <= 0:
        return
    cap = int(RESTORE_GB_PER_DAY * 1e9)
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    try:
        store.table().update_item(
            Key={"pk": f"RESTORES#{household}", "sk": day},
            UpdateExpression="ADD #b :n SET #t = :ttl",
            ConditionExpression="attribute_not_exists(#b) OR #b <= :room",
            ExpressionAttributeNames={"#b": "bytes", "#t": "ttl"},
            ExpressionAttributeValues={":n": nbytes, ":room": cap - nbytes, ":ttl": store.now() + 3 * 86400})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        raise HttpError(429, f"That's more than Keepsake gets back from deep storage in one day ({RESTORE_GB_PER_DAY:g} GB). "
                             "Pick fewer photos, or try again tomorrow.") from e
