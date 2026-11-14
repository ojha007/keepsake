"""Freeing up iCloud space: moving assets to iCloud's Recently Deleted, one Apple asset ID at a time, and only when
every file is in the ledger AND still in S3 at the right size (checked again right before). Assets deleted in
Keepsake for good are removed from iCloud too. Also notices assets deleted on a phone."""
from __future__ import annotations

import time

from archiving.errors import EXIT_DELETE, Fail
from archiving.ledger_book import Book
from archiving.logs import log

GIVE_UP_AFTER = 5  # failed deletions
SAVE_EVERY = 50


class FreeUp:
    def __init__(self, cfg, cloud, store, book: Book, progress, is_old):
        self.cfg, self.cloud, self.store, self.book, self.progress, self.is_old = cfg, cloud, store, book, progress, is_old

    def run(self, assets) -> int:
        """Returns how many were moved to Recently Deleted."""
        candidates = [a for a in assets if self._erased(a) or self._safely_archived(a)]
        if not candidates:
            return 0
        log.info("Freeing up iCloud space: %s old photos and videos are safely archived", f"{len(candidates):,}")
        deleted, errors = 0, 0
        for n, a in enumerate(candidates, 1):
            bad = [] if self._erased(a) else self._bad_copies(a)
            if bad:
                self._archive_again(a, bad)
                continue
            try:
                self.cloud.delete(a)
            except Exception as e:  # noqa: BLE001
                errors += 1
                log.warning("couldn't remove %s from iCloud: %s", a.filename, e)
                if errors >= GIVE_UP_AFTER:
                    self.book.flush()
                    raise Fail(EXIT_DELETE, f"removing photos from iCloud kept failing ({e}). {deleted} were removed.") from e
                continue
            self.book.update(a.id, deleted_at=int(time.time()))
            deleted += 1
            if n % SAVE_EVERY == 0:
                self.book.flush()
                self.progress.say(f"Freeing up iCloud space ({n:,} of {len(candidates):,})")
        self.book.flush()
        return deleted

    def _erased(self, a) -> bool:
        """Deleted in Keepsake for good, still in iCloud."""
        row = self.book.get(a.id)
        return bool(row.get("erased_at")) and not row.get("deleted_at")

    def _safely_archived(self, a) -> bool:
        row = self.book.get(a.id)
        files = row.get("files") or {}
        return (self.is_old(a) and bool(row.get("archived_at")) and not row.get("deleted_at")
                and all(v.kind in files and int(files[v.kind]["size"]) == v.size for v in a.versions)
                and row.get("previews_version", 0) >= 1)

    def _bad_copies(self, a) -> list[tuple[str, dict, int | None]]:
        """[(version kind, ledger file, size in S3)] for archived files that aren't in S3 at the size archived."""
        bad = []
        for kind, f in self.book.get(a.id)["files"].items():
            found = self.store.size(self.cfg.photo_key(f["key"]))
            if found != int(f["size"]):
                bad.append((kind, f, found))
        return bad

    def _archive_again(self, a, bad: list[tuple[str, dict, int | None]]) -> None:
        """Keep it in iCloud, and forget those files so the next run downloads them again (under a name of their
        own if another photo has the name now: usually two photos called FullSizeRender.heic or IMG_0092.MOV in
        the same month, archived before November 2026, when one could overwrite the other)."""
        for kind, f, found in bad:
            log.warning("not removing %s from iCloud: the archive has %s under %s, not its %s bytes; archiving it "
                        "again next run", a.filename, "nothing" if found is None else f"{found:,} bytes", f["key"], f"{int(f['size']):,}")
        gone = {kind for kind, _, _ in bad}
        row = self.book.get(a.id)
        self.book.update(a.id, files={k: f for k, f in row["files"].items() if k not in gone},
                         paths={k: r for k, r in (row.get("paths") or {}).items() if k not in gone})


def mark_gone(book: Book, assets) -> None:
    """Archived assets no longer in iCloud (deleted on a phone, etc.): note when they were first missing."""
    present = {a.id for a in assets}
    for aid, row in list(book.rows.items()):
        if row.get("archived_at") and not row.get("deleted_at") and not row.get("gone_at") and aid not in present:
            book.update(aid, gone_at=int(time.time()))
    book.flush()
