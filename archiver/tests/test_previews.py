"""make_previews.exif_tags: media types from a photo's own metadata."""
import os
import sys

import pytest

pytest.importorskip("pillow_heif")
from PIL import Image  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import make_previews  # noqa: E402


def photo(tmp_path, name, lens=None, comment=None):
    img = Image.new("RGB", (40, 30), "white")
    exif = Image.Exif()
    sub = {}
    if lens:
        sub[0xA434] = lens
    if comment:
        sub[0x9286] = comment
    if sub:
        exif[0x8769] = sub
    path = tmp_path / name
    img.save(path, exif=exif)
    return Image.open(path)


def test_selfies_and_screenshots_from_exif(tmp_path):
    assert make_previews.exif_tags(photo(tmp_path, "a.jpg", lens="iPhone 15 Pro front camera 2.69mm f/1.9")) == {"selfies"}
    assert make_previews.exif_tags(photo(tmp_path, "b.jpg", lens="iPhone 15 Pro back triple camera 6.86mm f/1.78")) == set()
    assert make_previews.exif_tags(photo(tmp_path, "c.png", comment=b"Screenshot")) == {"screenshots"}
    assert make_previews.exif_tags(photo(tmp_path, "d.jpg")) == set()
