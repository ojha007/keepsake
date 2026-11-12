"""Where each of an asset's files goes in the archive."""
from __future__ import annotations

import os
import re

from archiving.archive_index import ArchiveIndex
from archiving.names import tagged


def plan_paths(asset, row: dict, index: ArchiveIndex) -> dict[str, str]:
    """{version kind: rel path under photos/}, claiming those names for the asset. Kept on the ledger row so a photo
    previewed while recent ends up at the same place (and the same Keepsake item) when it's archived.
    Files already archived keep their place; a name another asset has (two photos called IMG_0001.HEIC in one month,
    or a video and a Live Photo's video sharing a name) gets the asset ID added."""
    files = row.get("files") or {}
    planned = row.get("paths") or {}
    out: dict[str, str] = {}
    for v in asset.versions:
        if v.kind in files:
            out[v.kind] = files[v.kind]["key"]
        elif planned.get(v.kind) and index.free_for(planned[v.kind], asset.id):
            out[v.kind] = planned[v.kind]
    fresh = {v.kind: f"{asset.month}/{v.name}" for v in asset.versions if v.kind not in out}
    if any(not index.free_for(rel, asset.id) for rel in fresh.values()):
        tag = re.sub(r"[^A-Za-z0-9]", "", asset.id)[:8] or "x"
        fresh = {k: f"{asset.month}/{tagged(os.path.basename(rel), tag)}" for k, rel in fresh.items()}
    out.update(fresh)
    index.claim(out.values(), asset.id)
    return out
