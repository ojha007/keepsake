"""Downloading a batch from iCloud into the staging folder, a few at a time."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from archiving.archive_index import ArchiveIndex
from archiving.ledger_book import Book
from archiving.logs import log
from archiving.plan import plan_paths

LINK_CHUNK = 40  # assets per download-link refresh (Apple's links expire after a few minutes)
PARALLEL = 3


@dataclass
class Fetched:
    """One downloaded asset: its ledger row (as it was), where its files go, and {kind: (version, rel, sha256)}."""
    asset: object
    row: dict
    paths: dict[str, str]
    got: dict[str, tuple] = field(default_factory=dict)


class Downloader:
    def __init__(self, cloud, book: Book, index: ArchiveIndex, failed: list[str]):
        self.cloud, self.book, self.index, self.failed = cloud, book, index, failed

    def batch(self, batch: list, staging: Path, on_chunk) -> list[Fetched]:
        """Download every file of the batch's assets. A file that fails is logged and its asset skipped (and
        retried next run); on_chunk(done) after each chunk."""
        ready, done = [], 0
        for start in range(0, len(batch), LINK_CHUNK):
            chunk = batch[start:start + LINK_CHUNK]
            self.cloud.refresh(chunk)  # fresh links, just before they're used
            # names are decided (and claimed) one asset at a time before any download starts, so two photos with
            # the same name never download into the same file
            plans = [self._plan(a) for a in chunk]
            with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
                for f, fut in zip(plans, [pool.submit(self._fetch, f, staging) for f in plans], strict=True):
                    done += 1
                    try:
                        ready.append(fut.result())
                    except Exception as e:  # noqa: BLE001 - one bad file mustn't stop the batch
                        log.warning("couldn't download %s (%s): %s", f.asset.filename, f.asset.date, e)
                        self.failed.append(f.asset.id)
            on_chunk(done)
        return ready

    def _plan(self, a) -> Fetched:
        row = self.book.get(a.id) or {"sk": a.id}
        return Fetched(a, row, plan_paths(a, row, self.index))

    def _fetch(self, f: Fetched, staging: Path) -> Fetched:
        a = f.asset
        taken = a.created.timestamp()
        for v in a.versions:
            dest = str(staging / f.paths[v.kind])
            sha = self.cloud.download(v, dest, on_retry=lambda a=a: self.cloud.refresh([a]))
            os.utime(dest, (taken, taken))  # the file's date = when it was taken: make_previews.py reads it
            f.got[v.kind] = (v, f.paths[v.kind], sha)
        return f
