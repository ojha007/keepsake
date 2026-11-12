"""Giving photos their real date. Archiver runs before November 2026 filed some photos under the day they were
downloaded; the ledger (ASSET# rows) has the date iCloud gave each one."""
from __future__ import annotations

import datetime as dt
import json

from boto3.dynamodb.conditions import Key

import store
from indexing.collections import coll_key
from services import places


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


def fix_dates(hid: str, aid: str) -> int:
    """Photos indexed with the day they were downloaded instead of the day they were taken (archiver runs before
    the download kept iCloud's date): give them their real date, everywhere it's used. Returns how many changed."""
    dates = true_dates(hid, aid)
    if not dates:
        return 0
    fixed = 0
    for where in (places.LIBRARY, places.HIDDEN, places.TRASH):
        rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(places.key(where, hid, aid)))
        wrong = [(it, dates[it.get("primary")]) for it in rows if dates.get(it.get("primary"), it["taken_at"]) != it["taken_at"]]
        for it, when in wrong:
            retime(it, when)
        fixed += len(wrong)
    if fixed:
        print(json.dumps({"level": "info", "msg": "dates fixed", "account": aid, "items": fixed}))
    return fixed


def retime(it: dict, when: str) -> None:
    """Move one item to a new taken_at: its timeline/map keys, collection rows, faces, people links and the year
    its scene vector is filtered by. (Month counts are recounted by backfill.)"""
    t = store.table()
    old = it["taken_at"]
    iid = it["id"]
    fields = {"taken_at": when, "gsi1sk": f"{when}#{iid}"}
    if it.get("gsi3sk"):
        fields["gsi3sk"] = f"{when}#{iid}"
    store.set_fields(f"ITEM#{iid}", "META", **fields)
    with t.batch_writer() as w:
        for c in it.get("collections") or []:
            w.delete_item(Key=coll_key(it, c))
            w.put_item(Item={**coll_key({**it, "taken_at": when}, c), "item_id": iid, "member": it["member"]})
        for pid in it.get("people") or []:
            w.delete_item(Key={"pk": f"PERSON#{pid}", "sk": f"ITEM#{old}#{iid}"})
            w.put_item(Item={"pk": f"PERSON#{pid}", "sk": f"ITEM#{when}#{iid}", "item_id": iid})
    for f in it.get("faces") or []:
        store.set_fields(f"FACE#{f['face_id']}", "META", taken_at=when)
    if old[:4] != when[:4] and it.get("searchable"):
        vec = store.get_vectors([iid]).get(iid)
        if vec:
            store.client("s3vectors").put_vectors(
                vectorBucketName=store.VECTOR_BUCKET, indexName=store.VECTOR_INDEX,
                vectors=[{"key": iid, "data": {"float32": vec},
                          "metadata": {"household": it["household"], "member": it["member"], "year": int(when[:4]), "type": it["type"]}}])
