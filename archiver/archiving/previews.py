"""Making previews, thumbnails, playable videos and item files (make_previews.py, in its own process so the AI models'
memory is freed after each batch), then uploading them."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from archiving.errors import EXIT_PREVIEWS, Fail
from archiving.logs import log

SCRIPT = Path(__file__).resolve().parent.parent / "make_previews.py"
KINDS = ("previews", "thumbs", "videos", "items")  # items last: indexing needs the previews in place
PARALLEL = 16


def make_previews(cfg, store, staging: Path, groups: list[dict], recent: bool) -> None:
    """groups: [{"files": [rel, ...], "tags": [...]}], one per asset."""
    if not cfg.previews_enabled or not groups:
        return
    out = cfg.work / "previews-out"
    shutil.rmtree(out, ignore_errors=True)
    if not _run_script(cfg, staging, out, groups, recent):
        return
    for kind in KINDS:
        base = out / kind
        if base.is_dir():
            files = [(p, f"{cfg.prefix}/{kind}/{p.relative_to(base).as_posix()}") for p in sorted(base.rglob("*")) if p.is_file()]
            with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
                list(pool.map(lambda pk: store.put(pk[0], pk[1], "STANDARD"), files))
    shutil.rmtree(out, ignore_errors=True)


def _run_script(cfg, staging: Path, out: Path, groups: list[dict], recent: bool) -> bool:
    gfile = cfg.work / "groups.json"
    gfile.write_text(json.dumps(groups))
    env = {**cfg.env, "RECENT": "true" if recent else "false"}
    r = subprocess.run([sys.executable, str(SCRIPT), str(staging), str(out), cfg.household, cfg.account, str(gfile)],
                       env=env, check=False)
    if r.returncode == 0:
        return True
    if recent:
        log.warning("previews for recent photos failed; they'll be retried next run")
        return False
    raise Fail(EXIT_PREVIEWS, "preview generation crashed. Nothing was deleted.")
