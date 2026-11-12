"""How much each account's archive holds in S3, for Storage & savings."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import store

ARCHIVE_KINDS = ("photos", "previews", "thumbs", "videos")


def storage_stats(job: dict | None = None) -> dict:
    """Size up each account's archive in S3 (listing is cheap: ~US$0.005 per 1,000 files)."""
    household = (job or {}).get("household")

    def size(prefix: str) -> tuple[int, int]:
        n = total = 0
        for page in store.client("s3").get_paginator("list_objects_v2").paginate(Bucket=store.ARCHIVE_BUCKET, Prefix=prefix):
            for o in page.get("Contents", []):
                n, total = n + 1, total + o["Size"]
        return n, total

    accounts = [a for a in store.all_accounts() if not household or a["household"] == household]
    prefixes = {(a["household"], a["id"], kind): f"{store.household_prefix(a['household'], a['id'])}/{kind}/"
                for a in accounts for kind in ARCHIVE_KINDS}
    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = dict(zip(prefixes, pool.map(size, prefixes.values()), strict=True))
    for a in accounts:
        k = {kind: sizes[(a["household"], a["id"], kind)] for kind in ARCHIVE_KINDS}
        stats = {"originals_files": k["photos"][0], "originals_bytes": k["photos"][1],
                 "previews_bytes": k["previews"][1] + k["thumbs"][1], "videos_bytes": k["videos"][1], "updated": store.now()}
        store.update_account(a["household"], a["id"], storage=stats)
    return {"accounts": len(accounts)}
