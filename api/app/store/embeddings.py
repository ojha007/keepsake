"""Text embeddings for search: the same open-source model the archiver used for the photos (jina-clip-v1's text side).

Loading the model is the slow part of a search (it used to take 45-120 s on a cold Lambda, past API Gateway's 30 s
limit, so the first search after a quiet spell came back empty). So:

  - the model is int8-quantized when the image is built (`fetch_models.py text`): 4x smaller, loads in a fraction
    of the time, and ranks photos almost exactly like the full model (cosine 0.98-0.99 between the two);
  - it lives in its own small Lambda (`embedder.py`, EMBED_FUNCTION) that a schedule keeps warm, so the web API
    doesn't carry it and doesn't need 3 GB of memory;
  - each search's vector is cached in DynamoDB (`QVEC#...`, by a hash, never the words), so a repeated search
    doesn't need the model at all.

Without EMBED_FUNCTION (tests, `make dev-live`) the model runs in-process.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import struct

from store.settings import EMBED_MODEL, MODELS_DIR

EMBED_FUNCTION = os.environ.get("EMBED_FUNCTION", "")
QUANTIZED_DIR = f"{MODELS_DIR}/text-int8"  # written by fetch_models.py
CACHE_DAYS = 180
_text_model = None


def load():
    """The text model, loaded once per Lambda instance."""
    global _text_model
    if _text_model is None:
        from fastembed import TextEmbedding

        if os.path.isdir(QUANTIZED_DIR):
            # fastembed still wants a cache folder it can create; Lambda's /opt is read-only, /tmp isn't
            _text_model = TextEmbedding(EMBED_MODEL, cache_dir="/tmp/fastembed", local_files_only=True,
                                        specific_model_path=QUANTIZED_DIR)
        else:
            _text_model = TextEmbedding(EMBED_MODEL, cache_dir=f"{MODELS_DIR}/fastembed", local_files_only=True)
    return _text_model


def clean(text: str) -> str:
    return " ".join(text.split())[:300]


def embed_local(text: str) -> list[float]:
    vec = next(iter(load().embed([clean(text)])))
    norm = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    return [float(x) / norm for x in vec]


_lambda = None


def _lambda_client():
    """Its own client: a search must answer inside API Gateway's 30 s, so no long waits or many retries."""
    global _lambda
    if _lambda is None:
        import boto3
        from botocore.config import Config

        from store.settings import REGION

        _lambda = boto3.client("lambda", region_name=REGION,
                               config=Config(connect_timeout=3, read_timeout=24, retries={"max_attempts": 2}))
    return _lambda


def _remote(text: str) -> list[float]:
    r = _lambda_client().invoke(FunctionName=EMBED_FUNCTION, Payload=json.dumps({"text": text}).encode())
    body = json.loads(r["Payload"].read() or b"{}")
    if r.get("FunctionError") or "vector" not in body:
        raise RuntimeError(f"embedder failed: {str(body)[:200]}")
    return body["vector"]


def _cache_key(household: str, text: str) -> str:
    """Per household, so one family can't tell from timing what another searched for (hosted mode)."""
    model = "int8" if EMBED_FUNCTION or os.path.isdir(QUANTIZED_DIR) else "fp32"
    return hashlib.sha256(f"{EMBED_MODEL}|{model}|{household}|{clean(text).lower()}".encode()).hexdigest()[:40]


def embed_text(text: str, household: str = "") -> list[float]:
    """Search words -> unit vector. Cached per household."""
    import store

    key = f"QVEC#{_cache_key(household, text)}"
    try:
        hit = store.table().get_item(Key={"pk": key, "sk": "META"}).get("Item")
        if hit and hit.get("v") is not None:
            raw = bytes(hit["v"].value if hasattr(hit["v"], "value") else hit["v"])
            return list(struct.unpack(f"<{len(raw) // 4}f", raw))
    except Exception as e:  # noqa: BLE001 - the cache is only a shortcut
        print(json.dumps({"level": "warn", "msg": "query cache read failed", "error": str(e)}))
    vec = _remote(clean(text)) if EMBED_FUNCTION else embed_local(text)
    try:
        store.table().put_item(Item={"pk": key, "sk": "META", "v": struct.pack(f"<{len(vec)}f", *vec),
                                     "ttl": store.now() + CACHE_DAYS * 86400})
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"level": "warn", "msg": "query cache write failed", "error": str(e)}))
    return vec
