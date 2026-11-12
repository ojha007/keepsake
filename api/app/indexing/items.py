"""Indexing an item file (<member>/items/<id>.item.json from the archiver). The archiver already ran the open-source
models, so the file carries the scene vector and the faces; this only stores and groups them (no paid AI services).
Safe to re-run: an item seen before is refreshed, not indexed again."""
from __future__ import annotations

import json
import time

import store
from indexing.collections import collections_of, set_collections
from indexing.faces import add_faces
from indexing.geo import geo_fields
from indexing.months import count_month
from indexing.tags import apply_tags_file

REFRESHED_FIELDS = ("files", "primary", "preview", "thumb", "video", "duration", "width", "height", "gps", "camera")


def index_item_key(key: str) -> None:
    if key.endswith(".tags.json"):
        apply_tags_file(key)
        return
    item = json.loads(store.client("s3").get_object(Bucket=store.ARCHIVE_BUCKET, Key=key)["Body"].read())
    existing = store.get_item(item["id"])
    if existing and existing.get("indexed_at"):
        refresh_item(existing, item)
    else:
        index_new(key, item)


def index_new(key: str, item: dict) -> None:
    hid = item["household"]
    if not key.startswith(f"households/{hid}/{item['member']}/"):  # never trust a file's claim about whose it is
        raise ValueError(f"item {item.get('id')} household/account doesn't match its location {key}")
    embedding = item.pop("embedding", None)
    raw_faces = item.pop("faces", None) or []
    if embedding:
        _put_scene_vector(item, embedding)
    faces = add_faces(item, raw_faces)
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
    store.table().put_item(Item=store.to_dynamo(record))
    count_month(hid, item["member"], item["taken_at"], item=record)
    set_collections(record, collections_of(record))
    print(json.dumps({"level": "info", "msg": "indexed", "id": item["id"], "faces": len(faces)}))


def _put_scene_vector(item: dict, embedding: list[float]) -> None:
    """For search: the vector, filterable by household, account, year and type."""
    store.client("s3vectors").put_vectors(
        vectorBucketName=store.VECTOR_BUCKET, indexName=store.VECTOR_INDEX,
        vectors=[{"key": item["id"], "data": {"float32": embedding},
                  "metadata": {"household": item["household"], "member": item["member"],
                               "year": int(item["taken_at"][:4]), "type": item["type"]}}],
    )


def refresh_item(existing: dict, item: dict) -> None:
    """Item seen before (e.g. a recent photo that has now been archived, or a re-run that made a video
    preview): update files and flags, keep the faces and scene vector already indexed.
    A photo erased from Recently Deleted stays erased (its row is kept as a marker for exactly this)."""
    if str(existing.get("gsi1pk", "")).startswith("ERASED#"):
        print(json.dumps({"level": "info", "msg": "erased: not re-adding", "id": item["id"]}))
        return
    fields = {k: item[k] for k in REFRESHED_FIELDS if item.get(k) is not None}
    if item.get("tags"):
        fields["tags"] = sorted(set(existing.get("tags") or []) | set(item["tags"]))
    fields["archived"] = bool(existing.get("archived", True)) or bool(item.get("archived", True))
    fields.update(geo_fields(item))
    store.set_fields(f"ITEM#{item['id']}", "META", **fields)
    set_collections({**existing, **fields}, collections_of({**existing, **fields}))
    print(json.dumps({"level": "info", "msg": "refreshed", "id": item["id"], "archived": fields["archived"]}))
