"""Giving photos their real date. Archiver runs before November 2026 filed some photos under the day they were
downloaded; the ledger (ASSET# rows) has the date iCloud gave each one."""
from __future__ import annotations

import datetime as dt
import json
import time

from boto3.dynamodb.conditions import Key

import store
from indexing.collections import coll_key
from services import places

VECTOR_BATCH = 100


def _iso(created: str) -> str:
    t = dt.datetime.fromisoformat(created)
    t = t.replace(tzinfo=dt.timezone.utc) if t.tzinfo is None else t.astimezone(dt.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def true_dates(hid: str, aid: str) -> dict[str, str]:
    """Archive key of each original -> when iCloud says it was taken (from the archiver's ledger)."""
    prefix = f"{store.household_prefix(hid, aid)}/photos/"
    out = {}
    for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"ASSET#{hid}#{aid}")):
        if not r.get("created"):
            continue
        when = _iso(r["created"])
        rels = [f.get("key") for f in (r.get("files") or {}).values()] + list((r.get("paths") or {}).values())
        for rel in filter(None, rels):
            out[prefix + rel] = when
    return out


def fix_dates(hid: str, aid: str, deadline: float | None = None) -> tuple[int, bool]:
    """Photos indexed with the day they were downloaded instead of the day they were taken (archiver runs before
    the download kept iCloud's date): give them their real date, everywhere it's used.
    Returns (how many changed, finished). Stops early at `deadline` (time.monotonic()); running it again carries on,
    since only photos with the wrong date are touched."""
    dates = true_dates(hid, aid)
    fixed, vectors = 0, []
    try:
        for where in (places.LIBRARY, places.HIDDEN, places.TRASH):
            rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(places.key(where, hid, aid)))
            for it in rows:
                when = dates.get(it.get("primary"), it["taken_at"])
                if when == it["taken_at"]:
                    continue
                if deadline is not None and time.monotonic() > deadline:
                    return fixed, False
                if retime(it, when):
                    vectors.append((it, when))
                if len(vectors) >= VECTOR_BATCH:
                    _set_years(vectors)
                    vectors = []
                fixed += 1
        return fixed, True
    finally:
        _set_years(vectors)
        if fixed:
            print(json.dumps({"level": "info", "msg": "dates fixed", "account": aid, "items": fixed}))


def retime(it: dict, when: str) -> bool:
    """Move one item to a new taken_at: its timeline/map keys, collection rows, faces and people links. Returns whether
    its scene vector (filtered by year in searches) needs the new year too. (Month counts: backfill recounts them.)"""
    old, iid = it["taken_at"], it["id"]
    fields = {"taken_at": when, "gsi1sk": f"{when}#{iid}"}
    if it.get("gsi3sk"):
        fields["gsi3sk"] = f"{when}#{iid}"
    store.set_fields(f"ITEM#{iid}", "META", **fields)
    with store.table().batch_writer() as w:
        for c in it.get("collections") or []:
            w.delete_item(Key=coll_key(it, c))
            w.put_item(Item={**coll_key({**it, "taken_at": when}, c), "item_id": iid, "member": it["member"]})
        for pid in it.get("people") or []:
            w.delete_item(Key={"pk": f"PERSON#{pid}", "sk": f"ITEM#{old}#{iid}"})
            w.put_item(Item={"pk": f"PERSON#{pid}", "sk": f"ITEM#{when}#{iid}", "item_id": iid})
    for f in it.get("faces") or []:
        store.set_fields(f"FACE#{f['face_id']}", "META", taken_at=when)
    return old[:4] != when[:4] and bool(it.get("searchable"))


def _set_years(batch: list[tuple[dict, str]]) -> None:
    """Rewrite these items' scene vectors with their new year, a hundred at a time (S3 Vectors has no partial update)."""
    if not batch:
        return
    found = store.get_vectors([it["id"] for it, _ in batch])
    vectors = [{"key": it["id"], "data": {"float32": found[it["id"]]},
                "metadata": {"household": it["household"], "member": it["member"], "year": int(when[:4]), "type": it["type"]}}
               for it, when in batch if it["id"] in found]
    if vectors:
        store.client("s3vectors").put_vectors(vectorBucketName=store.VECTOR_BUCKET, indexName=store.VECTOR_INDEX, vectors=vectors)
