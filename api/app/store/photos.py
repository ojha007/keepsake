"""Photos (items) and people."""
from __future__ import annotations

import boto3
from boto3.dynamodb.conditions import Key

from store.clients import _cfg
from store.rows import chunks, from_dynamo, get, query_all
from store.settings import REGION, TABLE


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
