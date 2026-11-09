"""Ownership checks: everything a request names must belong to the signed-in household. Anything else is a 404
(never "forbidden": other households' IDs aren't confirmed to exist)."""
from __future__ import annotations

import re

import store
from services import places
from web.http import HttpError, Request

ITEM_ID = re.compile(r"[0-9a-f]{20}")
MAX_BATCH = 500


def not_found() -> HttpError:
    return HttpError(404, "not found")


def item(req: Request, item_id: str) -> dict:
    it = store.get_item(item_id)
    if not it or it.get("household") != req.household or places.place(it) == places.ERASED:
        raise not_found()
    return it


def items(req: Request, ids: list[str]) -> list[dict]:
    """The given photos that belong to this household (in the order given; others are skipped)."""
    found = store.batch_get_items(ids)
    return [found[i] for i in ids if i in found and found[i].get("household") == req.household
            and places.place(found[i]) != places.ERASED]


def person(req: Request, pid: str) -> dict:
    p = store.get_person(pid)
    if not p or p.get("household") != req.household or p.get("merged_into"):
        raise not_found()
    return p


def album(req: Request, album_id: str) -> dict:
    a = store.get(f"HH#{req.household}", f"ALBUM#{album_id}")
    if not a:
        raise not_found()
    return a


def account(req: Request, aid: str) -> dict:
    a = store.get_account(req.household, aid)
    if not a:
        raise not_found()
    return a


def item_ids(values, *, required: bool = True) -> list[str]:
    """Photo IDs from a request (valid ones only, no repeats, at most MAX_BATCH)."""
    ids = [i for i in (values or []) if isinstance(i, str) and ITEM_ID.fullmatch(i)]
    if required and not ids:
        raise HttpError(400, "Choose some photos first")
    return list(dict.fromkeys(ids))[:MAX_BATCH]


def body_item_ids(req: Request) -> list[str]:
    return item_ids(req.body.get("item_ids"))


def accounts(req: Request) -> list[str]:
    """The household's iCloud accounts this request looks at (?account=<id>, or all)."""
    ids = [a["id"] for a in store.list_accounts(req.household)]
    want = req.qs.get("account")
    if want and want != "all":
        if want not in ids:
            raise HttpError(400, "unknown account")
        return [want]
    return ids
