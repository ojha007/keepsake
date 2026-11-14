"""Places and trips: where the household's photos were taken, and its trips away from home (services/trips.py)."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

import store
from services import collections, guards, places, trips
from services.cards import CardMaker
from web.http import HttpError, Request
from web.router import Access, router

TRIP_PHOTOS = 2000


def _summary(maker: CardMaker, trip: dict, covers: dict) -> dict:
    cover = covers.get(trip["cover"])
    return {"id": trip["id"], "title": trip["title"], "towns": trip.get("towns", []), "countries": trip.get("countries", []),
            "start": trip["start"], "end": trip["end"], "count": int(trip["count"]),
            "cover": maker.one(cover) if cover and places.visible(cover) else None}


@router.get("/api/trips", access=Access.MEMBER)
def trips_list(req: Request):
    """Trips away from home, newest first (only those with photos from the accounts asked for)."""
    accounts = set(guards.accounts(req))
    found = [t for t in trips.list_trips(req.household) if accounts & set(t.get("members") or [])]
    covers = store.batch_get_items([t["cover"] for t in found])
    maker = CardMaker(req)
    return {"trips": [_summary(maker, t, covers) for t in found]}


@router.get("/api/trips/{trip}", access=Access.MEMBER)
def trip_photos(req: Request, trip_id: str):
    """One trip and its photos, in the order they were taken (every library photo from its first to its last day
    away, including those without a location)."""
    trip = trips.get_trip(req.household, trip_id)
    if not trip:
        raise HttpError(404, "That trip isn't here any more.")
    accounts = guards.accounts(req)
    found = places.between(req.household, accounts, trip["start"], trip["end"] + "~", limit=TRIP_PHOTOS)
    maker = CardMaker(req)
    covers = store.batch_get_items([trip["cover"]])
    return {"trip": _summary(maker, trip, covers), "items": maker.many(found[::-1]), "next": None}


@router.get("/api/locations", access=Access.MEMBER)
def locations(req: Request):
    """The towns and countries the household's photos were taken in, most photos first (for search suggestions)."""
    accounts = set(guards.accounts(req))
    names = {r["sk"]: r["name"] for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"PLACENAMES#{req.household}"))}
    counts = collections.place_counts(req.household, accounts)
    out = [{"id": k, "name": names[k], "count": n, "country": k.count(":") == 1} for k, n in counts.items() if k in names and n > 0]
    return {"places": sorted(out, key=lambda p: -p["count"])}
