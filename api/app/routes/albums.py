"""Albums, shared by the whole household."""
from __future__ import annotations

import secrets

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import store
from services import guards, places, tasks
from services.cards import by_rows
from services.links import url
from web.http import HttpError, Request
from web.router import Access, router

NAME_MAX = 80


def album_key(req: Request, album_id: str) -> tuple[str, str]:
    return f"HH#{req.household}", f"ALBUM#{album_id}"


def _name(raw) -> str:
    name = str(raw or "").strip()[:NAME_MAX]
    if not name:
        raise HttpError(400, "Give the album a name")
    return name


def _cover_url(album: dict) -> str | None:
    cover = album.get("cover_item")
    it = store.get_item(cover) if cover else None
    return url(it["thumb"]) if it and places.visible(it) and it.get("thumb") else None


def add_items(req: Request, album_id: str, item_ids) -> int:
    ids = guards.item_ids(item_ids, required=False)
    added = []
    for it in guards.items(req, ids):
        try:
            store.table().put_item(Item={"pk": f"ALBUM#{album_id}", "sk": f"ITEM#{it['id']}", "item_id": it["id"],
                                         "taken_at": it["taken_at"], "added_by": req.email, "added": store.now()},
                                   ConditionExpression="attribute_not_exists(pk)")
            added.append(it["id"])
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    if added:
        pk, sk = album_key(req, album_id)
        store.table().update_item(Key={"pk": pk, "sk": sk},
                                  UpdateExpression="ADD #c :n SET updated = :t, cover_item = if_not_exists(cover_item, :i)",
                                  ExpressionAttributeNames={"#c": "count"},
                                  ExpressionAttributeValues={":n": len(added), ":t": store.now(), ":i": added[0]})
    return len(added)


def remove_items(req: Request, album: dict, item_ids: list[str]) -> int:
    removed = []
    for item_id in item_ids:
        try:
            store.table().delete_item(Key={"pk": f"ALBUM#{album['id']}", "sk": f"ITEM#{item_id}"},
                                      ConditionExpression="attribute_exists(pk)")
            removed.append(item_id)
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    if removed:
        pk, sk = album_key(req, album["id"])
        store.table().update_item(Key={"pk": pk, "sk": sk},
                                  UpdateExpression="ADD #c :m SET updated = :t" + (" REMOVE cover_item" if album.get("cover_item") in removed else ""),
                                  ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":m": -len(removed), ":t": store.now()})
    return len(removed)


@router.get("/api/albums", access=Access.MEMBER)
def albums_list(req: Request):
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"HH#{req.household}") & Key("sk").begins_with("ALBUM#"))
    rows.sort(key=lambda a: a.get("updated", a.get("created", 0)), reverse=True)
    return {"albums": [{"id": a["id"], "name": a["name"], "count": a.get("count", 0), "cover_url": _cover_url(a),
                        "created_by": a.get("created_by")} for a in rows]}


@router.post("/api/albums", access=Access.MEMBER)
def album_create(req: Request):
    name = _name(req.body.get("name"))
    album_id = secrets.token_hex(6)
    pk, sk = album_key(req, album_id)
    store.table().put_item(Item={"pk": pk, "sk": sk, "id": album_id, "name": name, "count": 0, "created_by": req.email,
                                 "created": store.now(), "updated": store.now()})
    if req.body.get("item_ids"):
        add_items(req, album_id, req.body["item_ids"])
    return {"id": album_id, "name": name}


@router.get("/api/albums/{album}", access=Access.MEMBER)
def album_get(req: Request, album_id: str):
    a = guards.album(req, album_id)
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{album_id}"))
    rows.sort(key=lambda r: r.get("taken_at", ""), reverse=True)
    before = req.qs.get("before")
    if before:
        rows = [r for r in rows if r.get("taken_at", "") < before]
    page = rows[:places.PAGE * 2]
    return {"album": {"id": a["id"], "name": a["name"], "count": a.get("count", 0), "created_by": a.get("created_by")},
            "items": by_rows(req, page), "next": page[-1]["taken_at"] if len(rows) > len(page) else None}


@router.patch("/api/albums/{album}", access=Access.MEMBER)
def album_update(req: Request, album_id: str):
    guards.album(req, album_id)
    fields = {}
    if "name" in req.body:
        fields["name"] = _name(req.body["name"])
    if "cover" in req.body:
        fields["cover_item"] = guards.item(req, str(req.body["cover"]))["id"]
    if not fields:
        raise HttpError(400, "nothing to update")
    store.set_fields(*album_key(req, album_id), **fields)
    return {"ok": True}


@router.delete("/api/albums/{album}", access=Access.MEMBER)
def album_delete(req: Request, album_id: str):
    """The album and its share links go now; its photo links are cleared by a background job."""
    guards.album(req, album_id)
    pk, sk = album_key(req, album_id)
    store.table().delete_item(Key={"pk": pk, "sk": sk})
    for sh in store.query_all(KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with(f"SHARE#{album_id}#")):
        store.table().delete_item(Key={"pk": sh["pk"], "sk": sh["sk"]})  # its share links stop working
        store.table().delete_item(Key={"pk": f"SHARE#{sh['token']}", "sk": "META"})
    tasks.enqueue("clear_album", req.household, album=album_id)
    return {"ok": True, "message": "Album deleted. The photos themselves are kept."}


@router.post("/api/albums/{album}/items", access=Access.MEMBER)
def album_add_items(req: Request, album_id: str):
    guards.album(req, album_id)
    return {"ok": True, "added": add_items(req, album_id, req.body.get("item_ids") or [])}


@router.delete("/api/albums/{album}/items/{item}", access=Access.MEMBER)
def album_remove_item(req: Request, album_id: str, item_id: str):
    remove_items(req, guards.album(req, album_id), [item_id])
    return {"ok": True}


@router.post("/api/albums/{album}/items/remove", access=Access.MEMBER)
def album_remove_items(req: Request, album_id: str):
    return {"ok": True, "removed": remove_items(req, guards.album(req, album_id), guards.body_item_ids(req))}
