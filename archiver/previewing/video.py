"""Videos, through ffprobe and ffmpeg: length and location, frame rate, a still frame, and a small playable copy."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from previewing.settings import MAX_VIDEO_SECONDS, PREVIEW_PX


def frame_rate(path: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                              "-print_format", "json", str(path)], capture_output=True, text=True, timeout=60, check=True).stdout
        num, _, den = json.loads(out)["streams"][0]["avg_frame_rate"].partition("/")
        return float(num) / float(den or 1) if float(den or 1) else None
    except Exception:  # noqa: BLE001
        return None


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
