"""Linked iCloud accounts, and where each one's archive and password are."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

from store.rows import get, query_all, set_fields
from store.settings import PROJECT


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


def household_prefix(hid: str, account_id: str) -> str:
    """S3 prefix for one iCloud account's archive."""
    return f"households/{hid}/{account_id}"
