"""Apple's media types of items already in Keepsake, from the archiver's apple.tags.json."""
from __future__ import annotations

import json

import store
from indexing.collections import collections_of, set_collections


def apply_tags_file(key: str) -> None:
    """<households/hh/member>/meta/apple.tags.json from the archiver: {"items": {item_id: [tags]}}. Adds Apple's
    media types to items already in Keepsake (items not indexed yet get them from their own item file)."""
    parts = key.split("/")
    if len(parts) != 5 or parts[0] != "households" or parts[3] != "meta":
        raise ValueError(f"unexpected tags file {key}")
    hid, member = parts[1], parts[2]
    body = json.loads(store.client("s3").get_object(Bucket=store.ARCHIVE_BUCKET, Key=key)["Body"].read())
    tags = {i: set(t) for i, t in (body.get("items") or {}).items() if isinstance(t, list)}
    changed = 0
    for group in store.chunks(sorted(tags), 100):
        for item_id, it in store.batch_get_items(group).items():
            if it.get("household") != hid or it.get("member") != member:  # never trust a file's claim about whose it is
                continue
            merged = sorted(set(it.get("tags") or []) | tags[item_id])
            if merged != sorted(it.get("tags") or []):
                store.table().update_item(Key={"pk": f"ITEM#{item_id}", "sk": "META"}, UpdateExpression="SET tags = :t",
                                    ExpressionAttributeValues={":t": merged})
                it["tags"] = merged
            changed += set_collections(it, collections_of(it))
    print(json.dumps({"level": "info", "msg": "media types", "key": key, "items": len(tags), "changed": changed}))
