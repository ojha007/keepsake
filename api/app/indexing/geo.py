"""The map index, and where a photo was taken."""
from __future__ import annotations

from indexing.placenames import place_of


def geo_fields(item: dict) -> dict:
    """Photos with a location go into the map index (gsi3); others stay out of it (sparse index). They also get the
    place they were taken (town and country), for place names, searches like "Pokhara 2023", and trips."""
    gps = item.get("gps")
    if not gps or gps.get("lat") is None or gps.get("lon") is None:
        return {}
    out = {"lat": gps["lat"], "lon": gps["lon"], "gsi3pk": f"GEO#{item['household']}", "gsi3sk": f"{item['taken_at']}#{item['id']}"}
    place = item.get("place") or place_of(gps["lat"], gps["lon"])
    if place:
        out["place"] = place
    return out
