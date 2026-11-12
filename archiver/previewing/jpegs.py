"""The preview (viewer, AI) and thumbnail (grids) JPEGs."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from previewing.settings import PREVIEW_PX, THUMB_PX


def save_jpegs(img: Image.Image, preview: Path, thumb: Path) -> Image.Image:
    """Save preview + thumbnail; return the upright RGB preview image."""
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((PREVIEW_PX, PREVIEW_PX), Image.Resampling.LANCZOS)
    preview.parent.mkdir(parents=True, exist_ok=True)
    img.save(preview, "JPEG", quality=82, optimize=True, progressive=True)
    small = img.copy()
    small.thumbnail((THUMB_PX, THUMB_PX), Image.Resampling.LANCZOS)
    thumb.parent.mkdir(parents=True, exist_ok=True)
    small.save(thumb, "JPEG", quality=75, optimize=True, progressive=True)
    return img
