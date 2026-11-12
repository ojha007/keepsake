"""Bring items indexed by an older version up to date (./keepsake backfill, after a deploy)."""
from __future__ import annotations

import json

from boto3.dynamodb.conditions import Key

import store
from indexing.collections import collections_of, set_collections
from indexing.geo import geo_fields
from indexing.months import cover_score
from services import places
from services.dates import fix_dates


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


def backfill(_job: dict | None = None) -> dict:
    """Bring items indexed by an older version up to date: dates, map index fields, collections (Videos, Panoramas, ...),
    and the per-month and per-collection counts (recounted from scratch, so they also repair any drift)."""
    updated = 0
    for acc in store.all_accounts():
        hid, aid = acc["household"], acc["id"]
        updated += fix_dates(hid, aid)
        rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(places.key(places.LIBRARY, hid, aid)))
        months: dict[str, int] = {}
        best: dict[str, tuple[float, str]] = {}  # month -> (score, item id): the month's cover
        colls: dict[str, int] = {}
        for it in rows:
            month = it["taken_at"][:7]
            months[month] = months.get(month, 0) + 1
            score = (cover_score(it), it["id"])
            if month not in best or score > best[month]:
                best[month] = score
            updated += set_collections(it, collections_of(it))
            for c in it.get("collections") or []:
                colls[c] = colls.get(c, 0) + 1
            geo = geo_fields(it) if it.get("gps") and "gsi3pk" not in it else {}
            if geo:
                store.set_fields(it["pk"], "META", **geo)
                updated += 1
        _recount(f"MONTHS#{hid}", aid, months, {m: i for m, (_, i) in best.items()})
        _recount(f"COLLS#{hid}", aid, colls)
    print(json.dumps({"level": "info", "msg": "backfill done", "updated": updated}))
    return {"updated": updated}
