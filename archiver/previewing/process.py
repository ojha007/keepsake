"""One asset, start to finish: read it, save the preview and thumbnail, analyse it, make a playable video copy,
and write its item file."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from previewing.files import pick_primary
from previewing.item import build_item, write_item
from previewing.jpegs import save_jpegs
from previewing.media import read_media
from previewing.settings import ANALYZE, VIDEO_EXT, VIDEO_PREVIEWS
from previewing.video import video_preview


def process(staging: str, out: str, household: str, member: str, files: list[str],
            tags: list[str] | None = None) -> tuple[str, str | None]:
    """Returns (the primary file's rel path, an error or None). A file that can't be decoded is skipped
    (its original is still archived)."""
    paths = [Path(f) for f in files]
    primary, kind = pick_primary(paths)
    rel = primary.relative_to(staging).as_posix()
    try:
        media = read_media(primary, kind, paths, tags)
        upright = save_jpegs(media.image, Path(out, "previews", rel + ".jpg"), Path(out, "thumbs", rel + ".jpg"))
    except Exception as e:  # noqa: BLE001
        return rel, f"{type(e).__name__}: {e}"
    prefix = f"households/{household}/{member}"
    item = build_item(staging=staging, prefix=prefix, household=household, member=member, kind=kind, rel=rel, paths=paths,
                      media=media, size=upright.size, video_key=_video_copy(out, prefix, rel, kind, primary, paths),
                      analysis=_analyse(upright, rel))
    write_item(out, item)
    return rel, None


def _analyse(upright: Image.Image, rel: str) -> dict:
    """Scene embedding and faces, for search and People (analyze.py)."""
    if not ANALYZE:
        return {}
    try:
        from analyze import EMBED_MODEL, analyze
        return {**analyze(upright), "model": EMBED_MODEL}
    except Exception as e:  # noqa: BLE001 - item is still archived and browsable, just not searchable
        print(f"analysis skipped: {rel}: {type(e).__name__}: {e}", flush=True)
        return {}


def _video_copy(out: str, prefix: str, rel: str, kind: str, primary: Path, paths: list[Path]) -> str | None:
    """The playable copy of a video or Live Photo, and its S3 key."""
    if not VIDEO_PREVIEWS or kind not in ("video", "live"):
        return None
    src = primary if kind == "video" else next(p for p in paths if p.suffix.lower() in VIDEO_EXT)
    if video_preview(src, Path(out, "videos", rel + ".mp4"), live=kind == "live"):
        return f"{prefix}/videos/{rel}.mp4"
    return None
