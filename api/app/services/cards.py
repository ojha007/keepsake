"""Photo cards: what a list of photos sends to the app for each one."""
from __future__ import annotations

from boto3.dynamodb.conditions import Key

import store
from services import places
from services.links import url
from web.http import Request
from indexing.placenames import label


def focus(item: dict) -> list[float] | None:
    """Where the people are (x, y as fractions of the photo), so square thumbnails crop around them.
    Uses the faces found when the photo was archived; tiny background faces are ignored."""
    boxes = [f["box"] for f in item.get("faces") or [] if f.get("box")]
    if not boxes:
        return None

    def area(b):
        return float(b["width"]) * float(b["height"])
    biggest = max(area(b) for b in boxes)
    boxes = [b for b in boxes if area(b) >= biggest / 4]
    x1, y1 = min(float(b["left"]) for b in boxes), min(float(b["top"]) for b in boxes)
    x2 = max(float(b["left"]) + float(b["width"]) for b in boxes)
    y2 = max(float(b["top"]) + float(b["height"]) for b in boxes)
    return [round((x1 + x2) / 2, 3), round((y1 + y2) / 2, 3)]


def people_map(household: str) -> dict[str, dict]:
    return {p["id"]: p for p in store.list_people(household)}


def fav_pk(req: Request) -> str:
    return f"FAV#{req.household}#{req.email}"


def favourites(req: Request) -> set[str]:
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(fav_pk(req)), ProjectionExpression="item_id")
    return {r["item_id"] for r in rows}


def card(item: dict, people: dict[str, dict], favs: set[str] | None = None) -> dict:
    names = [people[p]["name"] for p in item.get("people", []) if p in people and people[p].get("name")]
    return {"id": item["id"], "account": item["member"], "type": item["type"], "taken_at": item["taken_at"],
            "duration": item.get("duration"), "thumb_url": url(item["thumb"]), "preview_url": url(item["preview"]),
            "people": names, "w": item.get("width"), "h": item.get("height"), "archived": item.get("archived", True),
            "fav": item["id"] in favs if favs is not None else False, "focus": focus(item),
            "where": label(item.get("place"))}


class CardMaker:
    """Makes cards for one request (loads the household's people and the user's favourites once)."""

    def __init__(self, req: Request, people: dict | None = None):
        self.people = people if people is not None else people_map(req.household)
        self.favs = favourites(req)

    def one(self, item: dict) -> dict:
        return card(item, self.people, self.favs)

    def many(self, items: list[dict], *, every: bool = False) -> list[dict]:
        """Cards for library photos (hidden and deleted ones are skipped unless every=True)."""
        return [self.one(i) for i in items if every or places.visible(i)]


def cards(req: Request, items: list[dict], people: dict | None = None, *, every: bool = False) -> list[dict]:
    return CardMaker(req, people).many(items, every=every)


def by_rows(req: Request, rows: list[dict], *, key: str = "item_id") -> list[dict]:
    """Cards for link rows (album, favourite, collection...) that point to photos, in the rows' order."""
    found = store.batch_get_items([r[key] for r in rows])
    return cards(req, [found[r[key]] for r in rows if r[key] in found])
