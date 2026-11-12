"""Which files make up each asset (original, edit, Live Photo video), and which one it's shown by."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from previewing.settings import IMAGE_EXT, VIDEO_EXT

STEM_SUFFIXES = re.compile(r"(-adjusted|-alternative|_HEVC)$", re.IGNORECASE)


def listed_groups(staging: str, groups_json: str) -> tuple[dict, dict]:
    """The archiver's list of each asset's files and Apple's media types (groups.json):
    ({key: [paths]}, {key: [tags]}), skipping files that aren't there."""
    listed = [g if isinstance(g, dict) else {"files": g} for g in json.loads(Path(groups_json).read_text())]
    groups = {(str(i), ""): [Path(staging, rel) for rel in g["files"] if Path(staging, rel).is_file()] for i, g in enumerate(listed)}
    tags = {(str(i), ""): g.get("tags") or [] for i, g in enumerate(listed)}
    return {k: v for k, v in groups.items() if v}, tags


def group_files(staging: Path) -> dict[tuple[str, str], list[Path]]:
    """Group originals, edited versions and Live Photo videos of the same asset."""
    groups: dict[tuple[str, str], list[Path]] = defaultdict(list)
    for p in sorted(staging.rglob("*")):
        if p.is_file() and p.suffix.lower() in IMAGE_EXT | VIDEO_EXT:
            stem = STEM_SUFFIXES.sub("", p.stem)
            groups[(str(p.parent), stem.lower())].append(p)
    return groups


def pick_primary(files: list[Path]) -> tuple[Path, str]:
    images = [f for f in files if f.suffix.lower() in IMAGE_EXT]
    videos = [f for f in files if f.suffix.lower() in VIDEO_EXT]
    if images:
        # prefer the edited version, then non-HEIC, then name
        images.sort(key=lambda f: ("-adjusted" not in f.stem.lower(), f.suffix.lower() in {".heic", ".heif"}, f.name))
        return images[0], ("live" if videos else "photo")
    return videos[0], "video"
