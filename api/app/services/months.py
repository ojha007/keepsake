"""The library's shape by month (for the year rail) and each month's cover (for the Years and Months views).
Counts come from small per-month rows kept by the indexer (and recounted by backfill), so they load in one query."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

import store
from services import places
from services.cards import CardMaker


def month_rows(household: str, accounts: set[str]) -> tuple[dict[str, int], dict[str, list[tuple[int, str]]]]:
    """({month: photos}, {month: [(photos in that account's month, cover id), ...]}) for these accounts."""
    totals: dict[str, int] = {}
    covers: dict[str, list[tuple[int, str]]] = {}
    for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"MONTHS#{household}")):
        member, _, month = r["sk"].rpartition("#")
        n = int(r.get("count", 0))
        if member in accounts and n > 0:
            totals[month] = totals.get(month, 0) + n
            if r.get("cover"):
                covers.setdefault(month, []).append((n, r["cover"]))
    return totals, covers


def month_covers(req, accounts: set[str], totals: dict[str, int], cover_ids: dict[str, list[tuple[int, str]]]) -> dict:
    """{month: card}: the cover of the account with the most photos that month (never a hidden one); a month
    without one (e.g. its cover was just hidden) shows its newest photo."""
    found = store.batch_get_items([i for ids in cover_ids.values() for _, i in ids])
    maker = CardMaker(req)
    covers = {}
    for month, ids in cover_ids.items():
        it = next((found[i] for _, i in sorted(ids, reverse=True) if i in found and places.visible(found[i])), None)
        if it:
            covers[month] = maker.one(it)
    for month in totals.keys() - covers.keys():
        newest = places.between(req.household, sorted(accounts), month, next_month(month), limit=1, per_account=1)
        if newest:
            covers[month] = maker.one(newest[0])
    return covers


def next_month(month: str) -> str:
    """"2024-12" -> "2025-01"."""
    year, m = int(month[:4]), int(month[5:7])
    return f"{year + 1}-01" if m == 12 else f"{year}-{m + 1:02d}"
