"""Reading and writing rows of the single DynamoDB table, and small helpers for them."""
from __future__ import annotations

import json
import time
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from store.clients import table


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


def claim_once(pk: str, sk: str, seconds: int) -> bool:
    """True at most once every `seconds` for this key (e.g. "start this background job, unless it was started
    within the hour"). Atomic, so two requests at the same moment can't both get True."""
    from botocore.exceptions import ClientError

    from store.clients import table

    try:
        table().update_item(Key={"pk": pk, "sk": sk}, UpdateExpression="SET #t = :n",
                            ConditionExpression="attribute_not_exists(#t) OR #t < :ago",
                            ExpressionAttributeNames={"#t": "at"},
                            ExpressionAttributeValues={":n": now(), ":ago": now() - seconds})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False
