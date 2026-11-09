"""Hidden and Recently Deleted. Anyone can hide; deleting, recovering and erasing are for admins.
Big batches are moved by a background job; erasing is always done by the purge Lambda (see services/tasks.py)."""
from __future__ import annotations

from services import guards, library, places, tasks
from services.cards import cards
from web.http import Request
from web.router import Access, router


def _move(req: Request, action: str):
    ids = guards.body_item_ids(req)
    if len(ids) > library.SYNC_LIMIT:
        tasks.enqueue("move_photos", req.household, item_ids=ids, action=action)
        return {"changed": len(ids), "queued": True, "days": places.TRASH_DAYS}
    return {"changed": library.apply(req.household, ids, action), "days": places.TRASH_DAYS}


@router.post("/api/items/hide", access=Access.MEMBER)
def items_hide(req: Request):
    """{item_ids, hidden}: hide photos from the library, or (hidden=false) show them again."""
    return _move(req, "hide" if req.body.get("hidden", True) else "unhide")


@router.post("/api/items/trash", access=Access.ADMIN)
def items_trash(req: Request):
    """Delete: to Recently Deleted for TRASH_DAYS days, then erased for good."""
    return _move(req, "delete")


@router.post("/api/items/untrash", access=Access.ADMIN)
def items_untrash(req: Request):
    """Recover from Recently Deleted, back where they were (the library, or Hidden)."""
    return _move(req, "recover")


def _listing(req: Request, place: str):
    items, _ = places.page(req.household, guards.accounts(req), place, before=req.qs.get("before"))
    out = cards(req, items, every=True)
    if place == places.TRASH:
        for c, it in zip(out, items, strict=True):
            c["days_left"] = places.days_left(it)
    return {"items": out, "next": items[-1]["gsi1sk"] if len(items) == places.PAGE else None, "days": places.TRASH_DAYS}


@router.get("/api/hidden", access=Access.MEMBER)
def hidden_list(req: Request):
    return _listing(req, places.HIDDEN)


@router.get("/api/trash", access=Access.ADMIN)
def trash_list(req: Request):
    return _listing(req, places.TRASH)


@router.get("/api/places", access=Access.MEMBER)
def places_summary(req: Request):
    """How many photos are hidden and recently deleted (for the Albums page)."""
    accounts = guards.accounts(req)
    return {"hidden": places.count(req.household, accounts, places.HIDDEN),
            "deleted": places.count(req.household, accounts, places.TRASH)}


@router.post("/api/trash/empty", access=Access.ADMIN)
def trash_empty(req: Request):
    """Erase photos in Recently Deleted now: all of them, or {item_ids}."""
    ids = guards.body_item_ids(req) if req.body.get("item_ids") else None
    tasks.erase(req.household, ids, now=True)
    return {"ok": True, "queued": True}
