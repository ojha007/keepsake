"""Assets icloudpd archived before the ledger existed: matched to their files in S3 by month folder, name and exact
size, and recorded in the ledger, so nothing is uploaded twice."""
from __future__ import annotations

import time

from archiving.archive_index import ArchiveIndex
from archiving.ledger_book import Book
from archiving.logs import log


def adopt(assets, book: Book, index: ArchiveIndex, previews_done: int) -> int:
    adopted = 0
    for a in assets:
        if book.get(a.id).get("archived_at"):
            continue
        files = {}
        for v in a.versions:
            rel = index.find(a.month, v.name, v.size, alt_name=a.filename)
            if rel:
                index.claim([rel], a.id)
                files[v.kind] = {"key": rel, "size": v.size}
        if "original" in files:
            version = index.previews_version(a.kind, [f["key"] for f in files.values()], previews_done)
            book.update(a.id, filename=a.filename, created=a.created.isoformat(), kind=a.kind, files=files,
                        archived_at=int(time.time()), adopted=True, previews_version=version)
            adopted += 1
    if adopted:
        log.info("Found %s photos and videos already archived earlier; recorded them in the ledger", f"{adopted:,}")
    book.flush()
    return adopted
