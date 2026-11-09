"""Share an album with a link (no account needed): making links, and the public page behind them."""
from __future__ import annotations

import secrets

from boto3.dynamodb.conditions import Key

import store
from services import guards, places
from services.cards import focus
from services.links import signed
from web.http import HttpError, Request, Response
from web.router import Access, router

SHARE_DAYS = (1, 7, 30, 90)
MAX_LINKS = 20


def _out(r: dict) -> dict:
    return {"token": r["token"], "expires": r["expires"], "created": r.get("created"), "created_by": r.get("created_by"),
            "views": r.get("views", 0)}


def _live_links(household: str, album_id: str) -> list[dict]:
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"HH#{household}") & Key("sk").begins_with(f"SHARE#{album_id}#"))
    return [r for r in rows if r.get("expires", 0) > store.now()]


@router.get("/api/albums/{album}/shares", access=Access.MEMBER)
def album_shares(req: Request, album_id: str):
    guards.album(req, album_id)
    return {"shares": [_out(r) for r in sorted(_live_links(req.household, album_id), key=lambda r: -r.get("created", 0))]}


@router.post("/api/albums/{album}/shares", access=Access.MEMBER)
def album_share_create(req: Request, album_id: str):
    guards.album(req, album_id)
    days = int(req.body.get("days") or 30)
    if days not in SHARE_DAYS:
        raise HttpError(400, "Choose how long the link works")
    if len(_live_links(req.household, album_id)) >= MAX_LINKS:
        raise HttpError(409, "This album has too many links. Turn some off first.")
    token, now = secrets.token_urlsafe(24), store.now()
    row = {"token": token, "album": album_id, "household": req.household, "created": now, "created_by": req.email,
           "expires": now + days * 86400, "ttl": now + days * 86400 + 86400}
    # one row to look the link up, one under the household to list/turn off links
    store.table().put_item(Item={"pk": f"SHARE#{token}", "sk": "META", **row})
    store.table().put_item(Item={"pk": f"HH#{req.household}", "sk": f"SHARE#{album_id}#{token}", **row})
    return _out(row)


@router.delete("/api/albums/{album}/shares/{token}", access=Access.MEMBER)
def album_share_delete(req: Request, album_id: str, token: str):
    guards.album(req, album_id)
    store.table().delete_item(Key={"pk": f"HH#{req.household}", "sk": f"SHARE#{album_id}#{token}"})
    store.table().delete_item(Key={"pk": f"SHARE#{token}", "sk": "META"})
    return {"ok": True}


@router.get("/api/public/shares/{token}", access=Access.PUBLIC)
def public_share(req: Request, token: str):
    """The shared album for anyone with the link. Only pictures and dates: no people's names, places, cameras
    or family details, and nothing hidden or deleted."""
    share = store.get(f"SHARE#{token}")
    if not share or share.get("expires", 0) <= store.now():
        raise HttpError(404, "This link has expired or been turned off.")
    a = store.get(f"HH#{share['household']}", f"ALBUM#{share['album']}")
    if not a:
        raise HttpError(404, "This album no longer exists.")
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{share['album']}"))
    rows.sort(key=lambda r: (r.get("taken_at", ""), r["item_id"]), reverse=True)
    before = req.qs.get("before") or ""
    if before:
        rows = [r for r in rows if (r.get("taken_at", ""), r["item_id"]) < tuple(before.split("|", 1) + [""])[:2]]
    page = rows[:places.PAGE * 2]
    found = store.batch_get_items([r["item_id"] for r in page])
    out = []
    for r in page:
        it = found.get(r["item_id"])
        if it and it.get("household") == share["household"] and places.visible(it):
            out.append({"id": it["id"], "type": it["type"], "taken_at": it["taken_at"], "duration": it.get("duration"),
                        "w": it.get("width"), "h": it.get("height"), "focus": focus(it), "thumb_url": signed(it["thumb"]),
                        "preview_url": signed(it["preview"]), "video_url": signed(it["video"]) if it.get("video") else None})
    if not before:  # count opens (not scrolling) on both copies of the link
        for pk, sk in ((f"SHARE#{token}", "META"), (f"HH#{share['household']}", f"SHARE#{share['album']}#{token}")):
            store.table().update_item(Key={"pk": pk, "sk": sk}, UpdateExpression="ADD #v :one", ConditionExpression="attribute_exists(pk)",
                                      ExpressionAttributeNames={"#v": "views"}, ExpressionAttributeValues={":one": 1})
    hh = store.get_household(share["household"]) or {}
    body = {"album": {"name": a["name"], "count": a.get("count", 0)}, "from": hh.get("name", ""), "expires": share["expires"],
            "items": out, "next": f"{page[-1].get('taken_at', '')}|{page[-1]['item_id']}" if len(rows) > len(page) else None}
    return Response(200, body, headers={"x-robots-tag": "noindex, nofollow"})
