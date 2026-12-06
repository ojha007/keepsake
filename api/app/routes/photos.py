"""The library: timeline, its year rail, search, the map and "On this day"."""
from __future__ import annotations

import datetime as dt

from boto3.dynamodb.conditions import Key

import store
from query import parse
from services import collections, guards, months, places
from services.cards import CardMaker, cards
from web.http import Request
from web.router import Access, router

MAX_PEOPLE_CANDIDATES = 4000
SCENE_TOP_K = 100
SEARCH_LIMIT = 200
# How alike a photo and the words must be to count as a match (cosine, jina-clip-v1). Measured on a real library:
# "at beach" among 1,038 photos of two people -> 50 above it; "snow" 11; made-up words like "xylophone concert" 0.
MATCH_FLOOR = 0.12
CLOSEST = 12  # when nothing is a clear match, show this many of the closest, and say so


@router.get("/api/timeline", access=Access.MEMBER)
def timeline(req: Request):
    accounts = guards.accounts(req)
    after = req.qs.get("after")
    if after:  # after jumping back in time: the next page of *newer* photos (returned newest first)
        items, more = places.page(req.household, accounts, after=after)
        return {"items": cards(req, items), "next": None, "newer": more}
    items, _ = places.page(req.household, accounts, before=req.qs.get("before"))
    return {"items": cards(req, items), "next": items[-1]["gsi1sk"] if len(items) == places.PAGE else None}


@router.get("/api/timeline/months", access=Access.MEMBER)
def timeline_months(req: Request):
    """How many photos each month has (newest first), for the year rail. ?covers=1 adds a cover photo per month,
    for the Years and Months views."""
    accounts = set(guards.accounts(req))
    totals, cover_ids = months.month_rows(req.household, accounts)
    out = {"months": [[m, n] for m, n in sorted(totals.items(), reverse=True)]}
    if req.qs.get("covers") == "1":
        out["covers"] = months.month_covers(req, accounts, totals, cover_ids)
    return out


@router.get("/api/search", access=Access.MEMBER)
def search(req: Request):
    q = (req.qs.get("q") or "").strip()
    if not q:
        return timeline(req)
    hid = req.household
    accounts = set(guards.accounts(req))
    maker = CardMaker(req)
    p = parse(q, list(maker.people.values()), req.email, place_vocabulary(hid))
    note = 'Tip: open People and tap "This is me" on your face so "me" works in searches.' if p.unknown_me else None
    parsed = {"people": [maker.people[x].get("name") or "unnamed" for x in p.person_ids], "text": p.text, "year": p.year,
              "videos_only": p.videos_only, "collection": collections.NAMES.get(p.collection or ""), "place": p.place_name or None}

    if not (p.person_ids or p.text or p.collection or p.place):
        if not (p.year or p.videos_only):
            return {"items": [], "next": None, "note": note, "parsed": parsed}
        lo, hi = (str(p.year), str(p.year + 1)) if p.year else ("0", "9999")
        found = [i for i in places.between(hid, list(accounts), lo, hi, limit=1000) if not p.videos_only or i["type"] == "video"]
        return {"items": maker.many(found[:SEARCH_LIMIT]), "next": None, "note": note, "parsed": parsed}

    ids, weak = _candidates(hid, accounts, p)
    if weak and ids:
        what = f'"{p.text}"'
        who = " and ".join(parsed["people"]) if parsed["people"] else ""
        note = (f"No clear matches for {what}. These are the closest" + (f" photos of {who}." if who else ".")
                + (" " + note if note else ""))
    found = store.batch_get_items(ids[:400])
    out = []
    for i in ids:
        it = found.get(i)
        if (it and it.get("household") == hid and it["member"] in accounts and places.visible(it)
                and (not p.year or it["taken_at"].startswith(str(p.year)))
                and (not p.videos_only or it["type"] == "video")
                and (not p.collection or p.collection in (it.get("collections") or []))
                and (not p.place or p.place in (it.get("collections") or []))):
            out.append(maker.one(it))
            if len(out) >= SEARCH_LIMIT:
                break
    return {"items": out, "next": None, "note": note, "parsed": parsed}


def place_vocabulary(household: str) -> dict[str, tuple[str, str]]:
    """{lower-case name: (place collection, name)} of every place the household has photos from."""
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"PLACENAMES#{household}"))
    return {r["name"].lower(): (r["sk"], r["name"]) for r in rows if r.get("name")}


def _matches(scored: list[tuple[str, float]]) -> tuple[list[str], bool]:
    """Best first, only real matches; if there are none, the few closest (and True: they're weak)."""
    scored = sorted(scored, key=lambda x: x[1], reverse=True)
    good = [i for i, s in scored if s >= MATCH_FLOOR]
    return (good, False) if good else ([i for i, _ in scored[:CLOSEST]], True)


def _candidates(hid: str, accounts: set[str], p) -> tuple[list[str], bool]:
    """Photo IDs to consider for a search, best first, and whether they're only the closest (no clear match)."""
    if p.person_ids:
        sets = [store.person_item_ids(pid)[:MAX_PEOPLE_CANDIDATES] for pid in p.person_ids]
        common = set(sets[0]).intersection(*map(set, sets[1:]))
        ordered = [i for i in sets[0] if i in common]  # newest first
        if not (p.text and ordered):
            return ordered, False
        tv = store.embed_text(p.text, hid)
        return _matches([(i, store.cosine(tv, v)) for i, v in store.get_vectors(ordered).items()])
    if p.text:
        clauses: list[dict] = []
        if len(accounts) == 1:
            clauses.append({"member": {"$eq": next(iter(accounts))}})
        if p.year:
            clauses.append({"year": {"$eq": p.year}})
        if p.videos_only:
            clauses.append({"type": {"$eq": "video"}})
        return _matches(store.query_vectors(store.embed_text(p.text, hid), SCENE_TOP_K, store.household_filter(hid, *clauses)))
    # a place or a media type: "Pokhara 2023", "selfies", "Japan videos"
    before = f"{p.year + 1}" if p.year else "9999"
    return [r["item_id"] for r in collections.rows(hid, p.place or p.collection, accounts, before, SEARCH_LIMIT)
            if not p.year or r["sk"] >= str(p.year)], False


@router.get("/api/map", access=Access.MEMBER)
def map_points(req: Request):
    """Every library photo with a location: [id, lat, lon, date]."""
    rows = store.query_all(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq(f"GEO#{req.household}"))
    want = req.qs.get("account")
    return {"points": [[r["id"], round(float(r["lat"]), 5), round(float(r["lon"]), 5), r["taken_at"][:10]]
                       for r in rows if "lat" in r and (not want or want == "all" or r.get("member") == want)]}


@router.get("/api/memories", access=Access.MEMBER)
def memories(req: Request):
    """"On this day" in past years. ?tz= is the browser's offset in minutes east of UTC."""
    try:
        offset = max(-14 * 60, min(14 * 60, int(req.qs.get("tz", "0"))))
    except ValueError:
        offset = 0
    tz = dt.timezone(dt.timedelta(minutes=offset))
    today = dt.datetime.now(tz).date()
    accounts = [a["id"] for a in store.list_accounts(req.household)]
    oldest = _oldest_year(req.household, accounts)
    groups = []
    if oldest is not None:
        maker = CardMaker(req)
        for year in range(today.year - 1, oldest - 1, -1):
            try:
                day = today.replace(year=year)
            except ValueError:  # 29 February
                continue
            start = dt.datetime.combine(day, dt.time(), tz).astimezone(dt.timezone.utc)
            lo, hi = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (start, start + dt.timedelta(days=1)))
            found = places.between(req.household, accounts, lo, hi, limit=40 * len(accounts), per_account=40)
            if found:
                found.sort(key=lambda i: i["taken_at"])
                groups.append({"year": year, "years_ago": today.year - year, "count": len(found),
                               "items": [maker.one(i) for i in found[:24]]})
    return {"date": today.isoformat(), "groups": groups}


def _oldest_year(household: str, accounts: list[str]) -> int | None:
    years = []
    for aid in accounts:
        r = store.table().query(IndexName="gsi1", Limit=1,
                                KeyConditionExpression=Key("gsi1pk").eq(places.key(places.LIBRARY, household, aid)))["Items"]
        if r:
            years.append(int(r[0]["gsi1sk"][:4]))
    return min(years) if years else None
