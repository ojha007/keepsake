"""People (face groups): list, their photos, naming, "This is me", merging."""
from __future__ import annotations

import store
from services import guards, places, tasks
from services.cards import cards, people_map
from services.links import url
from web.http import HttpError, Request
from web.router import Access, router


@router.get("/api/people", access=Access.MEMBER)
def people_list(req: Request):
    show_all = req.qs.get("all") == "1"
    out = []
    for p in store.list_people(req.household):
        if p.get("merged_into") or (p.get("hidden") and not show_all):
            continue
        if not show_all and not p.get("name") and p.get("face_count", 0) < 3:
            continue  # hide one-off strangers unless asked
        cover = p.get("cover")
        out.append({"id": p["id"], "name": p.get("name", ""), "aliases": p.get("aliases", []),
                    "hidden": p.get("hidden", False), "count": p.get("face_count", 0),
                    "is_me": req.email in p.get("me_for", []),
                    "cover_url": url(cover["thumb"]) if cover else None, "cover_box": cover["box"] if cover else None})
    out.sort(key=lambda x: (not x["name"], -x["count"]))
    return {"people": out}


@router.get("/api/people/{person}/items", access=Access.MEMBER)
def person_items(req: Request, pid: str):
    guards.person(req, pid)
    ids = store.person_item_ids(pid)
    before = req.qs.get("before")
    if before:
        ids = ids[ids.index(before) + 1:] if before in ids else []
    page = ids[:places.PAGE]
    return {"items": cards(req, guards.items(req, page), people_map(req.household)),
            "next": page[-1] if len(ids) > places.PAGE else None}


def _me_for(req: Request, person: dict, me: bool) -> list[str]:
    """Who has marked this person as themselves. Each user has at most one "me"."""
    if not me:
        return [e for e in person.get("me_for", []) if e != req.email]
    for other in store.list_people(req.household):
        if other["id"] != person["id"] and req.email in other.get("me_for", []):
            store.set_fields(f"PERSON#{other['id']}", "META", me_for=[e for e in other["me_for"] if e != req.email])
    return sorted(set(person.get("me_for", []) + [req.email]))


@router.patch("/api/people/{person}", access=Access.MEMBER)
def person_update(req: Request, pid: str):
    """{name, aliases, hidden, me}"""
    p, b = guards.person(req, pid), req.body
    fields = {}
    if "name" in b:
        fields["name"] = str(b["name"]).strip()[:60]
    if "aliases" in b:
        fields["aliases"] = [str(a).strip()[:40] for a in b["aliases"] if str(a).strip()][:20]
    if "hidden" in b:
        fields["hidden"] = bool(b["hidden"])
    if "me" in b:
        fields["me_for"] = _me_for(req, p, bool(b["me"]))
    if not fields:
        raise HttpError(400, "nothing to update")
    store.set_fields(f"PERSON#{pid}", "META", **fields)
    return {"ok": True}


@router.post("/api/people/{person}/merge", access=Access.MEMBER)
def person_merge(req: Request, pid: str):
    """{into}: this person is the same as another. Searches follow at once; links move in the background."""
    into = req.body.get("into")
    if not into or into == pid:
        raise HttpError(400, "Choose a different person")
    guards.person(req, pid)
    guards.person(req, str(into))
    store.table().update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="SET merged_into = :i REMOVE gsi2pk",
                              ExpressionAttributeValues={":i": into})
    tasks.enqueue("merge", req.household, **{"from": pid, "into": into})
    return {"ok": True}
