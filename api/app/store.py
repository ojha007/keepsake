"""Shared AWS clients and data access for the Keepsake API, indexer and jobs.

Everything belongs to a *household*. A self-hosted Keepsake has one household; the same model lets one
deployment serve many households later (open sign-up), with every read and write scoped by household.

DynamoDB single-table layout (table = $TABLE):
  HH#<hid>       / META                  household (name, created)
  HH#<hid>       / MEMBER#<email>        who can sign in, and their role (owner | admin | member)
  USER#<email>   / HH#<hid>              reverse lookup: which household an email belongs to
  HH#<hid>       / ACCOUNT#<aid>         a linked iCloud account; gsi2 = ACCOUNTS / <hid>#<aid> (for the monthly run)
  SESSION#<sid>  / META                  signed-in browser session (expires via TTL)
  AUTH#<state>   / META                  in-flight sign-in (expires via TTL)
  ITEM#<id>      / META                  one photo/video; gsi1 = TL#<hid>#<aid> / <taken_at>#<id> (timeline)
  PERSON#<pid>   / META                  a face cluster ("person"); gsi2 = PEOPLE#<hid> / <pid>
  PERSON#<pid>   / ITEM#<taken>#<id>     link person -> item
  PERSON#<pid>   / FACE#<face_id>        link person -> face (for merges)
  FACE#<fid>     / META                  one detected face (person_id, item_id, box)
"""
from __future__ import annotations

import json
import math
import os
import time
from decimal import Decimal
from functools import lru_cache
from typing import Any, Iterable

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from botocore.exceptions import ClientError

REGION = os.environ.get("AWS_REGION", "ap-southeast-2")
PROJECT = os.environ.get("PROJECT", "keepsake")
TABLE = os.environ.get("TABLE", "keepsake-photos")
ARCHIVE_BUCKET = os.environ.get("ARCHIVE_BUCKET", "")
VECTOR_BUCKET = os.environ.get("VECTOR_BUCKET", "")
VECTOR_INDEX = os.environ.get("VECTOR_INDEX", "photos")
FACES_INDEX = os.environ.get("FACES_INDEX", "faces")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "jinaai/jina-clip-v1")
MODELS_DIR = os.environ.get("MODELS_DIR", "/opt/models")
DEFAULT_HOUSEHOLD = os.environ.get("DEFAULT_HOUSEHOLD", "home")

_cfg = Config(retries={"max_attempts": 8, "mode": "adaptive"})


@lru_cache(maxsize=None)
def client(name: str):
    if name == "s3":
        return boto3.client("s3", region_name=REGION, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return boto3.client(name, region_name=REGION, config=_cfg)


@lru_cache(maxsize=None)
def table():
    return boto3.resource("dynamodb", region_name=REGION, config=_cfg).Table(TABLE)


# ---------- helpers ----------
def to_dynamo(obj: Any) -> Any:
    """Floats -> Decimal for DynamoDB."""
    return json.loads(json.dumps(obj), parse_float=Decimal)


def from_dynamo(obj: Any) -> Any:
    if isinstance(obj, list):
        return [from_dynamo(x) for x in obj]
    if isinstance(obj, dict):
        return {k: from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, set):
        return sorted(from_dynamo(x) for x in obj)
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    return obj


def chunks(seq: list, n: int) -> Iterable[list]:
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def now() -> int:
    return int(time.time())


def get(pk: str, sk: str = "META") -> dict | None:
    r = table().get_item(Key={"pk": pk, "sk": sk})
    return from_dynamo(r["Item"]) if "Item" in r else None


def query_all(**kw) -> list[dict]:
    out = []
    while True:
        r = table().query(**kw)
        out += [from_dynamo(x) for x in r["Items"]]
        if "LastEvaluatedKey" not in r:
            return out
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def set_fields(pk: str, sk: str, **fields) -> None:
    """SET these attributes on one row (names are escaped, so reserved words like "name" are fine)."""
    table().update_item(Key={"pk": pk, "sk": sk}, UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in fields),
                        ExpressionAttributeNames={f"#{k}": k for k in fields},
                        ExpressionAttributeValues=to_dynamo({f":{k}": v for k, v in fields.items()}))


def add_count(pk: str, sk: str, n: int, attr: str = "count") -> None:
    """Add n (may be negative) to a counter attribute."""
    table().update_item(Key={"pk": pk, "sk": sk}, UpdateExpression="ADD #c :n",
                        ExpressionAttributeNames={"#c": attr}, ExpressionAttributeValues={":n": n})


def household_prefix(hid: str, account_id: str) -> str:
    """S3 prefix for one iCloud account's archive."""
    return f"households/{hid}/{account_id}"


# ---------- households, members ----------
def get_household(hid: str) -> dict | None:
    return get(f"HH#{hid}")


def ensure_household(hid: str, name: str) -> dict:
    hh = {"pk": f"HH#{hid}", "sk": "META", "id": hid, "name": name, "created": now()}
    try:
        table().put_item(Item=hh, ConditionExpression="attribute_not_exists(pk)")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return get_household(hid)
    return hh


def household_of(email: str) -> str | None:
    rows = query_all(KeyConditionExpression=Key("pk").eq(f"USER#{email}") & Key("sk").begins_with("HH#"))
    return rows[0]["household"] if rows else None


def get_member(hid: str, email: str) -> dict | None:
    return get(f"HH#{hid}", f"MEMBER#{email}")


def list_members(hid: str) -> list[dict]:
    return query_all(KeyConditionExpression=Key("pk").eq(f"HH#{hid}") & Key("sk").begins_with("MEMBER#"))


def put_member(hid: str, email: str, role: str, invited_by: str | None = None, status: str = "invited") -> dict:
    m = {"pk": f"HH#{hid}", "sk": f"MEMBER#{email}", "email": email, "role": role, "status": status,
         "invited_by": invited_by, "created": now()}
    table().put_item(Item=m)
    table().put_item(Item={"pk": f"USER#{email}", "sk": f"HH#{hid}", "household": hid, "email": email})
    return m


def delete_member(hid: str, email: str) -> None:
    table().delete_item(Key={"pk": f"HH#{hid}", "sk": f"MEMBER#{email}"})
    table().delete_item(Key={"pk": f"USER#{email}", "sk": f"HH#{hid}"})


# ---------- iCloud accounts ----------
def list_accounts(hid: str) -> list[dict]:
    return query_all(KeyConditionExpression=Key("pk").eq(f"HH#{hid}") & Key("sk").begins_with("ACCOUNT#"))


def all_accounts() -> list[dict]:
    return query_all(IndexName="gsi2", KeyConditionExpression=Key("gsi2pk").eq("ACCOUNTS"))


def get_account(hid: str, aid: str) -> dict | None:
    return get(f"HH#{hid}", f"ACCOUNT#{aid}")


def update_account(hid: str, aid: str, **fields) -> None:
    set_fields(f"HH#{hid}", f"ACCOUNT#{aid}", **fields)


def password_param(hid: str, aid: str) -> str:
    return f"/{PROJECT}/accounts/{hid}/{aid}/icloud-password"


# ---------- text embeddings (same open-source model the archiver used for the photos) ----------
_text_model = None


def embed_text(text: str) -> list[float]:
    global _text_model
    if _text_model is None:  # loaded on first search, then reused while the Lambda stays warm
        from fastembed import TextEmbedding

        _text_model = TextEmbedding(EMBED_MODEL, cache_dir=f"{MODELS_DIR}/fastembed", local_files_only=True)
    vec = next(iter(_text_model.embed([text[:300]])))
    norm = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    return [float(x) / norm for x in vec]


# ---------- photos and people ----------
def get_item(item_id: str) -> dict | None:
    return get(f"ITEM#{item_id}")


def batch_get_items(ids: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    ddb = boto3.resource("dynamodb", region_name=REGION, config=_cfg)
    for group in chunks(list(dict.fromkeys(ids)), 100):
        request = {TABLE: {"Keys": [{"pk": f"ITEM#{i}", "sk": "META"} for i in group]}}
        while request:
            r = ddb.batch_get_item(RequestItems=request)
            for it in r["Responses"].get(TABLE, []):
                it = from_dynamo(it)
                out[it["id"]] = it
            request = r.get("UnprocessedKeys") or None
    return out


def list_people(hid: str) -> list[dict]:
    return query_all(IndexName="gsi2", KeyConditionExpression=Key("gsi2pk").eq(f"PEOPLE#{hid}"))


def get_person(pid: str) -> dict | None:
    return get(f"PERSON#{pid}")


def person_links(pid: str, prefix: str) -> list[dict]:
    cond = Key("pk").eq(f"PERSON#{pid}")
    return query_all(KeyConditionExpression=cond & Key("sk").begins_with(prefix) if prefix else cond)


def person_item_ids(pid: str) -> list[str]:
    """Newest first."""
    links = person_links(pid, "ITEM#")
    links.sort(key=lambda x: x["sk"], reverse=True)
    return [x["item_id"] for x in links]


# ---------- vectors ----------
def get_vectors(keys: list[str]) -> dict[str, list[float]]:
    out = {}
    for group in chunks(keys, 100):
        r = client("s3vectors").get_vectors(
            vectorBucketName=VECTOR_BUCKET, indexName=VECTOR_INDEX, keys=group, returnData=True, returnMetadata=False
        )
        for v in r.get("vectors", []):
            out[v["key"]] = v["data"]["float32"]
    return out


def query_vectors(vec: list[float], top_k: int, flt: dict | None, index: str = VECTOR_INDEX) -> list[tuple[str, float]]:
    """Returns (key, cosine similarity), most similar first."""
    kw: dict[str, Any] = dict(
        vectorBucketName=VECTOR_BUCKET, indexName=index, topK=top_k,
        queryVector={"float32": vec}, returnDistance=True, returnMetadata=False,
    )
    if flt:
        kw["filter"] = flt
    r = client("s3vectors").query_vectors(**kw)
    return [(v["key"], 1.0 - float(v.get("distance", 0.0))) for v in r.get("vectors", [])]


def household_filter(hid: str, *clauses: dict) -> dict:
    """S3 Vectors filter that always restricts to one household."""
    parts = [{"household": {"$eq": hid}}, *clauses]
    return parts[0] if len(parts) == 1 else {"$and": parts}
