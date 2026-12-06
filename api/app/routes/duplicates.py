"""Possible duplicates: groups of near-identical photos, to keep one of each and delete or hide the rest."""
from __future__ import annotations

from services import duplicates, guards, places, tasks
from services.cards import CardMaker
from web.http import HttpError, Request
from web.router import Access, router

GROUPS_PER_PAGE = 20


@router.get("/api/duplicates", access=Access.MEMBER)
def duplicates_list(req: Request):
    """?from=N: the next GROUPS_PER_PAGE groups still in the library, each {key, items, keep}. "working" until the
    background job has looked the first time."""
    info = duplicates.info(req.household)
    if duplicates.needs_refresh(req.household, info):
        tasks.enqueue("duplicates", req.household)
    if info is None:
        return {"state": "working", "groups": [], "next": None, "total": 0, "extra": 0}
    try:
        start = max(0, int(req.qs.get("from") or 0))
    except ValueError:
        raise HttpError(400, "bad page") from None
    groups = duplicates.saved_groups(req.household)
    no = duplicates.dismissed(req.household)
    maker, out, i = CardMaker(req), [], start
    while i < len(groups) and len(out) < GROUPS_PER_PAGE:
        batch = groups[i:i + GROUPS_PER_PAGE * 2]
        found = {it["id"]: it for it in guards.items(req, [k for g in batch for k in g]) if places.visible(it)}
        for g in batch:
            i += 1
            items = [found[k] for k in g if k in found]
            if len(items) < 2:
                continue  # some were deleted or hidden since
            key = duplicates.group_key([it["id"] for it in items])
            if key in no:
                continue
            cards = maker.many(items)
            out.append({"key": key, "items": cards, "keep": duplicates.best(cards)})
            if len(out) >= GROUPS_PER_PAGE:
                break
    return {"state": "ready", "groups": out, "next": i if i < len(groups) else None,
            "total": int(info.get("groups", 0)), "extra": int(info.get("extra", 0))}


@router.post("/api/duplicates/dismiss", access=Access.MEMBER)
def duplicates_dismiss(req: Request):
    """{item_ids}: these photos aren't duplicates; stop showing them as a group."""
    ids = guards.item_ids(req.body.get("item_ids"))
    if len(ids) < 2:
        raise HttpError(400, "Choose the photos in the group")
    duplicates.dismiss(req.household, duplicates.group_key([it["id"] for it in guards.items(req, ids)]), req.email)
    return {"ok": True}
