"""The archive ledger: one DynamoDB row per iCloud asset (photo/video), keyed by Apple's asset ID.

    pk = ASSET#<household>#<account>    sk = <Apple asset ID>

    filename, created, kind            what it is
    files {original|adjusted|live: {key, size, sha256}}
                                       where each file is in the archive (key relative to .../photos/)
    archived_at, adopted               when it was archived (adopted = found already archived by icloudpd)
    previews_version                   which previews it has
    recent_at                          previewed while still recent (originals not archived yet)
    deleted_at                         when Keepsake moved it to iCloud's Recently Deleted
    gone_at                            when it was first missing from iCloud (deleted on a phone, etc.)

Every run reads the whole ledger once (a few MB even for big libraries) and writes the rows it changes.
"""
from __future__ import annotations

import os
from decimal import Decimal
from functools import cache

import boto3
from boto3.dynamodb.conditions import Key


@cache
def table():
    return boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "ap-southeast-2")).Table(os.environ["TABLE"])


def pk(household: str, account: str) -> str:
    return f"ASSET#{household}#{account}"


def _plain(v):
    if isinstance(v, Decimal):
        return int(v) if v == int(v) else float(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def load(household: str, account: str) -> dict[str, dict]:
    rows, kw = {}, {"KeyConditionExpression": Key("pk").eq(pk(household, account))}
    while True:
        r = table().query(**kw)
        for it in r["Items"]:
            rows[it["sk"]] = _plain(it)
        if "LastEvaluatedKey" not in r:
            return rows
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def save(household: str, account: str, rows: list[dict]) -> None:
    """Write whole rows (each has 'sk' = asset ID)."""
    with table().batch_writer(overwrite_by_pkeys=["pk", "sk"]) as w:
        for row in rows:
            w.put_item(Item={**{k: v for k, v in row.items() if v is not None}, "pk": pk(household, account)})


def stats(rows: dict[str, dict]) -> dict:
    """Totals for Storage & savings: what's archived, and what Keepsake has removed from iCloud."""
    out = {"archived_files": 0, "archived_bytes": 0, "freed_files": 0, "freed_bytes": 0, "assets": 0}
    for r in rows.values():
        files = r.get("files") or {}
        size = sum(int(f.get("size", 0)) for f in files.values())
        if r.get("archived_at") and not r.get("erased_at"):  # erased: deleted in Keepsake for good
            out["assets"] += 1
            out["archived_files"] += len(files)
            out["archived_bytes"] += size
        if r.get("deleted_at"):
            out["freed_files"] += len(files)
            out["freed_bytes"] += size
    return out
