"""People who might be the same person: face groups that look alike, for the People page to ask about.

Face grouping (indexing/faces.py) only puts a face with a person when it's very like that person's known faces, so
one person can end up in several groups: a child at two ages, glasses or not, an unusual angle. This job compares
every group with 2+ faces against every other, by the average of up to SAMPLE of its faces (ArcFace vectors), and
keeps the pairs at least SUGGEST_MIN alike.

Measured on a real family library (2,035 groups): different named people were 0.04-0.15 alike, a group that was
plainly a split-off part of a named person 0.55, and 196 pairs reached 0.45, mostly two groups of the same relative
or friend. Every suggestion is a question ("Same person?"), so a wrong one costs a tap; "Not the same" is remembered.

Runs in the background (worker) when the People page asks and the last answer is a day old; nothing runs otherwise.
"""
from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor

from boto3.dynamodb.conditions import Key

import store

SUGGEST_MIN = 0.45
SAMPLE = 30
MIN_FACES = 2
MAX_SAVED = 300
STALE = 86400


def _key(hh: str) -> dict:
    return {"pk": f"FACESUGG#{hh}", "sk": "LIST"}


def pair_id(a: str, b: str) -> str:
    return "#".join(sorted((a, b)))


def dismissed(hh: str) -> set[str]:
    return {r["sk"] for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"NOTSAME#{hh}"), ProjectionExpression="sk")}


def dismiss(hh: str, a: str, b: str, email: str) -> None:
    store.table().put_item(Item={"pk": f"NOTSAME#{hh}", "sk": pair_id(a, b), "by": email, "at": store.now()})


def _sample(pid: str) -> list[str]:
    rows = store.table().query(KeyConditionExpression=Key("pk").eq(f"PERSON#{pid}") & Key("sk").begins_with("FACE#"),
                               ProjectionExpression="sk", Limit=400)["Items"]
    keys = [r["sk"][5:] for r in rows]
    return random.Random(pid).sample(keys, min(SAMPLE, len(keys)))


def compute(job: dict) -> dict:
    """Background job: work out the household's suggestions and save them."""
    import numpy as np

    hh = job["household"]
    people = [p for p in store.list_people(hh)
              if not p.get("merged_into") and not p.get("hidden") and int(p.get("face_count", 0)) >= MIN_FACES]
    with ThreadPoolExecutor(8) as pool:
        samples = dict(zip([p["id"] for p in people], pool.map(_sample, [p["id"] for p in people]), strict=True))
    vecs = store.get_vectors([f for fs in samples.values() for f in fs], index=store.FACES_INDEX)
    ids, rows = [], []
    for p in people:
        m = np.array([vecs[f] for f in samples[p["id"]] if f in vecs], dtype=np.float32)
        if not len(m):
            continue
        m /= np.linalg.norm(m, axis=1, keepdims=True)
        c = m.mean(0)
        ids.append(p)
        rows.append(c / (np.linalg.norm(c) or 1.0))
    pairs = []
    if len(rows) > 1:
        sims = np.stack(rows) @ np.stack(rows).T
        a_idx, b_idx = np.nonzero(np.triu(sims, 1) >= SUGGEST_MIN)
        no = dismissed(hh)
        for a, b in zip(a_idx.tolist(), b_idx.tolist(), strict=True):
            pa, pb = ids[a], ids[b]
            if pair_id(pa["id"], pb["id"]) in no:
                continue
            into, frm = direction(pa, pb)
            pairs.append([frm["id"], into["id"], round(float(sims[a, b]), 3)])
    pairs.sort(key=lambda x: -x[2])
    store.table().put_item(Item=store.to_dynamo({**_key(hh), "pairs": pairs[:MAX_SAVED], "computed": store.now(),
                                                 "groups": len(ids)}))
    print(json.dumps({"level": "info", "msg": "same-person suggestions", "household": hh, "groups": len(ids),
                      "pairs": len(pairs)}))
    return {"groups": len(ids), "pairs": len(pairs)}


def direction(a: dict, b: dict) -> tuple[dict, dict]:
    """(into, from): into the named one, or the one with more faces."""
    def rank(p: dict) -> tuple:
        return (bool(p.get("name")), int(p.get("face_count", 0)))
    return (a, b) if rank(a) >= rank(b) else (b, a)


def saved(hh: str) -> dict | None:
    row = store.table().get_item(Key=_key(hh)).get("Item")
    return store.from_dynamo(row) if row else None


def needs_refresh(hh: str, row: dict | None) -> bool:
    """Ask the worker for fresh suggestions at most once an hour, and only when the last ones are a day old."""
    if row and store.now() - int(row.get("computed", 0)) < STALE:
        return False
    return store.claim_once(f"FACESUGG#{hh}", "QUEUED", 3600)
