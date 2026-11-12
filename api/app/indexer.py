"""SQS-triggered indexer: one message per uploaded <member>/items/<id>.item.json.

The archive job already ran the open-source models, so each item file carries:
  embedding  scene vector (jina-clip-v1)        -> S3 Vectors index "photos"
  faces      boxes + face vectors (ArcFace)     -> S3 Vectors index "faces", grouped into people
This Lambda only stores and groups them; it calls no paid AI services.
It also files every item into its collections (Videos, Selfies, Panoramas, ... like Apple's Media Types), from
the item's own media types and <member>/meta/apple.tags.json (Apple's media types of items already indexed).
Safe to re-run: items already indexed are skipped.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import uuid

from botocore.exceptions import ClientError

import store
from store import client, table, to_dynamo

FACE_MATCH_THRESHOLD = float(os.environ.get("FACE_MATCH_THRESHOLD", "0.5"))  # cosine similarity (ArcFace)


def handler(event, _context):
    failures = []
    for record in event.get("Records", []):
        try:
            for key in _keys_from_sqs(record):
                index_item_key(key)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"level": "error", "msg": str(e), "message_id": record.get("messageId")}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def _keys_from_sqs(record) -> list[str]:
    body = json.loads(record["body"])
    if body.get("Event") == "s3:TestEvent":
        return []
    if "item_key" in body:  # manual re-index message
        return [body["item_key"]]
    return [urllib.parse.unquote_plus(r["s3"]["object"]["key"]) for r in body.get("Records", [])]


def index_item_key(key: str) -> None:
    if key.endswith(".tags.json"):
        apply_tags_file(key)
        return
    obj = client("s3").get_object(Bucket=store.ARCHIVE_BUCKET, Key=key)
    item = json.loads(obj["Body"].read())
    existing = store.get_item(item["id"])
    if existing and existing.get("indexed_at"):
        refresh_item(existing, item)
        return

    hid = item["household"]
    if not key.startswith(f"households/{hid}/{item['member']}/"):  # never trust a file's claim about whose it is
        raise ValueError(f"item {item.get('id')} household/account doesn't match its location {key}")
    embedding = item.pop("embedding", None)
    raw_faces = item.pop("faces", None) or []

    if embedding:
        client("s3vectors").put_vectors(
            vectorBucketName=store.VECTOR_BUCKET, indexName=store.VECTOR_INDEX,
            vectors=[{"key": item["id"], "data": {"float32": embedding},
                      "metadata": {"household": hid, "member": item["member"], "year": int(item["taken_at"][:4]), "type": item["type"]}}],
        )

    faces = []
    for i, f in enumerate(raw_faces):
        face_id = f"{item['id']}-{i:02d}"
        person_id = match_person(hid, f["embedding"])
        client("s3vectors").put_vectors(
            vectorBucketName=store.VECTOR_BUCKET, indexName=store.FACES_INDEX,
            vectors=[{"key": face_id, "data": {"float32": f["embedding"]}, "metadata": {"household": hid, "item": item["id"]}}],
        )
        face = {"face_id": face_id, "person_id": person_id, "box": f["box"], "confidence": round(f.get("score", 1.0) * 100, 1)}
        save_face(item, face)
        faces.append(face)

    record = {
        **item,
        **geo_fields(item),
        "archived": item.get("archived", True),
        "pk": f"ITEM#{item['id']}", "sk": "META",
        "gsi1pk": f"TL#{hid}#{item['member']}", "gsi1sk": f"{item['taken_at']}#{item['id']}",
        "faces": faces,
        "people": sorted({f["person_id"] for f in faces}),
        "searchable": bool(embedding),
        "indexed_at": int(time.time()),
    }
    table().put_item(Item=to_dynamo(record))
    count_month(hid, item["member"], item["taken_at"], item=record)
    set_collections(record, collections_of(record))
    print(json.dumps({"level": "info", "msg": "indexed", "id": item["id"], "faces": len(faces)}))


# ---------------------------------------------------------------------------- collections (Apple's Media Types)
COLLECTIONS = ("videos", "selfies", "live", "portrait", "panoramas", "timelapse", "slomo", "bursts", "screenshots", "raw")
RAW_EXT = (".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2")
PANORAMA_RATIO = 2.4  # wider (or taller) than this is a panorama, for photos archived without Apple's tag


def collections_of(item: dict) -> set[str]:
    """Which collections an item belongs in: Apple's and the photo's own media types (item["tags"]),
    plus what the files show (videos, Live Photos, RAW, very wide photos, PNGs without a camera).
    Hidden and deleted photos are in none (they're out of the library until they come back)."""
    if not str(item.get("gsi1pk") or "TL#").startswith("TL#"):
        return set()
    out = {t for t in item.get("tags") or [] if t in COLLECTIONS}
    kind = item.get("type")
    if kind == "video":
        out.add("videos")
    elif kind == "live":
        out.add("live")
    w, h = float(item.get("width") or 0), float(item.get("height") or 0)
    if kind != "video" and min(w, h) > 0 and max(w, h) / min(w, h) >= PANORAMA_RATIO:
        out.add("panoramas")
    if any(f["key"].lower().endswith(RAW_EXT) for f in item.get("files") or []):
        out.add("raw")
    if (item.get("primary") or "").lower().endswith(".png") and not item.get("camera"):
        out.add("screenshots")
    return out


def coll_key(item: dict, c: str) -> dict:
    return {"pk": f"COLL#{item['household']}#{c}", "sk": f"{item['taken_at']}#{item['id']}"}


def set_collections(item: dict, new: set[str]) -> bool:
    """File the item into exactly these collections (one small row per collection, newest first, and a
    count per account). Returns whether anything changed."""
    old = set(item.get("collections") or [])
    if old == new and "collections" in item:
        return False
    hid, member, t = item["household"], item["member"], table()
    for c in new - old:
        t.put_item(Item={**coll_key(item, c), "item_id": item["id"], "member": member})
        count_collection(hid, member, c, 1)
    for c in old - new:
        t.delete_item(Key=coll_key(item, c))
        count_collection(hid, member, c, -1)
    t.update_item(Key={"pk": f"ITEM#{item['id']}", "sk": "META"}, UpdateExpression="SET collections = :c",
                  ExpressionAttributeValues={":c": sorted(new)})
    item["collections"] = sorted(new)
    return True


def count_collection(hid: str, member: str, c: str, n: int) -> None:
    table().update_item(Key={"pk": f"COLLS#{hid}", "sk": f"{member}#{c}"},
                        UpdateExpression="ADD #c :n", ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": n})


def apply_tags_file(key: str) -> None:
    """<households/hh/member>/meta/apple.tags.json from the archiver: {"items": {item_id: [tags]}}. Adds Apple's
    media types to items already in Keepsake (items not indexed yet get them from their own item file)."""
    parts = key.split("/")
    if len(parts) != 5 or parts[0] != "households" or parts[3] != "meta":
        raise ValueError(f"unexpected tags file {key}")
    hid, member = parts[1], parts[2]
    body = json.loads(client("s3").get_object(Bucket=store.ARCHIVE_BUCKET, Key=key)["Body"].read())
    tags = {i: set(t) for i, t in (body.get("items") or {}).items() if isinstance(t, list)}
    changed = 0
    for group in store.chunks(sorted(tags), 100):
        for item_id, it in store.batch_get_items(group).items():
            if it.get("household") != hid or it.get("member") != member:  # never trust a file's claim about whose it is
                continue
            merged = sorted(set(it.get("tags") or []) | tags[item_id])
            if merged != sorted(it.get("tags") or []):
                table().update_item(Key={"pk": f"ITEM#{item_id}", "sk": "META"}, UpdateExpression="SET tags = :t",
                                    ExpressionAttributeValues={":t": merged})
                it["tags"] = merged
            changed += set_collections(it, collections_of(it))
    print(json.dumps({"level": "info", "msg": "media types", "key": key, "items": len(tags), "changed": changed}))


def count_month(hid: str, member: str, taken_at: str, n: int = 1, item: dict | None = None) -> None:
    """Photos per month per account (one small row per month), for the year rail and the Years / Months views.
    Adding a photo gives the month a cover if it has none yet; removing the cover photo clears it (backfill then
    picks the month's best photo again: see cover_score)."""
    key = {"pk": f"MONTHS#{hid}", "sk": f"{member}#{taken_at[:7]}"}
    if item is not None and n > 0:
        table().update_item(Key=key, UpdateExpression="ADD #c :n SET cover = if_not_exists(cover, :i)",
                            ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": n, ":i": item["id"]})
        return
    table().update_item(Key=key, UpdateExpression="ADD #c :n", ExpressionAttributeNames={"#c": "count"},
                        ExpressionAttributeValues={":n": n})
    if item is not None:
        try:
            table().update_item(Key=key, UpdateExpression="REMOVE cover", ConditionExpression="cover = :i",
                                ExpressionAttributeValues={":i": item["id"]})
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise


def cover_score(item: dict) -> float:
    """How good a photo is as the cover of its month or year: a photo (not a video or screenshot) with people in it,
    taken the right way up for a card, beats the rest."""
    if (item.get("type") == "video" or set(item.get("collections") or []) & {"screenshots", "raw"}):
        return 0
    w, h = float(item.get("width") or 1), float(item.get("height") or 1)
    return 1 + min(len(item.get("people") or []), 3) + (0.5 if 0.6 <= w / h <= 1.8 else 0)


def geo_fields(item: dict) -> dict:
    """Photos with a location go into the map index (gsi3); others stay out of it (sparse index)."""
    gps = item.get("gps")
    if not gps or gps.get("lat") is None or gps.get("lon") is None:
        return {}
    return {"lat": gps["lat"], "lon": gps["lon"], "gsi3pk": f"GEO#{item['household']}", "gsi3sk": f"{item['taken_at']}#{item['id']}"}


def refresh_item(existing: dict, item: dict) -> None:
    """Item seen before (e.g. a recent photo that has now been archived, or a re-run that made a video
    preview): update files and flags, keep the faces and scene vector already indexed.
    A photo erased from Recently Deleted stays erased (its row is kept as a marker for exactly this)."""
    if str(existing.get("gsi1pk", "")).startswith("ERASED#"):
        print(json.dumps({"level": "info", "msg": "erased: not re-adding", "id": item["id"]}))
        return
    fields = {k: item[k] for k in ("files", "primary", "preview", "thumb", "video", "duration", "width", "height", "gps", "camera")
              if item.get(k) is not None}
    if item.get("tags"):
        fields["tags"] = sorted(set(existing.get("tags") or []) | set(item["tags"]))
    fields["archived"] = bool(existing.get("archived", True)) or bool(item.get("archived", True))
    fields.update(geo_fields(item))
    names = {f"#{k}": k for k in fields}
    table().update_item(Key={"pk": f"ITEM#{item['id']}", "sk": "META"},
                        UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in fields),
                        ExpressionAttributeNames=names, ExpressionAttributeValues=to_dynamo({f":{k}": v for k, v in fields.items()}))
    set_collections({**existing, **fields}, collections_of({**existing, **fields}))
    print(json.dumps({"level": "info", "msg": "refreshed", "id": item["id"], "archived": fields["archived"]}))


def match_person(hid: str, embedding: list[float]) -> str:
    """Person (in this household) of the most similar known faces, or a new unnamed person."""
    matches = [(k, sim) for k, sim in store.query_vectors(embedding, 10, store.household_filter(hid), index=store.FACES_INDEX)
               if sim >= FACE_MATCH_THRESHOLD]
    if matches:
        known = _face_people([k for k, _ in matches])
        votes: dict[str, float] = {}
        for k, sim in matches:
            pid = known.get(k)
            if pid:
                votes[pid] = votes.get(pid, 0.0) + sim
        if votes:
            return max(votes, key=votes.get)
    pid = uuid.uuid4().hex[:12]
    table().put_item(
        Item={"pk": f"PERSON#{pid}", "sk": "META", "gsi2pk": f"PEOPLE#{hid}", "gsi2sk": pid, "id": pid, "household": hid,
              "name": "", "aliases": [], "me_for": [], "hidden": False, "face_count": 0, "created": int(time.time())},
        ConditionExpression="attribute_not_exists(pk)",
    )
    return pid


def _face_people(face_ids: list[str]) -> dict[str, str]:
    """face_id -> person_id, following merges (a merged person points to its new id)."""
    import boto3

    ddb = boto3.resource("dynamodb", region_name=store.REGION)
    out: dict[str, str] = {}
    for group in store.chunks(face_ids, 100):
        r = ddb.batch_get_item(RequestItems={store.TABLE: {"Keys": [{"pk": f"FACE#{i}", "sk": "META"} for i in group]}})
        for it in r["Responses"].get(store.TABLE, []):
            out[it["face_id"]] = it["person_id"]
    for fid, pid in list(out.items()):
        p = store.get_person(pid)
        if p and p.get("merged_into"):
            out[fid] = p["merged_into"]
    return out


def save_face(item: dict, face: dict) -> None:
    pid, fid = face["person_id"], face["face_id"]
    t = table()
    t.put_item(Item=to_dynamo({"pk": f"FACE#{fid}", "sk": "META", **face, "item_id": item["id"], "taken_at": item["taken_at"]}))
    t.put_item(Item=to_dynamo({"pk": f"PERSON#{pid}", "sk": f"FACE#{fid}", "item_id": item["id"]}))
    t.put_item(Item={"pk": f"PERSON#{pid}", "sk": f"ITEM#{item['taken_at']}#{item['id']}", "item_id": item["id"]})
    t.update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="ADD face_count :one",
                  ExpressionAttributeValues={":one": 1})
    # keep the largest, clearest face as the person's cover photo
    score = to_dynamo(round(face["box"]["width"] * face["box"]["height"] * face["confidence"], 4))
    try:
        t.update_item(
            Key={"pk": f"PERSON#{pid}", "sk": "META"},
            UpdateExpression="SET cover = :c, cover_score = :s",
            ConditionExpression="attribute_not_exists(cover_score) OR cover_score < :s",
            ExpressionAttributeValues={":c": to_dynamo({"item_id": item["id"], "thumb": item["thumb"], "box": face["box"]}), ":s": score},
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
