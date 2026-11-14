"""Bring items indexed by an older version up to date (./keepsake backfill, after a deploy)."""
from __future__ import annotations

import json
import time

from boto3.dynamodb.conditions import Key

import store
from indexing.collections import collections_of, name_places, set_collections
from indexing.geo import geo_fields
from indexing.months import cover_score
from indexing.placenames import place_keys
from services import places, tasks, trips
from services.dates import fix_dates

BUDGET = 240         # seconds: started by ./keepsake backfill, in the API function (5 minutes at most)
WORKER_BUDGET = 780  # seconds: carrying on in the worker (15 minutes at most)


def _recount(pk: str, account: str, counts: dict[str, int], covers: dict[str, str] | None = None) -> None:
    """Replace one account's counter rows (<account>#<key> under pk) with these counts (and covers)."""
    old = store.query_all(KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with(f"{account}#"))
    with store.table().batch_writer() as w:
        for r in old:
            if r["sk"].rpartition("#")[2] not in counts:
                w.delete_item(Key={"pk": pk, "sk": r["sk"]})
        for k, n in counts.items():
            w.put_item(Item={"pk": pk, "sk": f"{account}#{k}", "count": n,
                             **({"cover": covers[k]} if covers and k in covers else {})})


def _carry_on(updated: int) -> dict:
    tasks.enqueue("backfill", budget=WORKER_BUDGET)
    print(json.dumps({"level": "info", "msg": "backfill continues in the background", "updated": updated}))
    return {"updated": updated, "continues": True}


def backfill(job: dict | None = None) -> dict:
    """Bring items indexed by an older version up to date: dates, map index fields, collections (Videos, Panoramas, ...),
    and the per-month and per-collection counts (recounted from scratch, so they also repair any drift).

    Fixing dates can take a while in a big library: when this run's time is nearly up, it queues itself to carry on
    (the worker gets 15 minutes a go) and the counts are redone once every date is right."""
    deadline = time.monotonic() + float((job or {}).get("budget", BUDGET))
    updated = 0
    accounts = store.all_accounts()
    for acc in accounts:
        n, finished = fix_dates(acc["household"], acc["id"], deadline)
        updated += n
        if not finished:
            return _carry_on(updated)
    for acc in accounts:
        hid, aid = acc["household"], acc["id"]
        rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(places.key(places.LIBRARY, hid, aid)))
        months: dict[str, int] = {}
        best: dict[str, tuple[float, str]] = {}  # month -> (score, item id): the month's cover
        colls: dict[str, int] = {}
        names: dict[str, str] = {}  # place collection -> its name
        for it in rows:
            if time.monotonic() > deadline:  # out of time: carry on in the worker (photos done so far are skipped quickly)
                return _carry_on(updated)
            month = it["taken_at"][:7]
            months[month] = months.get(month, 0) + 1
            score = (cover_score(it), it["id"])
            if month not in best or score > best[month]:
                best[month] = score
            geo = geo_fields(it) if it.get("gps") and ("gsi3pk" not in it or "place" not in it) else {}
            if geo:  # first, so the photo is also filed under its place
                store.set_fields(it["pk"], "META", **geo)
                it.update(geo)
                updated += 1
            updated += set_collections(it, collections_of(it))
            for c in it.get("collections") or []:
                colls[c] = colls.get(c, 0) + 1
            names.update(place_keys(it.get("place")))
        _recount(f"MONTHS#{hid}", aid, months, {m: i for m, (_, i) in best.items()})
        _recount(f"COLLS#{hid}", aid, colls)
        name_places(hid, names)
    trips.update_trips()  # places may be new: work trips out again
    print(json.dumps({"level": "info", "msg": "backfill done", "updated": updated}))
    return {"updated": updated}
