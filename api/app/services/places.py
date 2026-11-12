"""Where a photo lives: the first part of its timeline key (gsi1pk).

    TL      the library (timeline, search, albums, map, memories, media types)
    HIDDEN  Albums -> Hidden
    TRASH   Recently Deleted (with trashed_at); erased after TRASH_DAYS by purge.py
    ERASED  gone for good; a small marker so the archiver's item file never brings it back

Moving a photo keeps its album, favourite and people links, and updates the month and media type counts.
"""
from __future__ import annotations

import os
import time
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import store
from indexing.collections import collections_of, set_collections
from indexing.geo import geo_fields
from indexing.months import count_month

LIBRARY, HIDDEN, TRASH, ERASED = "TL", "HIDDEN", "TRASH", "ERASED"
NAMES = {LIBRARY: "library", HIDDEN: "hidden", TRASH: "deleted"}  # as the app calls them
TRASH_DAYS = int(os.environ.get("TRASH_DAYS", "30"))
PAGE = 60


def place(item: dict) -> str:
    return str(item.get("gsi1pk") or f"{LIBRARY}#").split("#", 1)[0]


def visible(item: dict) -> bool:
    """In the library. Lists skip everything else."""
    return place(item) == LIBRARY


def key(place_: str, household: str, account: str) -> str:
    return f"{place_}#{household}#{account}"


def move(item: dict, to: str) -> bool:
    """Move a photo to another place. False if it's already there, erased, or moved by someone else meanwhile."""
    was = place(item)
    if was in (to, ERASED):
        return False
    hid, member = item["household"], item["member"]
    sets: dict[str, Any] = {"gsi1pk": key(to, hid, member)}
    removes = []
    if to == LIBRARY:
        sets.update(geo_fields(item))  # back on the map
    else:
        removes += ["gsi3pk", "gsi3sk"]
    if to == TRASH:
        sets["trashed_at"] = int(time.time())
    else:
        removes.append("trashed_at")
    if to in (LIBRARY, HIDDEN):
        sets["hidden"] = to == HIDDEN
    expr = "SET " + ", ".join(f"#{k} = :{k}" for k in sets) + (" REMOVE " + ", ".join(f"#{k}" for k in removes) if removes else "")
    try:
        store.table().update_item(
            Key={"pk": f"ITEM#{item['id']}", "sk": "META"}, UpdateExpression=expr, ConditionExpression="#gsi1pk = :was",
            ExpressionAttributeNames={f"#{k}": k for k in [*sets, *removes]},
            ExpressionAttributeValues=store.to_dynamo({**{f":{k}": v for k, v in sets.items()},
                                                       ":was": item.get("gsi1pk") or key(LIBRARY, hid, member)}))
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    item.update(sets)
    for k in removes:
        item.pop(k, None)
    if LIBRARY in (was, to):
        count_month(hid, member, item["taken_at"], -1 if was == LIBRARY else 1, item=item)
    set_collections(item, collections_of(item))
    return True


def page(household: str, accounts: list[str], place_: str = LIBRARY, *, before: str | None = None,
         after: str | None = None, limit: int = PAGE) -> tuple[list[dict], bool]:
    """One page of photos in a place across these accounts, newest first: older than `before`, or (with `after`)
    the next newer ones. Returns (items, maybe_more)."""
    found: list[dict] = []
    more = False
    for aid in accounts:
        cond = Key("gsi1pk").eq(key(place_, household, aid))
        cond &= Key("gsi1sk").gt(after) if after else Key("gsi1sk").lt(before or "9999")
        r = store.table().query(IndexName="gsi1", KeyConditionExpression=cond, ScanIndexForward=bool(after), Limit=limit)
        found += [store.from_dynamo(i) for i in r["Items"]]
        more = more or "LastEvaluatedKey" in r
    found.sort(key=lambda i: i["gsi1sk"], reverse=not after)
    items = found[:limit]
    return (items[::-1] if after else items), more or len(found) > limit


def between(household: str, accounts: list[str], lo: str, hi: str, *, limit: int, per_account: int | None = None) -> list[dict]:
    """Library photos taken between lo and hi (timeline keys), newest first, up to `limit` in all."""
    out: list[dict] = []
    for aid in accounts:
        kw: dict[str, Any] = {"IndexName": "gsi1", "ScanIndexForward": False,
                              "KeyConditionExpression": Key("gsi1pk").eq(key(LIBRARY, household, aid)) & Key("gsi1sk").between(lo, hi)}
        if per_account:
            kw["Limit"] = per_account
        taken = 0
        while len(out) < limit:
            r = store.table().query(**kw)
            out += [store.from_dynamo(i) for i in r["Items"]]
            taken += len(r["Items"])
            if "LastEvaluatedKey" not in r or (per_account and taken >= per_account):
                break
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    out.sort(key=lambda i: i["gsi1sk"], reverse=True)
    return out[:limit]


def count(household: str, accounts: list[str], place_: str) -> int:
    return sum(store.table().query(IndexName="gsi1", Select="COUNT",
                                   KeyConditionExpression=Key("gsi1pk").eq(key(place_, household, aid)))["Count"]
               for aid in accounts)


def days_left(item: dict) -> int:
    return max(0, TRASH_DAYS - (int(time.time()) - int(item.get("trashed_at", 0))) // 86400)
