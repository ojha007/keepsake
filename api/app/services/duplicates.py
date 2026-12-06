"""Possible duplicates: photos that look all but identical (burst shots, a photo saved twice, a re-shared copy).

Uses the scene vectors search already has (jina-clip, one per photo), so it costs nothing to index. The background
job reads the household's vectors, compares every photo with every other (19,000 photos: about 5 s), links pairs at
least SAME_MIN alike, and saves the resulting groups. Measured on a real library: pairs at 0.97+ were taken within two
minutes of each other 94% of the time and were the same kind of file 95% of the time, i.e. bursts and copies; at
0.95 more were merely similar scenes. 2,738 groups, 6,473 extra copies.

Nothing is deleted here: the Duplicates page shows each group with a suggested photo to keep, and the person decides
(delete or hide the others, or "Not duplicates", which is remembered).
"""
from __future__ import annotations

import hashlib
import json

from boto3.dynamodb.conditions import Key

import store
from services import places

SAME_MIN = 0.97
BLOCK = 1000           # rows compared at once (1,000 x 20,000 floats = 80 MB)
PER_ROW = 150          # groups per saved DynamoDB row (rows stay well under 400 KB)
MAX_GROUP = 40         # a longer chain is a burst of many shots; show the first 40
STALE = 86400


def group_key(ids: list[str]) -> str:
    return hashlib.sha1("|".join(sorted(ids)).encode()).hexdigest()[:20]


def dismissed(hh: str) -> set[str]:
    return {r["sk"] for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"DUPOK#{hh}"), ProjectionExpression="sk")}


def dismiss(hh: str, key: str, email: str) -> None:
    store.table().put_item(Item={"pk": f"DUPOK#{hh}", "sk": key, "by": email, "at": store.now()})


def find_groups(keys: list[str], m) -> list[list[str]]:
    """Groups (2+) of keys whose vectors (rows of m, unit length) are SAME_MIN alike, linked in chains."""
    import numpy as np

    parent = list(range(len(keys)))

    def root(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(0, len(keys), BLOCK):
        sims = m[i:i + BLOCK] @ m.T
        rows, cols = np.nonzero(sims >= SAME_MIN)
        for a, b in zip((rows + i).tolist(), cols.tolist(), strict=True):
            if a < b:
                parent[root(a)] = root(b)
    groups: dict[int, list[str]] = {}
    for x in range(len(keys)):
        groups.setdefault(root(x), []).append(keys[x])
    return [g for g in groups.values() if len(g) > 1]


def compute(job: dict) -> dict:
    """Background job: find the household's groups of near-identical photos and save them."""
    import numpy as np

    hh = job["household"]
    keys, parts = [], []
    for page in store.household_vector_pages(hh):
        if page:
            keys += [k for k, _, _ in page]
            parts.append(np.array([v for _, v, _ in page], dtype=np.float32))
    if not keys:
        groups = []
    else:
        m = np.concatenate(parts)
        m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-12
        groups = find_groups(keys, m)
    # Only photos still in the library, newest group first; skip groups someone said aren't duplicates.
    items = store.batch_get_items(sorted({k for g in groups for k in g}))
    no = dismissed(hh)
    out = []
    for g in groups:
        g = sorted((k for k in g if k in items and places.place(items[k]) == places.LIBRARY),
                   key=lambda k: items[k]["taken_at"])
        g = g[:MAX_GROUP]
        if len(g) > 1 and group_key(g) not in no:
            out.append(g)
    out.sort(key=lambda g: items[g[0]]["taken_at"], reverse=True)
    _save(hh, out)
    extra = sum(len(g) - 1 for g in out)
    print(json.dumps({"level": "info", "msg": "duplicates", "household": hh, "photos": len(keys), "groups": len(out),
                      "extra": extra}))
    return {"photos": len(keys), "groups": len(out), "extra": extra}


def _save(hh: str, groups: list[list[str]]) -> None:
    t = store.table()
    old = store.query_all(KeyConditionExpression=Key("pk").eq(f"DUPS#{hh}"), ProjectionExpression="pk, sk")
    pages = [groups[i:i + PER_ROW] for i in range(0, len(groups), PER_ROW)]
    with t.batch_writer() as bw:
        for n, page in enumerate(pages):
            bw.put_item(Item={"pk": f"DUPS#{hh}", "sk": f"PAGE#{n:04d}", "groups": page})
        for r in old:
            if r["sk"].startswith("PAGE#") and int(r["sk"][5:]) >= len(pages):
                bw.delete_item(Key={"pk": r["pk"], "sk": r["sk"]})
    t.put_item(Item={"pk": f"DUPS#{hh}", "sk": "INFO", "computed": store.now(), "groups": len(groups),
                     "extra": sum(len(g) - 1 for g in groups)})


def info(hh: str) -> dict | None:
    row = store.get(f"DUPS#{hh}", "INFO")
    return store.from_dynamo(row) if row else None


def saved_groups(hh: str) -> list[list[str]]:
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"DUPS#{hh}") & Key("sk").begins_with("PAGE#"))
    return [list(g) for r in sorted(rows, key=lambda r: r["sk"]) for g in r.get("groups", [])]


def needs_refresh(hh: str, row: dict | None) -> bool:
    if row and store.now() - int(row.get("computed", 0)) < STALE:
        return False
    return store.claim_once(f"DUPS#{hh}", "QUEUED", 3600)


def best(cards: list[dict]) -> str:
    """The photo to suggest keeping: a favourite, else the most pixels, else the first taken."""
    return max(cards, key=lambda c: (bool(c.get("fav")), (c.get("w") or 0) * (c.get("h") or 0), -cards.index(c)))["id"]
