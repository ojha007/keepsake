"""Trips, like Apple Photos' Trips: runs of photos taken away from home.

Home is the town the household has the most photos from. A trip is a run of photos taken more than AWAY_KM from home,
with at most GAP_DAYS between one and the next, ended by a photo taken back home; it needs MIN_PHOTOS. It's named
after its places: "Japan · Tokyo, Kyoto" abroad, "Pokhara & Chitwan" at home. Worked out from the map index (only
photos with a location count), by the trips job (daily, and after backfill), and saved as TRIPS#<household> rows.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field

from boto3.dynamodb.conditions import Key

import store
from indexing.placenames import distance_km, place_of

AWAY_KM = 100
GAP_DAYS = 3
MIN_PHOTOS = 6


@dataclass
class Point:
    id: str
    member: str
    taken_at: str
    lat: float
    lon: float
    place: dict | None = None

    @property
    def time(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.taken_at.replace("Z", "+00:00"))


@dataclass
class Trip:
    points: list[Point] = field(default_factory=list)

    def add(self, p: Point) -> None:
        self.points.append(p)

    @property
    def end(self) -> dt.datetime:
        return self.points[-1].time


def points_of(household: str) -> list[Point]:
    """Every library photo with a location, oldest first, with its place."""
    rows = store.query_all(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq(f"GEO#{household}"))
    pts = [Point(r["id"], r.get("member", ""), r["taken_at"], float(r["lat"]), float(r["lon"])) for r in rows if "lat" in r]
    pts.sort(key=lambda p: p.taken_at)
    for p in pts:
        p.place = place_of(p.lat, p.lon)
    return pts


def home_of(points: list[Point]) -> Point | None:
    """A photo in the town with the most photos (its middle one): where home is."""
    towns = Counter((p.place or {}).get("city") for p in points if p.place and p.place.get("city"))
    if not towns:
        return None
    town = towns.most_common(1)[0][0]
    there = [p for p in points if p.place and p.place.get("city") == town]
    return there[len(there) // 2]


def find_trips(points: list[Point]) -> list[Trip]:
    home = home_of(points)
    if home is None:
        return []
    trips, current = [], None
    for p in points:
        away = distance_km(p.lat, p.lon, home.lat, home.lon) > AWAY_KM
        if not away:
            current = None  # back home: the trip is over
            continue
        if current is None or (p.time - current.end).days >= GAP_DAYS:
            current = Trip()
            trips.append(current)
        current.add(p)
    return [t for t in trips if len(t.points) >= MIN_PHOTOS]


def describe(trip: Trip, home_cc: str) -> dict:
    """Title and the places in it, most photos first."""
    countries = Counter((p.place or {}).get("country") for p in trip.points if p.place)
    towns = Counter((p.place or {}).get("city") for p in trip.points if p.place and p.place.get("city"))
    country_names = [c for c, _ in countries.most_common() if c]
    town_names = [c for c, _ in towns.most_common()][:3]
    abroad = any((p.place or {}).get("cc") not in (None, home_cc) for p in trip.points)
    if abroad and country_names:
        title = " & ".join(country_names[:2]) + (f" +{len(country_names) - 2}" if len(country_names) > 2 else "")
    else:
        title = " & ".join(town_names[:2]) or "Away"
    return {"title": title, "countries": country_names, "towns": town_names}


def save(household: str, trips: list[Trip], home_cc: str) -> int:
    """Replace the household's trip rows."""
    old = store.query_all(KeyConditionExpression=Key("pk").eq(f"TRIPS#{household}"))
    rows = []
    for t in trips:
        first, last = t.points[0], t.points[-1]
        tid = hashlib.sha1(f"{household}#{first.id}".encode()).hexdigest()[:12]
        rows.append({"pk": f"TRIPS#{household}", "sk": f"{first.taken_at}#{tid}", "id": tid, "start": first.taken_at,
                     "end": last.taken_at, "count": len(t.points), "cover": t.points[len(t.points) // 2].id,
                     "members": sorted({p.member for p in t.points}), **describe(t, home_cc)})
    keep = {r["sk"] for r in rows}
    with store.table().batch_writer(overwrite_by_pkeys=["pk", "sk"]) as w:
        for r in old:
            if r["sk"] not in keep:
                w.delete_item(Key={"pk": r["pk"], "sk": r["sk"]})
        for r in rows:
            w.put_item(Item=r)
    return len(rows)


def update_trips(job: dict | None = None) -> dict:
    """The trips job: work out every household's trips again (or one household's: job["household"])."""
    households = {a["household"] for a in store.all_accounts()}
    if (job or {}).get("household"):
        households &= {job["household"]}
    found = {}
    for hid in sorted(households):
        pts = points_of(hid)
        home = home_of(pts)
        found[hid] = save(hid, find_trips(pts), (home.place or {}).get("cc", "") if home else "")
    print(json.dumps({"level": "info", "msg": "trips", "found": found}))
    return found


def list_trips(household: str) -> list[dict]:
    """Newest first."""
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"TRIPS#{household}"), ScanIndexForward=False)
    return sorted(rows, key=lambda r: r["sk"], reverse=True)


def get_trip(household: str, trip_id: str) -> dict | None:
    return next((r for r in list_trips(household) if r["id"] == trip_id), None)
