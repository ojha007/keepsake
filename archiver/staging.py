#!/usr/bin/env python3
"""Bookkeeping for the archiver's local staging folder, so big libraries fit on the task's disk.

The staging folder mirrors the archive's layout (YYYY/MM/<file>). Files that are already safely in S3 are kept
there only as *placeholders*: sparse files with the right size but no data on disk. icloudpd decides "already
downloaded" by name + size, so it skips them, and the safety check and the delete pass can still see the whole
library at once. Every placeholder is recorded in a list, so a placeholder is never mistaken for a real file
(and never uploaded over an original).

    staging.py sparse-ok DIR                          exit 0 if DIR's filesystem supports sparse files
    staging.py placeholders LISTING STAGING LIST [BEFORE]   LISTING = `rclone lsf --format sp` of the archive;
                                                       BEFORE (YYYY-MM-DD) = only months before that date
    staging.py plan ICLOUD_LOG PREFIX MAX_UNITS        group the files icloudpd would download into batches
    staging.py real STAGING LIST                       print real (downloaded, not yet archived) files
    staging.py collect STAGING LIST DEST               move real files into DEST (same layout)
    staging.py retire DIR STAGING LIST MANIFEST       turn DIR's archived files into placeholders in STAGING

`plan` prints one line per batch: "<from> <to> <files>" (dates are YYYY-MM-DD, with a day of overlap either
side), then a final line "total <files>". Videos weigh more than photos, so a batch of videos stays small.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import sys
from collections import OrderedDict
from pathlib import Path

VIDEO = {".mov", ".mp4", ".m4v", ".avi", ".3gp"}
VIDEO_UNITS = 25  # ~100 MB video vs ~4 MB photo
MONTH = re.compile(r"^(\d{4})/(\d{2})/")
# icloudpd names a Live Photo's video IMG_1.HEIC -> IMG_1_HEVC.MOV, and edits IMG_1-adjusted.HEIC (same as make_previews.py)
STEM_SUFFIXES = re.compile(r"(-adjusted|-alternative|_HEVC)$", re.IGNORECASE)


def stem(rel: str) -> str:
    p = Path(rel)
    return str(p.parent / STEM_SUFFIXES.sub("", p.stem)).lower()


def read_list(path: str) -> set[str]:
    try:
        with open(path, encoding="utf-8") as f:
            return {line.rstrip("\n") for line in f if line.strip()}
    except FileNotFoundError:
        return set()


def make_placeholder(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)


def sparse_ok(d: str) -> bool:
    test = Path(d) / ".sparse-test"
    try:
        make_placeholder(test, 1 << 30)
        return os.stat(test).st_blocks * 512 < (1 << 20)
    finally:
        test.unlink(missing_ok=True)


def placeholders(listing: str, staging: str, list_path: str, before: str = "") -> int:
    limit = before[:7].replace("-", "/") if before else ""  # "2023-08-02" -> "2023/08": months before it are done
    n = 0
    with open(listing, encoding="utf-8") as src, open(list_path, "a", encoding="utf-8") as out:
        for line in src:
            size, _, rel = line.rstrip("\n").partition("\t")
            if not rel or not size.isdigit() or rel.startswith("/") or ".." in rel.split("/"):
                continue
            if limit and rel[:7] >= limit:
                continue
            make_placeholder(Path(staging) / rel, int(size))
            out.write(rel + "\n")
            n += 1
    return n


def units(rel: str, stems: set[str]) -> int:
    p = Path(rel)
    if p.suffix.lower() not in VIDEO:
        return 1
    # A Live Photo's short video sits next to its photo (same name): it's small.
    return 1 if stem(rel) in stems else VIDEO_UNITS


def plan(log_path: str, prefix: str, max_units: int, lo: str = "", hi: str = "") -> list[tuple[str, str, int]]:
    prefix = prefix.rstrip("/") + "/"
    files = []
    with open(log_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line.startswith(prefix):
                files.append(line[len(prefix):])
    stems = {stem(r) for r in files if Path(r).suffix.lower() not in VIDEO}
    months: OrderedDict[str, list[int]] = OrderedDict()
    for rel in sorted(files):
        m = MONTH.match(rel)
        key = f"{m.group(1)}-{m.group(2)}" if m else "unknown"
        months.setdefault(key, [0, 0])
        months[key][0] += 1
        months[key][1] += units(rel, stems)

    if "unknown" in months:  # shouldn't happen with the {:%Y/%m} layout; fall back to one batch
        return [(lo, hi, len(files))] if files else []

    batches, cur = [], None
    for key, (count, weight) in months.items():
        if cur and cur["units"] + weight > max_units:
            batches.append(cur)
            cur = None
        if not cur:
            cur = {"first": key, "last": key, "files": 0, "units": 0}
        cur["last"], cur["files"], cur["units"] = key, cur["files"] + count, cur["units"] + weight
    if cur:
        batches.append(cur)

    out = []
    for b in batches:
        start = dt.date.fromisoformat(b["first"] + "-01") - dt.timedelta(days=1)
        y, m = map(int, b["last"].split("-"))
        end = dt.date(y + (m == 12), m % 12 + 1, 1) + dt.timedelta(days=1)
        s, e = start.isoformat(), end.isoformat()
        if lo and s < lo:
            s = lo
        if hi and e > hi:
            e = hi
        out.append((s, e, b["files"]))
    return out


def real_files(staging: str, list_path: str) -> list[str]:
    known = read_list(list_path)
    out = []
    for root, _dirs, names in os.walk(staging):
        for name in names:
            if name.startswith(".") or name.endswith(".part"):
                continue
            rel = os.path.relpath(os.path.join(root, name), staging)
            if rel not in known:
                out.append(rel)
    return sorted(out)


def collect(staging: str, list_path: str, dest: str) -> int:
    rels = real_files(staging, list_path)
    for rel in rels:
        target = Path(dest) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(os.path.join(staging, rel), target)
    return len(rels)


def retire(d: str, staging: str, list_path: str, manifest: str) -> tuple[int, int]:
    """Replace the (verified, archived) files in d with placeholders in staging. Returns (files, bytes)."""
    n = total = 0
    with open(list_path, "a", encoding="utf-8") as lst, open(manifest, "a", encoding="utf-8") as man:
        for root, _dirs, names in os.walk(d):
            for name in names:
                src = os.path.join(root, name)
                rel = os.path.relpath(src, d)
                size = os.stat(src).st_size
                make_placeholder(Path(staging) / rel, size)
                os.unlink(src)
                lst.write(rel + "\n")
                man.write(f"{rel}\t{size}\n")
                n, total = n + 1, total + size
    shutil.rmtree(d, ignore_errors=True)
    return n, total


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, a = argv[1], argv[2:]
    if cmd == "sparse-ok":
        return 0 if sparse_ok(a[0]) else 1
    if cmd == "placeholders":
        print(placeholders(a[0], a[1], a[2], *(a[3:4])))
    elif cmd == "plan":
        batches = plan(a[0], a[1], int(a[2]), *(a[3:5]))
        for s, e, n in batches:
            print(s, e, n)
        print("total", sum(n for *_, n in batches))
    elif cmd == "real":
        for rel in real_files(a[0], a[1]):
            print(rel)
    elif cmd == "collect":
        print(collect(a[0], a[1], a[2]))
    elif cmd == "retire":
        n, total = retire(a[0], a[1], a[2], a[3])
        print(n, total)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
