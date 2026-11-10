#!/usr/bin/env python3
"""Make web previews + search metadata for the photos/videos in a staging folder.

    make_previews.py <staging_dir> <out_dir> <household_id> <account_id> [groups.json]

groups.json (from archive.py) lists which files belong to each asset, with Apple's media types
([{"files": [...], "tags": [...]}], or plain lists of files); without it, files are grouped by name.

For every item (a photo, a Live Photo = image + _HEVC.MOV, or a video) it writes:
    <out>/previews/<rel>.jpg       1600px JPEG for the viewer and for AI indexing
    <out>/thumbs/<rel>.jpg         480px JPEG for grids
    <out>/videos/<rel>.mp4         small H.264 copy of videos and Live Photos, to play in the browser
    <out>/items/<id>.item.json     metadata; uploading it triggers search indexing
<rel> is the primary file's path inside staging, so it lines up with households/<hh>/<account>/photos/<rel>.
Files that can't be decoded are logged and skipped (their originals are still archived).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
Image.MAX_IMAGE_PIXELS = 300_000_000

PREVIEW_PX, THUMB_PX = 1600, 480
ANALYZE = os.environ.get("ANALYZE_ENABLED", "true") == "true"
VIDEO_PREVIEWS = os.environ.get("VIDEO_PREVIEWS", "true") == "true"
# RECENT=true: these photos are only previewed for the app, not archived (they're still in iCloud)
RECENT = os.environ.get("RECENT", "false") == "true"
MAX_VIDEO_SECONDS = int(os.environ.get("MAX_VIDEO_SECONDS", "1800"))
IMAGE_EXT = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".webp", ".dng"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".3gp"}
STEM_SUFFIXES = re.compile(r"(-adjusted|-alternative|_HEVC)$", re.IGNORECASE)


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


def frame_rate(path: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                              "-print_format", "json", str(path)], capture_output=True, text=True, timeout=60, check=True).stdout
        num, _, den = json.loads(out)["streams"][0]["avg_frame_rate"].partition("/")
        return float(num) / float(den or 1) if float(den or 1) else None
    except Exception:  # noqa: BLE001
        return None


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


def video_info(path: Path) -> tuple[float | None, dict | None]:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", str(path)],
            capture_output=True, text=True, timeout=60, check=True,
        ).stdout
        fmt = json.loads(out).get("format", {})
        duration = round(float(fmt["duration"]), 1) if "duration" in fmt else None
        tags = {k.lower(): v for k, v in fmt.get("tags", {}).items()}
        loc = tags.get("com.apple.quicktime.location.iso6709") or tags.get("location")
        gps = None
        if loc:
            m = re.match(r"([+-]\d+\.?\d*)([+-]\d+\.?\d*)", loc)
            if m:
                gps = {"lat": round(float(m.group(1)), 6), "lon": round(float(m.group(2)), 6)}
        return duration, gps
    except Exception:  # noqa: BLE001
        return None, None


def video_frame(path: Path) -> Image.Image:
    with tempfile.TemporaryDirectory() as td:
        frame = Path(td) / "f.jpg"
        for seek in ("1", "0"):
            r = subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", seek, "-i", str(path), "-frames:v", "1",
                 "-vf", f"scale='min({PREVIEW_PX},iw)':-2", str(frame)],
                capture_output=True, timeout=120,
            )
            if r.returncode == 0 and frame.exists() and frame.stat().st_size > 0:
                img = Image.open(frame)
                img.load()
                return img
    raise RuntimeError("ffmpeg could not extract a frame")


def video_preview(src: Path, dest: Path, live: bool) -> bool:
    """Small browser-friendly copy: H.264, at most 1280x720 (Live Photos: 720x720), AAC audio, fast start."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    box = "720:720" if live else "1280:720"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-t", str(MAX_VIDEO_SECONDS),
           "-map", "0:v:0", "-vf", f"scale={box}:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
           "-threads", "2"]  # one worker per CPU already: don't let each encode grab them all
    cmd += ["-an"] if live else ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "96k"]
    r = subprocess.run([*cmd, str(dest)], capture_output=True, timeout=3600)
    if r.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        print(f"video preview skipped: {src.name}: {r.stderr.decode(errors='replace')[-200:]}", flush=True)
        dest.unlink(missing_ok=True)
        return False
    return True


def process(staging: str, out: str, household: str, member: str, files: list[str],
            tags: list[str] | None = None) -> tuple[str, str | None]:
    paths = [Path(f) for f in files]
    primary, kind = pick_primary(paths)
    rel = primary.relative_to(staging).as_posix()
    preview = Path(out, "previews", rel + ".jpg")
    thumb = Path(out, "thumbs", rel + ".jpg")
    try:
        duration, gps, camera = None, None, None
        found = set(tags or [])
        if kind == "video":
            duration, gps = video_info(primary)
            if (frame_rate(primary) or 0) >= 100:  # filmed at 120/240 fps: slo-mo
                found.add("slomo")
            img = video_frame(primary)
        else:
            img = Image.open(primary)
            gps, camera = exif_info(img)
            found |= exif_tags(img)
            # edited versions often lack EXIF: fall back to the original's
            for other in (p for p in paths if p != primary and p.suffix.lower() in IMAGE_EXT):
                if gps and camera:
                    break
                try:
                    with Image.open(other) as o:
                        g2, c2 = exif_info(o)
                        found |= exif_tags(o)
                    gps, camera = gps or g2, camera or c2
                except Exception:  # noqa: BLE001
                    pass
            if kind == "live":
                mov = next(p for p in paths if p.suffix.lower() in VIDEO_EXT)
                duration, _ = video_info(mov)
        upright = save_jpegs(img, preview, thumb)
        width, height = upright.size
    except Exception as e:  # noqa: BLE001
        return rel, f"{type(e).__name__}: {e}"

    analysis: dict = {}
    if ANALYZE:
        try:
            from analyze import EMBED_MODEL, analyze
            analysis = {**analyze(upright), "model": EMBED_MODEL}
        except Exception as e:  # noqa: BLE001 - item is still archived and browsable, just not searchable
            print(f"analysis skipped: {rel}: {type(e).__name__}: {e}", flush=True)

    taken = min(p.stat().st_mtime for p in paths)  # icloudpd sets mtime = iCloud creation time
    prefix = f"households/{household}/{member}"

    video_key = None
    if VIDEO_PREVIEWS and kind in ("video", "live"):
        src = primary if kind == "video" else next(p for p in paths if p.suffix.lower() in VIDEO_EXT)
        if video_preview(src, Path(out, "videos", rel + ".mp4"), live=kind == "live"):
            video_key = f"{prefix}/videos/{rel}.mp4"
    item_id = hashlib.sha1(f"{prefix}/{rel}".encode()).hexdigest()[:20]
    item = {
        "v": 1,
        "id": item_id,
        "household": household,
        "member": member,
        "type": kind,
        "taken_at": dt.datetime.fromtimestamp(taken, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "width": width,
        "height": height,
        "duration": duration,
        "gps": gps,
        "camera": camera,
        "primary": f"{prefix}/photos/{rel}",
        "files": sorted(
            ({"key": f"{prefix}/photos/{p.relative_to(staging).as_posix()}", "size": p.stat().st_size} for p in paths),
            key=lambda f: f["key"],
        ),
        "preview": f"{prefix}/previews/{rel}.jpg",
        "thumb": f"{prefix}/thumbs/{rel}.jpg",
        "video": video_key,
        "tags": sorted(found),
        "archived": not RECENT,
        **analysis,  # embedding, faces, model
    }
    item_path = Path(out, "items", f"{item_id}.item.json")
    item_path.parent.mkdir(parents=True, exist_ok=True)
    item_path.write_text(json.dumps(item, sort_keys=True, separators=(",", ":")))
    return rel, None


def main() -> int:
    if len(sys.argv) not in (5, 6):
        print(__doc__, file=sys.stderr)
        return 2
    staging, out, household, member = sys.argv[1:5]
    if len(sys.argv) == 6:  # the archiver knows which files belong to each asset (from Apple): use that
        listed = [g if isinstance(g, dict) else {"files": g} for g in json.loads(Path(sys.argv[5]).read_text())]
        groups = {(str(i), ""): [Path(staging, rel) for rel in g["files"] if Path(staging, rel).is_file()] for i, g in enumerate(listed)}
        tags = {(str(i), ""): g.get("tags") or [] for i, g in enumerate(listed)}
        groups = {k: v for k, v in groups.items() if v}
    else:  # no list (the icloudpd script): group by file name
        groups = group_files(Path(staging))
        tags = {}
    ok = failed = 0
    workers = max(1, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, staging, out, household, member, [str(f) for f in fs], tags.get(k))
                   for k, fs in groups.items()]
        for i, fut in enumerate(as_completed(futures), 1):
            rel, err = fut.result()
            if err:
                failed += 1
                print(f"preview skipped: {rel}: {err}", flush=True)
            else:
                ok += 1
            if i % 500 == 0:
                print(f"previews: {i}/{len(futures)}", flush=True)
    print(f"previews done: {ok} items, {failed} skipped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
