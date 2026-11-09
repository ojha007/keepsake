"""Erase photos from Recently Deleted for good.

Runs as its own Lambda (keepsake-purge): the only part of Keepsake allowed to delete from the archive, and it
only ever erases photos that are in Recently Deleted (timeline key TRASH#...). It reads the erase queue:
  - {} daily (the "daily" job): photos deleted more than TRASH_DAYS days ago, and
  - {"household": ..., "item_ids": [...] or null, "now": true} when an admin empties Recently Deleted.

For each photo it removes every version of its files (the bucket is versioned, so a plain delete would keep
the bytes), its previews, its search and face vectors, and its album, favourite and people links. The item row
stays as a small ERASED# marker so a later archive run never brings the photo back, and the archive ledger row
is marked erased, so the archiver neither re-archives it nor counts it, and removes it from iCloud too if
"Free up iCloud space" is on.
"""
from __future__ import annotations

import json
import os
import time

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import store
from store import table

TRASH_DAYS = int(os.environ.get("TRASH_DAYS", "30"))


def handler(event, _context=None):
    """Messages from the erase queue (see services/tasks.py), or one request invoked directly."""
    if "Records" in (event or {}):
        failures = []
        for record in event["Records"]:
            try:
                sweep(json.loads(record["body"]))
            except Exception as e:  # noqa: BLE001 - retried by SQS, then parked in the dead-letter queue
                print(json.dumps({"level": "error", "msg": "erase failed", "error": str(e)}))
                failures.append({"itemIdentifier": record["messageId"]})
        return {"batchItemFailures": failures}
    return sweep(event or {})


def sweep(event: dict) -> dict:
    hid, ids, now = event.get("household"), event.get("item_ids"), bool(event.get("now"))
    cutoff = int(time.time()) - TRASH_DAYS * 86400
    erased = 0
    for acc in store.all_accounts():
        if hid and acc["household"] != hid:
            continue
        rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(f"TRASH#{acc['household']}#{acc['id']}"))
        due = [it for it in rows if (ids is None or it["id"] in ids) and (now or int(it.get("trashed_at", 0)) <= cutoff)]
        if not due:
            continue
        ledger = store.query_all(KeyConditionExpression=Key("pk").eq(f"ASSET#{acc['household']}#{acc['id']}"))
        for it in due:
            erase(it, ledger)
            erased += 1
    print(json.dumps({"level": "info", "msg": "purge done", "erased": erased}))
    return {"erased": erased}


def _delete_all_versions(key: str) -> None:
    s3 = store.client("s3")
    doomed = []
    for page in s3.get_paginator("list_object_versions").paginate(Bucket=store.ARCHIVE_BUCKET, Prefix=key):
        for v in page.get("Versions", []) + page.get("DeleteMarkers", []):
            if v["Key"] == key:
                doomed.append({"Key": key, "VersionId": v["VersionId"]})
    for group in store.chunks(doomed, 1000):
        s3.delete_objects(Bucket=store.ARCHIVE_BUCKET, Delete={"Objects": group, "Quiet": True})


def erase(it: dict, ledger: list[dict]) -> None:
    hid, member, iid = it["household"], it["member"], it["id"]
    prefix = f"households/{hid}/{member}/"
    keys = [f["key"] for f in it.get("files") or []] + [it.get("preview"), it.get("thumb"), it.get("video"),
                                                        f"{prefix}items/{iid}.item.json"]
    for key in filter(None, keys):
        if not key.startswith(prefix):  # never touch anything outside this photo's own account folder
            raise ValueError(f"refusing to erase {key} for item {iid}")
        _delete_all_versions(key)

    faces = it.get("faces") or []
    vectors = store.client("s3vectors")
    vectors.delete_vectors(vectorBucketName=store.VECTOR_BUCKET, indexName=store.VECTOR_INDEX, keys=[iid])
    if faces:
        vectors.delete_vectors(vectorBucketName=store.VECTOR_BUCKET, indexName=store.FACES_INDEX, keys=[f["face_id"] for f in faces])

    t = table()
    for f in faces:
        pid = f["person_id"]
        t.delete_item(Key={"pk": f"FACE#{f['face_id']}", "sk": "META"})
        t.delete_item(Key={"pk": f"PERSON#{pid}", "sk": f"FACE#{f['face_id']}"})
        t.delete_item(Key={"pk": f"PERSON#{pid}", "sk": f"ITEM#{it['taken_at']}#{iid}"})
        t.update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="ADD face_count :n",
                      ExpressionAttributeValues={":n": -1})
        try:  # this photo was the person's cover: the next face found picks a new one
            t.update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="REMOVE cover, cover_score",
                          ConditionExpression="cover.item_id = :i", ExpressionAttributeValues={":i": iid})
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    for album in store.query_all(KeyConditionExpression=Key("pk").eq(f"HH#{hid}") & Key("sk").begins_with("ALBUM#")):
        aid = album["sk"].split("#", 1)[1]
        r = t.delete_item(Key={"pk": f"ALBUM#{aid}", "sk": f"ITEM#{iid}"}, ReturnValues="ALL_OLD")
        if r.get("Attributes"):
            t.update_item(Key={"pk": f"HH#{hid}", "sk": album["sk"]}, UpdateExpression="ADD #c :n",
                          ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": -1})
    for m in store.list_members(hid):
        email = m.get("email") or m["sk"].split("#", 1)[1]
        t.delete_item(Key={"pk": f"FAV#{hid}#{email}", "sk": f"ITEM#{iid}"})

    rels = {k[len(prefix) + len("photos/"):] for k in keys if k and k.startswith(f"{prefix}photos/")}
    for row in ledger:
        mine = {f.get("key") for f in (row.get("files") or {}).values()} | set((row.get("paths") or {}).values())
        if rels & mine:
            t.update_item(Key={"pk": row["pk"], "sk": row["sk"]}, UpdateExpression="SET erased_at = :t",
                          ExpressionAttributeValues={":t": int(time.time())})

    # keep a small marker: the archiver's item file for this photo won't bring it back (indexer.refresh_item)
    t.put_item(Item={"pk": f"ITEM#{iid}", "sk": "META", "id": iid, "household": hid, "member": member,
                     "taken_at": it["taken_at"], "type": it.get("type", "photo"),
                     "gsi1pk": f"ERASED#{hid}#{member}", "gsi1sk": it["gsi1sk"],
                     "erased_at": int(time.time()), "indexed_at": int(it.get("indexed_at") or time.time())})
    print(json.dumps({"level": "info", "msg": "erased", "id": iid, "files": len(keys)}))
