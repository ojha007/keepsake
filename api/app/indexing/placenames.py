"""Place names from coordinates, offline: the nearest town (data/places.tsv.gz, every place with 1,000+ people, from
GeoNames, CC BY 4.0) and its country. No paid service, and nothing leaves AWS.

    place_of(27.7, 85.3)  -> {"city": "Kathmandu", "region": "Central Region", "country": "Nepal", "cc": "NP"}
    place_keys(place)     -> {"in:np", "in:np:kathmandu"}   the collections a photo taken there is filed in
"""
from __future__ import annotations

import gzip
import math
import re
import unicodedata
from functools import cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
CELL = 1.0         # degrees: the lookup grid
NEAR_KM = 40       # a town at most this far away is where the photo was taken
COUNTRY_KM = 250   # further than this from any town (at sea, in the wilderness): no place at all
PREFIX = "in:"


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(min(1.0, math.sqrt(a)))


@cache
def countries() -> dict[str, str]:
    out = {}
    for line in (DATA / "countries.tsv").read_text(encoding="utf-8").splitlines():
        cc, _, name = line.partition("\t")
        out[cc] = name
    return out


@cache
def _grid() -> dict[tuple[int, int], list[tuple[float, float, str, str, str]]]:
    grid: dict[tuple[int, int], list] = {}
    with gzip.open(DATA / "places.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            lat, lon, name, region, cc = line.rstrip("\n").split("\t")
            la, lo = float(lat), float(lon)
            grid.setdefault(_cell(la, lo), []).append((la, lo, name, region, cc))
    return grid


def _cell(lat: float, lon: float) -> tuple[int, int]:
    return math.floor(lat / CELL), math.floor(lon / CELL)


def nearest(lat: float, lon: float) -> tuple[float, tuple] | None:
    """(km, (lat, lon, name, region, cc)) of the nearest town within COUNTRY_KM, looking a ring of cells further
    out until one is found."""
    grid, (cy, cx) = _grid(), _cell(lat, lon)
    best = None
    for ring in range(4):
        for dy in range(-ring, ring + 1):
            for dx in range(-ring, ring + 1):
                if max(abs(dy), abs(dx)) != ring:
                    continue
                for town in grid.get((cy + dy, (cx + dx + 180) % 360 - 180), ()):
                    d = distance_km(lat, lon, town[0], town[1])
                    if best is None or d < best[0]:
                        best = (d, town)
        if best and best[0] <= ring * CELL * 111 * math.cos(math.radians(min(abs(lat), 80))):
            break  # nothing in a further ring can be closer
    return best if best and best[0] <= COUNTRY_KM else None


def place_of(lat: float | None, lon: float | None) -> dict | None:
    if lat is None or lon is None:
        return None
    found = nearest(float(lat), float(lon))
    if not found:
        return None
    km, (_, _, name, region, cc) = found
    place = {"country": countries().get(cc, cc), "cc": cc}
    if km <= NEAR_KM:
        place.update(city=name, region=region)
    return place


def slug(name: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")


def place_keys(place: dict | None) -> dict[str, str]:
    """{collection key: display name} for a photo's place: its country, and its town if it has one."""
    if not place or not place.get("cc"):
        return {}
    cc = place["cc"].lower()
    out = {f"{PREFIX}{cc}": place["country"]}
    if place.get("city"):
        out[f"{PREFIX}{cc}:{slug(place['city'])}"] = place["city"]
    return out


def label(place: dict | None) -> str:
    """"Pokhara, Nepal", or "Nepal"."""
    if not place:
        return ""
    return ", ".join(x for x in (place.get("city"), place.get("country")) if x)
