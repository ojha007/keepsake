"""S3 Vectors: scene vectors (search) and face vectors (people)."""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import store
from store.rows import chunks
from store.settings import VECTOR_BUCKET, VECTOR_INDEX


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def get_vectors(keys: list[str]) -> dict[str, list[float]]:
    """Up to 100 keys per request, several requests at once (a search over 1,000 photos of two people made 11 in a
    row, about 4 s)."""
    client = store.client("s3vectors")

    def fetch(group: list[str]) -> list[dict]:
        r = client.get_vectors(vectorBucketName=VECTOR_BUCKET, indexName=VECTOR_INDEX, keys=group,
                               returnData=True, returnMetadata=False)
        return r.get("vectors", [])

    groups = list(chunks(keys, 100))
    if len(groups) <= 1:
        results = [fetch(g) for g in groups]
    else:
        with ThreadPoolExecutor(max_workers=min(8, len(groups))) as pool:
            results = list(pool.map(fetch, groups))
    return {v["key"]: v["data"]["float32"] for vs in results for v in vs}


def query_vectors(vec: list[float], top_k: int, flt: dict | None, index: str = VECTOR_INDEX) -> list[tuple[str, float]]:
    """Returns (key, cosine similarity), most similar first."""
    kw: dict[str, Any] = dict(
        vectorBucketName=VECTOR_BUCKET, indexName=index, topK=top_k,
        queryVector={"float32": vec}, returnDistance=True, returnMetadata=False,
    )
    if flt:
        kw["filter"] = flt
    r = store.client("s3vectors").query_vectors(**kw)
    return [(v["key"], 1.0 - float(v.get("distance", 0.0))) for v in r.get("vectors", [])]


def household_filter(hid: str, *clauses: dict) -> dict:
    """S3 Vectors filter that always restricts to one household."""
    parts = [{"household": {"$eq": hid}}, *clauses]
    return parts[0] if len(parts) == 1 else {"$and": parts}
