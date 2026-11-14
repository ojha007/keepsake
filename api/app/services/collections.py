"""Media types (like Apple's Photos): which collections exist and their rows. The indexer files photos into them."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

import store

NAMES = {"videos": "Videos", "selfies": "Selfies", "live": "Live Photos", "portrait": "Portraits",
         "panoramas": "Panoramas", "timelapse": "Time-lapse", "slomo": "Slo-mo", "bursts": "Bursts",
         "screenshots": "Screenshots", "raw": "RAW"}


def counts(household: str, accounts: set[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"COLLS#{household}")):
        member, _, c = r["sk"].rpartition("#")
        if member in accounts and c in NAMES:
            out[c] = out.get(c, 0) + max(0, int(r.get("count", 0)))
    return out


def place_counts(household: str, accounts: set[str]) -> dict[str, int]:
    """Photos per place collection ("in:np", "in:np:pokhara") for these accounts."""
    out: dict[str, int] = {}
    for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"COLLS#{household}")):
        member, _, c = r["sk"].partition("#")
        if member in accounts and c.startswith("in:"):
            out[c] = out.get(c, 0) + max(0, int(r.get("count", 0)))
    return out


def rows(household: str, c: str, accounts: set[str], before: str, want: int) -> list[dict]:
    """Up to `want` rows of a collection older than `before`, for these accounts, newest first."""
    out: list[dict] = []
    kw = {"KeyConditionExpression": Key("pk").eq(f"COLL#{household}#{c}") & Key("sk").lt(before),
          "ScanIndexForward": False, "Limit": max(want, 50)}
    while len(out) < want:
        r = store.table().query(**kw)
        out += [i for i in r["Items"] if i.get("member") in accounts]
        if "LastEvaluatedKey" not in r:
            break
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    return out[:want]


def of_item(item: dict) -> list[dict]:
    return [{"id": c, "name": n} for c, n in NAMES.items() if c in (item.get("collections") or [])]
