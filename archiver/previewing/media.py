"""Everything read from one asset's files: the picture to preview, and what it shows (length, place, camera, types)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image
from pillow_heif import register_heif_opener

from previewing.exif import exif_info, exif_tags
from previewing.settings import IMAGE_EXT, VIDEO_EXT
from previewing.video import frame_rate, video_frame, video_info

register_heif_opener()  # HEIC photos open like any other image
Image.MAX_IMAGE_PIXELS = 300_000_000
SLOMO_FPS = 100  # filmed at 120/240 fps


@dataclass
class Media:
    image: Image.Image
    duration: float | None = None
    gps: dict | None = None
    camera: str | None = None
    tags: set[str] = field(default_factory=set)


def read_media(primary: Path, kind: str, paths: list[Path], tags: list[str] | None) -> Media:
    if kind == "video":
        return _video(primary, set(tags or []))
    m = _photo(primary, paths, set(tags or []))
    if kind == "live":
        mov = next(p for p in paths if p.suffix.lower() in VIDEO_EXT)
        m.duration, _ = video_info(mov)
    return m


def _video(path: Path, tags: set[str]) -> Media:
    duration, gps = video_info(path)
    if (frame_rate(path) or 0) >= SLOMO_FPS:
        tags.add("slomo")
    return Media(video_frame(path), duration, gps, None, tags)


def _photo(primary: Path, paths: list[Path], tags: set[str]) -> Media:
    img = Image.open(primary)
    gps, camera = exif_info(img)
    tags |= exif_tags(img)
    # edited versions often lack EXIF: fall back to the original's
    for other in (p for p in paths if p != primary and p.suffix.lower() in IMAGE_EXT):
        if gps and camera:
            break
        try:
            with Image.open(other) as o:
                g2, c2 = exif_info(o)
                tags |= exif_tags(o)
            gps, camera = gps or g2, camera or c2
        except Exception:  # noqa: BLE001, S112 - metadata is best effort
            continue
    return Media(img, None, gps, camera, tags)
