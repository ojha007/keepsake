"""Album clean-up that's too slow for a web request."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

import store


def clear_album(job: dict) -> dict:
    """Remove a deleted album's photo links (the album itself is gone already)."""
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{job['album']}"))
    with store.table().batch_writer() as bw:
        for r in rows:
            bw.delete_item(Key={"pk": r["pk"], "sk": r["sk"]})
    return {"removed": len(rows)}
