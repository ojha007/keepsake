"""What iCloud's photo records become: an `Asset` (one photo or video) with its files (`Version`s) and media types.

Each asset has up to three files ("versions"):
  original  the photo or video as taken                       IMG_0665.HEIC
  adjusted  the edited version, if it was edited               IMG_0665-adjusted.JPEG
  live      a Live Photo's short video                         IMG_0665_HEVC.MOV (or IMG_0665.MOV for JPEG photos)
Files go in a YYYY/MM folder by capture date (UTC), the same layout icloudpd used, so the existing archive lines up.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

UNSAFE = re.compile(r"[\x00-\x1f/\\:*?\"<>|]+")


@dataclass(slots=True)
class Version:
    kind: str            # original | adjusted | live
    name: str            # file name in the archive
    size: int
    url: str | None
    fingerprint: str | None = None


@dataclass(slots=True)
class Asset:
    id: str
    filename: str
    created: datetime    # capture date, UTC
    kind: str            # photo | live | video
    versions: list[Version] = field(default_factory=list)
    tags: set[str] = field(default_factory=set)  # Apple's media types: screenshots, bursts, panoramas, ...
    _raw: object = None  # the pyicloud PhotoAsset (for downloading and deleting)

    @property
    def month(self) -> str:
        return self.created.strftime("%Y/%m")

    @property
    def date(self) -> str:
        return self.created.strftime("%Y-%m-%d")

    @property
    def size(self) -> int:
        return sum(v.size for v in self.versions)


# Apple's smart albums that become Keepsake collections (Videos and Live Photos come from the files themselves)
SMART_ALBUMS = {"Panoramas": "panoramas", "Slo-mo": "slomo", "Time-lapse": "timelapse", "Screenshots": "screenshots"}
SCREENSHOT_SUBTYPE = 3  # assetSubtypeV2 of a screenshot (the value pyicloud itself uses)


def record_tags(p) -> set[str]:
    """Media types written on the asset record itself."""
    from pyicloud.services.photos_cloudkit.mappers import record_field_value

    tags: set[str] = set()
    rec = getattr(p, "asset_record", None)
    if rec is None:
        return tags
    try:
        if record_field_value(rec, "assetSubtypeV2") == SCREENSHOT_SUBTYPE:
            tags.add("screenshots")
        if record_field_value(rec, "burstId"):
            tags.add("bursts")
    except Exception:  # noqa: BLE001 - media types are nice to have
        pass
    return tags


def clean_name(name: str) -> str:
    name = UNSAFE.sub("_", name).strip(" .") or "file"
    return name[:200]


def version_names(filename: str, original_name: str, adjusted_name: str | None, has_live: bool) -> dict[str, str]:
    """File names for an asset's versions (see the module docstring)."""
    stem, ext = os.path.splitext(clean_name(original_name or filename))
    names = {"original": f"{stem}{ext}"}
    if adjusted_name:
        names["adjusted"] = f"{stem}-adjusted{os.path.splitext(adjusted_name)[1] or '.JPEG'}"
    if has_live:
        names["live"] = f"{stem}_HEVC.MOV" if ext.lower() in (".heic", ".heif") else f"{stem}.MOV"
    return names


def to_asset(p) -> Asset:
    """Turn a pyicloud PhotoAsset into an Asset."""
    from pyicloud.services.photos_cloudkit.mappers import build_photo_resource

    res = p.resources
    original = res.get("original")
    adjusted = None
    if p.item_type != "movie":  # the edited full-size version isn't in pyicloud's default list
        adjusted = build_photo_resource(key="adjusted", prefix="resJPEGFull", master_record=p.master_record,
                                        filename=p.filename, item_type_extensions=p.FILE_TYPE_EXTENSIONS,
                                        is_live_photo=False, item_type_lookup=p.ITEM_TYPES)
        if adjusted and (not adjusted.url or not adjusted.size):
            adjusted = None
    live = res.get("original_video") if p.is_live_photo else None
    names = version_names(p.filename, original.filename if original else p.filename,
                          adjusted.filename if adjusted else None, live is not None)
    created = p.asset_date
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    a = Asset(id=p.id, filename=p.filename, created=created.astimezone(timezone.utc),
              kind="video" if p.item_type == "movie" else ("live" if live else "photo"), tags=record_tags(p), _raw=p)
    for kind, r in (("original", original), ("adjusted", adjusted), ("live", live)):
        if r is not None and r.url:
            a.versions.append(Version(kind, names[kind], int(r.size or 0), r.url, r.checksum))
    return a
