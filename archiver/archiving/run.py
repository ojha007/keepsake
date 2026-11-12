"""One archive run, start to finish (the iCloud client is already connected)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from archiving.batches import Batches
from archiving.config import PREVIEWS_VERSION, Config
from archiving.errors import EXIT_INCOMPLETE, Fail
from archiving.free_up import FreeUp, mark_gone
from archiving.ledger_book import Book
from archiving.logs import log
from archiving.previews import make_previews
from archiving.progress import Progress
from archiving.selection import Selector
from archiving.survey import survey


class Run:
    def __init__(self, cfg: Config, cloud, store, st, ledger_mod):
        self.cfg, self.cloud, self.store, self.st = cfg, cloud, store, st
        self.book = Book(cfg, ledger_mod)
        self.progress = Progress(st)
        self.failed: list[str] = []  # asset IDs that couldn't be archived this time
        self.new_files = 0
        self.new_bytes = 0

    @property
    def manifest(self) -> list[dict]:
        return self.book.manifest

    def flush(self) -> None:
        self.book.flush()

    def previews(self, staging: Path, groups: list[dict], recent: bool) -> None:
        make_previews(self.cfg, self.store, staging, groups, recent)

    def run(self) -> str:
        """Returns the summary shown in the app."""
        assets, index = survey(self)
        pick = Selector(self.cfg, self.book)
        old, recent = pick.to_archive(assets), pick.to_preview(assets)
        self.progress.total = len(old)
        log.info("To archive: %s photos and videos (%.1f GB)", f"{len(old):,}", sum(a.size for a in old) / 1e9)
        Batches(self, index, recent=False).process(old)
        if recent:
            log.info("Adding %s recent photos to the app (previews only)", f"{len(recent):,}")
            self.progress.total += len(recent)
            Batches(self, index, recent=True).process(recent)
        mark_gone(self.book, assets)
        removed = FreeUp(self.cfg, self.cloud, self.store, self.book, self.progress, pick.is_old).run(assets) if self.cfg.delete else 0
        self.st.set_fields(ledger=self.book.stats(), previews_version=PREVIEWS_VERSION,
                           recent_synced=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        summary = self._summary(removed)
        if self.failed:
            raise Fail(EXIT_INCOMPLETE, f"{len(self.failed)} item(s) couldn't be downloaded and stay in iCloud; "
                       f"they'll be retried next run. {summary}")
        return summary

    def _summary(self, removed: int) -> str:
        parts = [f"Archived {self.new_files:,} new files ({self.new_bytes / 1e9:.1f} GB)" if self.new_files else "Nothing new to archive"]
        if removed:
            parts.append(f"moved {removed:,} old photos to iCloud's Recently Deleted (kept there for 30 days)")
        elif not self.cfg.delete:
            parts.append("nothing removed from iCloud yet (turn on 'Free up iCloud space' when you're happy)")
        return "; ".join(parts) + "."
