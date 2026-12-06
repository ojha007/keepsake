"""One photo or several: details, favourites, downloads and getting originals back."""
from __future__ import annotations

import re

from boto3.dynamodb.conditions import Key

import store
from services import collections, guards, originals, places
from services.cards import CardMaker, by_rows, cards, fav_pk
from services.links import url
from web.http import Request
from web.router import Access, router
from indexing.placenames import label, place_keys

MAX_CARDS = 100
MAX_RESTORE = 100
RESTORE_MESSAGE = ("Getting the originals back. They're usually ready within 12 hours (open a photo to download it) "
                   "and stay downloadable for 7 days.")


@router.get("/api/items", access=Access.MEMBER)
def items_batch(req: Request):
    """Photo cards by id (?ids=a,b: map popups)."""
    ids = guards.item_ids((req.qs.get("ids") or "").split(","), required=False)[:MAX_CARDS]
    return {"items": cards(req, guards.items(req, ids))}


@router.get("/api/items/{item}", access=Access.MEMBER)
def item_detail(req: Request, item_id: str):
    it = guards.item(req, item_id)
    maker = CardMaker(req)
    faces = [{"person_id": f["person_id"], "name": maker.people.get(f["person_id"], {}).get("name", ""), "box": f["box"]}
             for f in it.get("faces", [])]
    files = [originals.status(f["key"]) for f in it.get("files", [])]
    if not it.get("archived", True):  # recent photo: originals are still only in iCloud
        files = [{**f, "status": "in_icloud"} if f["status"] == "missing" else f for f in files]
    return {**maker.one(it), "gps": it.get("gps"), "camera": it.get("camera"),
            "video_url": url(it["video"]) if it.get("video") else None, "collections": collections.of_item(it),
            "place": places.NAMES.get(places.place(it), "library"), "faces": faces, "files": files,
            "location": _location(it.get("place"))}


def _location(place: dict | None) -> dict | None:
    """Where it was taken, with the place collections to search: {"label": "Pokhara, Nepal", "town": ..., "country": ...}."""
    keys = place_keys(place)
    if not keys:
        return None
    by_kind = {("country" if k.count(":") == 1 else "town"): {"id": k, "name": n} for k, n in keys.items()}
    return {"label": label(place), **by_kind}


@router.post("/api/items/{item}/restore", access=Access.MEMBER)
def item_restore(req: Request, item_id: str):
    it = guards.item(req, item_id)
    originals.reserve(req.household, sum(int(f.get("size") or 0) for f in it.get("files", [])))
    started = sum(originals.restore(f["key"]) for f in it.get("files", []))
    return {"started": started, "message": RESTORE_MESSAGE}


@router.post("/api/items/restore", access=Access.MEMBER)
def items_restore(req: Request):
    files = [f for it in guards.items(req, guards.body_item_ids(req))[:MAX_RESTORE] for f in it.get("files", [])]
    originals.reserve(req.household, sum(int(f.get("size") or 0) for f in files))
    started = sum(originals.restore(f["key"]) for f in files)
    return {"started": started, "message": RESTORE_MESSAGE}


def _download_name(it: dict, ext: str) -> str:
    base = it.get("primary", "").rsplit("/", 1)[-1].rsplit(".", 1)[0] or it["id"]
    return f"{it['taken_at'][:10]} {re.sub(r'[^A-Za-z0-9_. -]', '_', base)}{ext}"


@router.post("/api/items/download", access=Access.MEMBER)
def items_download(req: Request):
    """Links to the full-size previews (photos) and playable copies (videos), named by date."""
    files = []
    for it in guards.items(req, guards.body_item_ids(req)):
        video = it.get("video") and it["type"] == "video"
        files.append({"id": it["id"], "name": _download_name(it, ".mp4" if video else ".jpg"),
                      "url": url(it["video"] if video else it["preview"])})
    return {"files": files}


# ---------- favourites (each person's own) ----------
def _set_favourite(req: Request, it: dict, on: bool, writer=None) -> None:
    key = {"pk": fav_pk(req), "sk": f"ITEM#{it['id']}"}
    w = writer or store.table()
    if on:
        w.put_item(Item={**key, "item_id": it["id"], "taken_at": it["taken_at"], "added": store.now()})
    else:
        w.delete_item(Key=key)


@router.put("/api/items/{item}/favorite", access=Access.MEMBER)
def favorite_set(req: Request, item_id: str):
    _set_favourite(req, guards.item(req, item_id), True)
    return {"ok": True, "fav": True}


@router.delete("/api/items/{item}/favorite", access=Access.MEMBER)
def favorite_unset(req: Request, item_id: str):
    _set_favourite(req, {"id": item_id}, False)
    return {"ok": True, "fav": False}


@router.get("/api/favorites", access=Access.MEMBER)
def favorites(req: Request):
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(fav_pk(req)))
    rows.sort(key=lambda r: r.get("taken_at", ""), reverse=True)
    return {"items": by_rows(req, rows), "next": None}


@router.post("/api/favorites", access=Access.MEMBER)
def favorites_bulk(req: Request):
    on = bool(req.body.get("fav", True))
    chosen = guards.items(req, guards.body_item_ids(req))
    with store.table().batch_writer() as w:
        for it in chosen:
            _set_favourite(req, it, on, w)
    return {"ok": True, "count": len(chosen), "fav": on}
