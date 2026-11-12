"""Longer jobs that run in the background (see background.py): recounts, merges, storage sizes, clean-ups."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

from boto3.dynamodb.conditions import Key

import store
from indexer import collections_of, cover_score, geo_fields, set_collections
from services import library, places

ARCHIVE_KINDS = ("photos", "previews", "thumbs", "videos")


def _recount(pk: str, account: str, counts: dict[str, int], covers: dict[str, str] | None = None) -> None:
    """Replace one account's counter rows (<account>#<key> under pk) with these counts (and covers)."""
    old = store.query_all(KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with(f"{account}#"))
    with store.table().batch_writer() as w:
        for r in old:
            if r["sk"].rpartition("#")[2] not in counts:
                w.delete_item(Key={"pk": pk, "sk": r["sk"]})
        for k, n in counts.items():
            w.put_item(Item={"pk": pk, "sk": f"{account}#{k}", "count": n,
                             **({"cover": covers[k]} if covers and k in covers else {})})


def backfill(_job: dict | None = None) -> dict:
    """Bring items indexed by an older version up to date: map index fields, collections (Videos, Panoramas, ...),
    and the per-month and per-collection counts (recounted from scratch, so they also repair any drift)."""
    updated = 0
    for acc in store.all_accounts():
        hid, aid = acc["household"], acc["id"]
        rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(places.key(places.LIBRARY, hid, aid)))
        months: dict[str, int] = {}
        best: dict[str, tuple[float, str]] = {}  # month -> (score, item id): the month's cover
        colls: dict[str, int] = {}
        for it in rows:
            month = it["taken_at"][:7]
            months[month] = months.get(month, 0) + 1
            score = (cover_score(it), it["id"])
            if month not in best or score > best[month]:
                best[month] = score
            updated += set_collections(it, collections_of(it))
            for c in it.get("collections") or []:
                colls[c] = colls.get(c, 0) + 1
            geo = geo_fields(it) if it.get("gps") and "gsi3pk" not in it else {}
            if geo:
                store.set_fields(it["pk"], "META", **geo)
                updated += 1
        _recount(f"MONTHS#{hid}", aid, months, {m: i for m, (_, i) in best.items()})
        _recount(f"COLLS#{hid}", aid, colls)
    print(json.dumps({"level": "info", "msg": "backfill done", "updated": updated}))
    return {"updated": updated}


def merge_people(job: dict) -> None:
    """Move every face and photo link of one person (job["from"]) to another (job["into"])."""
    src, dst = job["from"], job["into"]
    t = store.table()
    src_p, dst_p = store.get_person(src) or {}, store.get_person(dst) or {}
    links = store.person_links(src, "")
    with t.batch_writer() as bw:
        for link in links:
            if link["sk"] == "META":
                continue
            bw.put_item(Item=store.to_dynamo({**link, "pk": f"PERSON#{dst}"}))
            bw.delete_item(Key={"pk": link["pk"], "sk": link["sk"]})
    for link in links:
        if link["sk"].startswith("FACE#"):
            store.set_fields(link["sk"], "META", person_id=dst)
        elif link["sk"].startswith("ITEM#"):
            it = store.get_item(link["item_id"])
            if it:
                faces = [{**f, "person_id": dst if f["person_id"] == src else f["person_id"]} for f in it.get("faces", [])]
                store.set_fields(f"ITEM#{it['id']}", "META", faces=faces, people=sorted({f["person_id"] for f in faces}))
    extra = [src_p["name"]] if src_p.get("name") and src_p.get("name") != dst_p.get("name") else []
    store.set_fields(f"PERSON#{dst}", "META",
                     aliases=sorted(set(dst_p.get("aliases", []) + src_p.get("aliases", []) + extra)),
                     me_for=sorted(set(dst_p.get("me_for", []) + src_p.get("me_for", []))),
                     name=dst_p.get("name") or src_p.get("name", ""))
    store.add_count(f"PERSON#{dst}", "META", int(src_p.get("face_count", 0)), attr="face_count")
    store.set_fields(f"PERSON#{src}", "META", face_count=0, merged_at=int(time.time()))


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


def move_photos(job: dict) -> dict:
    """A big hide / unhide / delete / recover batch (queued by the web request)."""
    return {"moved": library.apply(job["household"], job["item_ids"], job["action"])}


def clear_album(job: dict) -> dict:
    """Remove a deleted album's photo links (the album itself is gone already)."""
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{job['album']}"))
    with store.table().batch_writer() as bw:
        for r in rows:
            bw.delete_item(Key={"pk": r["pk"], "sk": r["sk"]})
    return {"removed": len(rows)}
