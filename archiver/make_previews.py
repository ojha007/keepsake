#!/usr/bin/env python3
"""Make web previews + search metadata for the photos/videos in a staging folder.

    make_previews.py <staging_dir> <out_dir> <household_id> <account_id> [groups.json]

groups.json (from the archiver) lists which files belong to each asset, with Apple's media types
([{"files": [...], "tags": [...]}], or plain lists of files); without it, files are grouped by name.

For every item (a photo, a Live Photo = image + _HEVC.MOV, or a video) it writes:
    <out>/previews/<rel>.jpg       1600px JPEG for the viewer and for AI indexing
    <out>/thumbs/<rel>.jpg         480px JPEG for grids
    <out>/videos/<rel>.mp4         small H.264 copy of videos and Live Photos, to play in the browser
    <out>/items/<id>.item.json     metadata; uploading it triggers search indexing
<rel> is the primary file's path inside staging, so it lines up with households/<hh>/<account>/photos/<rel>.
Assets are processed in parallel, one per CPU. The work is in the previewing/ package.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from previewing.exif import exif_tags  # noqa: E402,F401 - used by the tests
from previewing.files import group_files, listed_groups, pick_primary  # noqa: E402,F401
from previewing.process import process  # noqa: E402

REPORT_EVERY = 500


def cpus() -> int:
    return max(1, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1))


def main() -> int:
    if len(sys.argv) not in (5, 6):
        print(__doc__, file=sys.stderr)
        return 2
    staging, out, household, member = sys.argv[1:5]
    if len(sys.argv) == 6:  # the archiver knows which files belong to each asset (from Apple): use that
        groups, tags = listed_groups(staging, sys.argv[5])
    else:  # no list (the icloudpd script): group by file name
        groups, tags = group_files(Path(staging)), {}
    ok = failed = 0
    with ProcessPoolExecutor(max_workers=cpus()) as pool:
        futures = [pool.submit(process, staging, out, household, member, [str(f) for f in fs], tags.get(k))
                   for k, fs in groups.items()]
        for i, fut in enumerate(as_completed(futures), 1):
            rel, err = fut.result()
            if err:
                failed += 1
                print(f"preview skipped: {rel}: {err}", flush=True)
            else:
                ok += 1
            if i % REPORT_EVERY == 0:
                print(f"previews: {i}/{len(futures)}", flush=True)
    print(f"previews done: {ok} items, {failed} skipped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
