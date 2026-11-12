"""Photos per month per account (one small row per month), for the year rail and the Years / Months views,
and the photo each month is shown by."""
from __future__ import annotations

from botocore.exceptions import ClientError

import store



def count_month(hid: str, member: str, taken_at: str, n: int = 1, item: dict | None = None) -> None:
    """Photos per month per account (one small row per month), for the year rail and the Years / Months views.
    Adding a photo gives the month a cover if it has none yet; removing the cover photo clears it (backfill then
    picks the month's best photo again: see cover_score)."""
    key = {"pk": f"MONTHS#{hid}", "sk": f"{member}#{taken_at[:7]}"}
    if item is not None and n > 0:
        store.table().update_item(Key=key, UpdateExpression="ADD #c :n SET cover = if_not_exists(cover, :i)",
                            ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": n, ":i": item["id"]})
        return
    store.table().update_item(Key=key, UpdateExpression="ADD #c :n", ExpressionAttributeNames={"#c": "count"},
                        ExpressionAttributeValues={":n": n})
    if item is not None:
        try:
            store.table().update_item(Key=key, UpdateExpression="REMOVE cover", ConditionExpression="cover = :i",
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
