"""Which assets a run works on: old ones to archive, recent ones to preview."""
from __future__ import annotations

from archiving.config import PREVIEWS_VERSION
from archiving.ledger_book import Book


class Selector:
    def __init__(self, cfg, book: Book):
        self.cfg, self.book = cfg, book

    def is_old(self, a) -> bool:
        """Older than KEEP_DAYS (and not before ARCHIVE_FROM, if set): its original goes to the archive."""
        return a.date < self.cfg.cutoff and (not self.cfg.archive_from or a.date >= self.cfg.archive_from)

    def to_archive(self, assets) -> list:
        """Old assets not archived yet (or missing a version, or with outdated previews), oldest first."""
        return sorted((a for a in assets if self.is_old(a) and self._needs_archiving(a)), key=lambda a: a.created)

    def to_preview(self, assets) -> list:
        """Recent assets (previews only, originals stay in iCloud) without current previews."""
        if not self.cfg.recent:
            return []
        return [a for a in assets if a.date >= self.cfg.cutoff and self._needs_preview(a)]

    def _needs_archiving(self, a) -> bool:
        row = self.book.get(a.id)
        if row.get("erased_at"):  # deleted in Keepsake for good: never archive or preview it again
            return False
        files = row.get("files") or {}
        if not row.get("archived_at") or any(v.kind not in files for v in a.versions):
            return True
        return row.get("previews_version", 0) < PREVIEWS_VERSION

    def _needs_preview(self, a) -> bool:
        row = self.book.get(a.id)
        if row.get("erased_at") or row.get("archived_at"):
            return False
        return not row.get("recent_at") or row.get("previews_version", 0) < PREVIEWS_VERSION
