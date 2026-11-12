"""Archiving (or, for recent photos, previewing) a list of assets a batch at a time. Each batch fits on the disk and
is finished before the next starts: download, upload the originals, make previews, record it in the ledger."""
from __future__ import annotations

import shutil
import time

from archiving.config import PREVIEWS_VERSION
from archiving.download import Downloader, Fetched
from archiving.errors import EXIT_ICLOUD, Fail
from archiving.logs import log
from archiving.upload import upload_originals


def split(todo: list, max_bytes: int):
    """Consecutive batches of at most max_bytes (an asset bigger than that gets a batch of its own)."""
    batch, size = [], 0
    for a in todo:
        if batch and size + a.size > max_bytes:
            yield batch
            batch, size = [], 0
        batch.append(a)
        size += a.size
    if batch:
        yield batch


class Batches:
    def __init__(self, run, index, recent: bool):
        self.run, self.index, self.recent = run, index, recent
        self.staging = run.cfg.work / ("recent" if recent else "staging")
        self.downloader = Downloader(run.cloud, run.book, index, run.failed)

    def process(self, todo: list) -> None:
        batches = list(split(todo, self.run.cfg.batch_bytes))
        for i, batch in enumerate(batches, 1):
            label = f"{'Recent photos' if self.recent else 'Batch'} {i} of {len(batches)}"
            log.info("%s: %s items (%.1f GB)", label, len(batch), sum(a.size for a in batch) / 1e9)
            shutil.rmtree(self.staging, ignore_errors=True)
            self.staging.mkdir(parents=True)
            self._one(label, batch)
            shutil.rmtree(self.staging, ignore_errors=True)

    def _one(self, label: str, batch: list) -> None:
        say = self.run.progress.say
        say(f"{label}: downloading from iCloud")

        def downloaded(n):
            say(f"{label}: downloading from iCloud ({n} of {len(batch)})")
            log.info("%s: downloaded %s of %s", label, n, len(batch))
        ready = self.downloader.batch(batch, self.staging, downloaded)
        if len(batch) >= 3 and not ready:  # every download failed: iCloud trouble rather than one odd file
            raise Fail(EXIT_ICLOUD, f"downloads from iCloud failed in {label} (see the log). Nothing was deleted.")
        if not ready:
            return
        if not self.recent:  # recent photos' originals stay in iCloud until they're old enough
            say(f"{label}: uploading to the archive")
            files, size = upload_originals(self.run.cfg, self.run.store, self.staging, ready, self.index)
            self.run.new_files += files
            self.run.new_bytes += size
        say(f"{label}: making previews and analysing photos")
        groups = [{"files": [rel for (_, rel, _) in f.got.values()], "tags": sorted(f.asset.tags)} for f in ready]
        self.run.previews(self.staging, groups, self.recent)
        self._record(ready)
        log.info("%s: done", label)
        say(f"{label}: done")

    def _record(self, ready: list[Fetched]) -> None:
        now = int(time.time())
        for f in ready:
            a = f.asset
            row = {**f.row, "sk": a.id, "filename": a.filename, "created": a.created.isoformat(), "kind": a.kind,
                   "paths": f.paths, "previews_version": PREVIEWS_VERSION}
            if self.recent:
                row["recent_at"] = now
            else:
                files = dict(row.get("files") or {})
                for kind, (v, rel, sha) in f.got.items():
                    files[kind] = {"key": rel, "size": v.size, "sha256": sha}
                row.update(files=files, archived_at=row.get("archived_at") or now)
            self.run.book.put(row)
            self.run.progress.done += 1
        self.run.book.flush()
