"""SQS-triggered indexer: one message per uploaded <member>/items/<id>.item.json (or meta/apple.tags.json).
The work is in the indexing/ package (its __init__ lists what each module does)."""
from __future__ import annotations

import json
import urllib.parse

from indexing.collections import coll_key, collections_of, set_collections  # noqa: F401 - used by jobs and tests
from indexing.faces import match_person  # noqa: F401
from indexing.geo import geo_fields  # noqa: F401
from indexing.items import index_item_key, refresh_item  # noqa: F401
from indexing.months import count_month, cover_score  # noqa: F401


def handler(event, _context):
    failures = []
    for record in event.get("Records", []):
        try:
            for key in keys_in(record):
                index_item_key(key)
        except Exception as e:  # noqa: BLE001 - the message goes back to the queue (and on to the DLQ)
            print(json.dumps({"level": "error", "msg": str(e), "message_id": record.get("messageId")}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def keys_in(record) -> list[str]:
    """The S3 keys an SQS message is about: an S3 notification, or {"item_key": ...} to re-index one by hand."""
    body = json.loads(record["body"])
    if body.get("Event") == "s3:TestEvent":
        return []
    if "item_key" in body:
        return [body["item_key"]]
    return [urllib.parse.unquote_plus(r["s3"]["object"]["key"]) for r in body.get("Records", [])]
