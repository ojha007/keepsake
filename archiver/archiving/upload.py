"""Uploading a batch's originals to the archive (each verified, and tagged with its Apple asset ID)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from archiving.archive_index import ArchiveIndex
from archiving.download import Fetched

PARALLEL = 4


def upload_originals(cfg, store, staging: Path, ready: list[Fetched], index: ArchiveIndex) -> tuple[int, int]:
    """Returns (files, bytes) uploaded. Files already archived (previews being redone) are skipped."""
    uploads = []
    for f in ready:
        have = f.row.get("files") or {}
        for kind, (v, rel, sha) in f.got.items():
            if kind in have or index.photos.get(rel) == v.size:
                continue
            uploads.append((staging / rel, cfg.photo_key(rel), {"Metadata": {"sha256": sha, "icloud-asset": f.asset.id[:200]}}))
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        list(pool.map(lambda u: store.put(u[0], u[1], cfg.storage_class, u[2]), uploads))
    return len(uploads), sum(path.stat().st_size for path, _, _ in uploads)
