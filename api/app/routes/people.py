"""People (face groups): list, their photos, naming, "This is me", merging."""
from __future__ import annotations

import store
from services import guards, places, same_person, tasks
from services.cards import cards, people_map
from services.links import url
from web.http import HttpError, Request
from web.router import Access, router


def _summary(req: Request, p: dict) -> dict:
    cover = p.get("cover")
    return {"id": p["id"], "name": p.get("name", ""), "aliases": p.get("aliases", []),
            "hidden": p.get("hidden", False), "count": int(p.get("face_count", 0)),
            "is_me": req.email in p.get("me_for", []),
            "cover_url": url(cover["thumb"]) if cover else None, "cover_box": cover["box"] if cover else None}


@router.get("/api/people", access=Access.MEMBER)
def people_list(req: Request):
    show_all = req.qs.get("all") == "1"
    out = []
    for p in store.list_people(req.household):
        if p.get("merged_into") or (p.get("hidden") and not show_all):
            continue
        if not show_all and not p.get("name") and p.get("face_count", 0) < 3:
            continue  # hide one-off strangers unless asked
        out.append(_summary(req, p))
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


SUGGESTIONS_SHOWN = 20


@router.get("/api/faces/suggestions", access=Access.MEMBER)
def face_suggestions(req: Request):
    """Pairs of face groups that might be one person, most alike first: [{from, into, score}] (merge `from` into
    `into`). Worked out in the background; "working" until the first answer is ready."""
    row = same_person.saved(req.household)
    if same_person.needs_refresh(req.household, row):
        tasks.enqueue("same_person", req.household)
    if row is None:
        return {"state": "working", "pairs": [], "total": 0}
    people = {p["id"]: p for p in store.list_people(req.household)}

    def current(pid: str) -> dict | None:
        seen = set()
        while pid in people and people[pid].get("merged_into") and pid not in seen:
            seen.add(pid)
            pid = people[pid]["merged_into"]
        p = people.get(pid)
        return None if not p or p.get("hidden") or p.get("merged_into") else p

    no, out, done = same_person.dismissed(req.household), [], set()
    for frm, into, score in row.get("pairs", []):
        a, b = current(frm), current(into)
        if not a or not b or a["id"] == b["id"]:
            continue
        pid = same_person.pair_id(a["id"], b["id"])
        if pid in no or pid in done:
            continue
        if a.get("name") and b.get("name") and a["name"] != b["name"]:
            continue  # two people someone has named differently: they know
        done.add(pid)
        into_p, from_p = same_person.direction(a, b)
        out.append({"from": _summary(req, from_p), "into": _summary(req, into_p), "score": float(score)})
    # Most useful first: photos of someone already named, then the biggest groups.
    out.sort(key=lambda x: (not x["into"]["name"], -x["from"]["count"], -x["score"]))
    return {"state": "ready", "pairs": out[:SUGGESTIONS_SHOWN], "total": len(out)}


@router.post("/api/people/{person}/not-same", access=Access.MEMBER)
def person_not_same(req: Request, pid: str):
    """{other}: these two are different people; don't suggest merging them again."""
    other = str(req.body.get("other") or "")
    guards.person(req, pid)
    guards.person(req, other)
    same_person.dismiss(req.household, pid, other, req.email)
    return {"ok": True}
