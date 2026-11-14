#!/usr/bin/env python3
"""Keepsake archiver: one iCloud account per run, tracked asset by asset in the archive ledger (ledger.py).
The work is in the archiving/ package (its __init__ lists what each module does).

MODE=link     Sign in to iCloud. If Apple asks for a 2FA code, the account switches to "needs_code", the website
              asks for the code, and this job types it in. The session is saved to S3.
MODE=archive  1. Restore the iCloud session (no 2FA possible here: if Apple wants a code, exit 2 = Reconnect).
              2. List every asset in the library, each with its Apple asset ID, date and file sizes.
              3. Load the ledger. Assets already in the archive from icloudpd days are *adopted*: matched to their
                 files in S3 by month folder + name + exact size, so nothing is uploaded twice.
              4. Archive what's missing, in batches that fit on the disk: download (size-checked), upload
                 (S3 checks each upload's checksum; then the size is confirmed), previews + analysis, ledger rows.
              5. Recent photos (if "show recent" is on): previews only, originals stay in iCloud for now.
              6. If "Free up iCloud space" is on: move old assets to iCloud's Recently Deleted, one asset ID at a
                 time, and only assets whose every file is in the ledger AND still in S3 at the right size.
              7. Save totals for Storage & savings, a manifest, and the refreshed session.

Exit codes (alert emails explain them): 2 reconnect, 3 iCloud listing/download, 4 upload/verify, 5 some old items
couldn't be archived (the rest were), 6 removing from iCloud failed, 7 previews.
Set ARCHIVER_ENGINE=icloudpd to use the previous icloudpd-based script instead.
"""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from archiving.archive_index import ArchiveIndex  # noqa: E402,F401 - the names below are used by the tests
from archiving.config import PREVIEWS_VERSION, Config  # noqa: E402,F401
from archiving.errors import (EXIT_ICLOUD, EXIT_INCOMPLETE, EXIT_RECONNECT, Fail,  # noqa: E402,F401
                              stopped as _stopped)
from archiving.jobs import archive, link  # noqa: E402,F401
from archiving.logs import log  # noqa: E402
from archiving.names import item_id, norm_stem, primary_rel  # noqa: E402,F401
from archiving.run import Run  # noqa: E402,F401
from archiving.s3 import Store  # noqa: E402


def main() -> int:
    signal.signal(signal.SIGTERM, _stopped)
    if os.environ.get("ARCHIVER_ENGINE") == "icloudpd":
        os.execv(str(Path(__file__).with_name("archive.sh")), ["archive.sh"])
    import icloud
    import ledger
    import state
    try:
        cfg = Config()
    except Fail as e:
        log.error("ERROR: %s", e)
        return e.code
    store = Store(cfg)
    if cfg.mode == "link":
        return link(cfg, state, store, icloud.ICloud)
    return archive(cfg, state, store, icloud.ICloud, ledger)


if __name__ == "__main__":
    sys.exit(main())
