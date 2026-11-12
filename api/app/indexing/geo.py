"""The map index."""
from __future__ import annotations


def geo_fields(item: dict) -> dict:
    """Photos with a location go into the map index (gsi3); others stay out of it (sparse index)."""
    gps = item.get("gps")
    if not gps or gps.get("lat") is None or gps.get("lon") is None:
        return {}
    return {"lat": gps["lat"], "lon": gps["lon"], "gsi3pk": f"GEO#{item['household']}", "gsi3sk": f"{item['taken_at']}#{item['id']}"}
