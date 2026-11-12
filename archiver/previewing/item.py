"""The item file (<out>/items/<id>.item.json): what the app knows about one photo or video. Uploading it triggers
indexing (api/app/indexer.py)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

from previewing.media import Media
from previewing.settings import RECENT


def item_id(prefix: str, rel: str) -> str:
    return hashlib.sha1(f"{prefix}/{rel}".encode()).hexdigest()[:20]


def taken_at(paths: list[Path]) -> str:
    """When it was taken: the files' date, which the archiver sets to iCloud's capture date (icloudpd did too)."""
    taken = min(p.stat().st_mtime for p in paths)
    return dt.datetime.fromtimestamp(taken, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_item(*, staging: str, prefix: str, household: str, member: str, kind: str, rel: str, paths: list[Path],
               media: Media, size: tuple[int, int], video_key: str | None, analysis: dict) -> dict:
    return {
        "v": 1,
        "id": item_id(prefix, rel),
        "household": household,
        "member": member,
        "type": kind,
        "taken_at": taken_at(paths),
        "width": size[0],
        "height": size[1],
        "duration": media.duration,
        "gps": media.gps,
        "camera": media.camera,
        "primary": f"{prefix}/photos/{rel}",
        "files": sorted(({"key": f"{prefix}/photos/{p.relative_to(staging).as_posix()}", "size": p.stat().st_size} for p in paths),
                        key=lambda f: f["key"]),
        "preview": f"{prefix}/previews/{rel}.jpg",
        "thumb": f"{prefix}/thumbs/{rel}.jpg",
        "video": video_key,
        "tags": sorted(media.tags),
        "archived": not RECENT,
        **analysis,  # embedding, faces, model
    }


def write_item(out: str, item: dict) -> None:
    path = Path(out, "items", f"{item['id']}.item.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(item, sort_keys=True, separators=(",", ":")))
