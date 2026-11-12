"""Households and their members (who can sign in, and their role)."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from store.clients import table
from store.rows import get, now, query_all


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
