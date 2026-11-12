"""Hiding, deleting and recovering photos (one rule set for the web request and the background job)."""
from __future__ import annotations

from collections.abc import Callable

import store
from services import places
from services.places import HIDDEN, LIBRARY, TRASH

SYNC_LIMIT = 20  # more photos than this are moved by a background job, so the request stays quick


def _target(action: str) -> Callable[[dict], str | None]:
    """For each action: where a photo goes from where it is now (None = leave it)."""
    return {
        "hide": lambda it: HIDDEN if places.place(it) == LIBRARY else None,
        "unhide": lambda it: LIBRARY if places.place(it) == HIDDEN else None,
        "delete": lambda it: TRASH if places.place(it) in (LIBRARY, HIDDEN) else None,
        "recover": lambda it: (HIDDEN if it.get("hidden") else LIBRARY) if places.place(it) == TRASH else None,
    }[action]


ACTIONS = ("hide", "unhide", "delete", "recover")
ADMIN_ACTIONS = ("delete", "recover")


def apply(household: str, item_ids: list[str], action: str) -> int:
    """Move this household's photos for `action`; returns how many moved."""
    target = _target(action)
    found = store.batch_get_items(item_ids)
    moved = 0
    for i in item_ids:
        it = found.get(i)
        if not it or it.get("household") != household:
            continue
        to = target(it)
        moved += bool(to and places.move(it, to))
    return moved


def move_photos(job: dict) -> dict:
    """A big hide / unhide / delete / recover batch (queued by the web request)."""
    return {"moved": apply(job["household"], job["item_ids"], job["action"])}
