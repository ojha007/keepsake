"""Media types (Videos, Selfies, Panoramas, ...), filled in by the indexer."""
from __future__ import annotations

import store
from services import collections, guards, places
from services.cards import by_rows, focus
from services.links import url
from web.http import HttpError, Request
from web.router import Access, router


@router.get("/api/collections", access=Access.MEMBER)
def collections_list(req: Request):
    """The non-empty media types, in Apple's order, with counts and a cover photo."""
    accounts = set(guards.accounts(req))
    counts = collections.counts(req.household, accounts)
    covers = {}
    for c in collections.NAMES:
        if counts.get(c):
            rows = collections.rows(req.household, c, accounts, "9999", 1)
            if rows:
                covers[c] = rows[0]["item_id"]
    found = store.batch_get_items(list(covers.values()))
    out = []
    for c, name in collections.NAMES.items():
        if counts.get(c):
            it = found.get(covers.get(c, ""))
            out.append({"id": c, "name": name, "count": counts[c], "cover_url": url(it["thumb"]) if it else None,
                        "focus": focus(it) if it else None, "w": (it or {}).get("width"), "h": (it or {}).get("height")})
    return {"collections": out}


@router.get("/api/collections/{collection}", access=Access.MEMBER)
def collection_get(req: Request, c: str):
    if c not in collections.NAMES:
        raise HttpError(404, "not found")
    rows = collections.rows(req.household, c, set(guards.accounts(req)), req.qs.get("before") or "9999", places.PAGE + 1)
    page = rows[:places.PAGE]
    return {"collection": {"id": c, "name": collections.NAMES[c]}, "items": by_rows(req, page),
            "next": page[-1]["sk"] if len(rows) > places.PAGE else None}
