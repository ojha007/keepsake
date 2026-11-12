"""Apple's media types (Panoramas, Screenshots, Selfies, ...) for the app's collections."""
from __future__ import annotations

from archiving.ledger_book import Book, archived_names
from archiving.logs import log
from archiving.names import item_id


def read_tags(cloud, assets, progress) -> None:
    """Add each asset's media types to a.tags (when the iCloud client can read them)."""
    smart = getattr(cloud, "smart_tags", None)
    if smart is None:
        return
    progress.say("Reading Apple's media types")
    try:
        found = smart()
    except Exception as e:  # noqa: BLE001 - nice to have
        log.warning("couldn't read Apple's media types: %s", e)
        return
    for a in assets:
        a.tags |= found.get(a.id, set())


def save_tags(cfg, store, book: Book, assets) -> None:
    """Media types of photos already in Keepsake, by item, for the indexer to file into collections
    (photos archived from now on carry them in their own item file)."""
    tags = {}
    for a in assets:
        row = book.get(a.id)
        rels = archived_names(row)
        if a.tags and rels and not row.get("erased_at"):
            tags[item_id(cfg.prefix, rels)] = sorted(a.tags)
    try:
        if store.put_json(f"{cfg.prefix}/meta/apple.tags.json", {"v": 1, "items": tags}):
            log.info("Saved Apple's media types for %s photos and videos", f"{len(tags):,}")
    except Exception as e:  # noqa: BLE001
        log.warning("couldn't save Apple's media types: %s", e)
