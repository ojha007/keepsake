"""File names: matching the names icloudpd gave, which file an asset is shown by, and the item ID it becomes."""
from __future__ import annotations

import hashlib
import os
import re

DEDUP = re.compile(r"-\d{3,}$")  # icloudpd's "-<size>" on name clashes
SUFFIXES = re.compile(r"(-adjusted|-alternative|_HEVC)$", re.IGNORECASE)
IMAGE_EXT = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".webp", ".dng"}


def norm_stem(name: str) -> str:
    """IMG_0001-adjusted-1234.HEIC -> img_0001: what's left once icloudpd's additions are gone."""
    stem = os.path.splitext(name)[0]
    return SUFFIXES.sub("", DEDUP.sub("", stem)).lower()


def tagged(name: str, tag: str) -> str:
    """IMG_1.HEIC -> IMG_1-<tag>.HEIC, keeping -adjusted / _HEVC at the end so previews still group the files."""
    stem, ext = os.path.splitext(name)
    m = SUFFIXES.search(stem)
    if m:
        return f"{stem[:m.start()]}-{tag}{m.group(0)}{ext}"
    return f"{stem}-{tag}{ext}"


def primary_rel(rels: list[str]) -> str:
    """The file make_previews.py shows for an asset (same rule as its pick_primary): the edited photo, then a
    non-HEIC one, then by name; a video's only file otherwise."""
    images = [r for r in rels if os.path.splitext(r)[1].lower() in IMAGE_EXT]
    if images:
        return min(images, key=lambda r: ("-adjusted" not in os.path.splitext(os.path.basename(r))[0].lower(),
                                             os.path.splitext(r)[1].lower() in {".heic", ".heif"}, os.path.basename(r)))
    return rels[0]


def item_id(prefix: str, rels: list[str]) -> str:
    """The Keepsake item an asset's files became (make_previews.py names items after the primary file)."""
    return hashlib.sha1(f"{prefix}/{primary_rel(rels)}".encode()).hexdigest()[:20]
