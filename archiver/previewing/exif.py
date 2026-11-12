"""Location, camera and media types from a photo's own metadata (best effort: missing metadata is normal)."""
from __future__ import annotations

from PIL import Image


def _ratio(v) -> float:
    try:
        return float(v)
    except TypeError:
        return v[0] / v[1]


def exif_info(img: Image.Image) -> tuple[dict | None, str | None]:
    gps, camera = None, None
    try:
        exif = img.getexif()
        model = exif.get(0x0110)
        camera = str(model).strip("\x00 ") if model else None
        g = exif.get_ifd(0x8825)
        if g and 2 in g and 4 in g:
            lat = sum(_ratio(x) / 60**i for i, x in enumerate(g[2]))
            lon = sum(_ratio(x) / 60**i for i, x in enumerate(g[4]))
            if str(g.get(1, "N")).upper().startswith("S"):
                lat = -lat
            if str(g.get(3, "E")).upper().startswith("W"):
                lon = -lon
            if abs(lat) > 0.0001 or abs(lon) > 0.0001:
                gps = {"lat": round(lat, 6), "lon": round(lon, 6)}
    except Exception:  # noqa: BLE001 - metadata is best-effort
        pass
    return gps, camera


def exif_tags(img: Image.Image) -> set[str]:
    """Media types the photo's own metadata reveals: selfies (front camera), screenshots, portraits (depth map)."""
    tags: set[str] = set()
    try:
        exif = img.getexif()
        sub = exif.get_ifd(0x8769)
        lens = str(sub.get(0xA434, "")).lower()
        if "front" in lens:
            tags.add("selfies")
        comment = sub.get(0x9286, b"")
        if b"screenshot" in (comment if isinstance(comment, bytes) else str(comment).encode()).lower():
            tags.add("screenshots")
        if img.info.get("depth_images"):
            tags.add("portrait")
    except Exception:  # noqa: BLE001 - metadata is best-effort
        pass
    return tags
