"""Collections, like Apple's Media Types (Videos, Selfies, Panoramas, ...): which an item is in, one small row per
collection (newest first) and a count per account."""
from __future__ import annotations

import store
from indexing.placenames import PREFIX, place_keys


COLLECTIONS = ("videos", "selfies", "live", "portrait", "panoramas", "timelapse", "slomo", "bursts", "screenshots", "raw")
RAW_EXT = (".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2")
PANORAMA_RATIO = 2.4  # wider (or taller) than this is a panorama, for photos archived without Apple's tag


def collections_of(item: dict) -> set[str]:
    """Which collections an item belongs in: Apple's and the photo's own media types (item["tags"]),
    plus what the files show (videos, Live Photos, RAW, very wide photos, PNGs without a camera).
    Hidden and deleted photos are in none (they're out of the library until they come back)."""
    if not str(item.get("gsi1pk") or "TL#").startswith("TL#"):
        return set()
    out = {t for t in item.get("tags") or [] if t in COLLECTIONS}
    kind = item.get("type")
    if kind == "video":
        out.add("videos")
    elif kind == "live":
        out.add("live")
    w, h = float(item.get("width") or 0), float(item.get("height") or 0)
    if kind != "video" and min(w, h) > 0 and max(w, h) / min(w, h) >= PANORAMA_RATIO:
        out.add("panoramas")
    if any(f["key"].lower().endswith(RAW_EXT) for f in item.get("files") or []):
        out.add("raw")
    if (item.get("primary") or "").lower().endswith(".png") and not item.get("camera"):
        out.add("screenshots")
    out |= set(place_keys(item.get("place")))  # where it was taken: "in:np", "in:np:pokhara"
    return out


def coll_key(item: dict, c: str) -> dict:
    return {"pk": f"COLL#{item['household']}#{c}", "sk": f"{item['taken_at']}#{item['id']}"}


def set_collections(item: dict, new: set[str]) -> bool:
    """File the item into exactly these collections (one small row per collection, newest first, and a
    count per account). Returns whether anything changed."""
    old = set(item.get("collections") or [])
    if old == new and "collections" in item:
        return False
    hid, member, t = item["household"], item["member"], store.table()
    for c in new - old:
        t.put_item(Item={**coll_key(item, c), "item_id": item["id"], "member": member})
        count_collection(hid, member, c, 1)
    name_places(hid, {c: n for c, n in place_keys(item.get("place")).items() if c in new - old})
    for c in old - new:
        t.delete_item(Key=coll_key(item, c))
        count_collection(hid, member, c, -1)
    t.update_item(Key={"pk": f"ITEM#{item['id']}", "sk": "META"}, UpdateExpression="SET collections = :c",
                  ExpressionAttributeValues={":c": sorted(new)})
    item["collections"] = sorted(new)
    return True


def count_collection(hid: str, member: str, c: str, n: int) -> None:
    store.table().update_item(Key={"pk": f"COLLS#{hid}", "sk": f"{member}#{c}"},
                        UpdateExpression="ADD #c :n", ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": n})


def name_places(hid: str, names: dict[str, str]) -> None:
    """Remember the display name of each place a household has photos from (for searches and suggestions)."""
    with store.table().batch_writer(overwrite_by_pkeys=["pk", "sk"]) as w:
        for key, name in names.items():
            if key.startswith(PREFIX):
                w.put_item(Item={"pk": f"PLACENAMES#{hid}", "sk": key, "name": name})
