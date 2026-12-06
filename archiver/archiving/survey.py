"""Steps 1-3 of a run: list the iCloud library, load the ledger, and see what the archive already holds."""
from __future__ import annotations

from archiving.adopt import adopt
from archiving.archive_index import ArchiveIndex
from archiving.clashes import NameClaims
from archiving.errors import EXIT_ICLOUD, EXIT_RECONNECT, Fail
from archiving.logs import log
from archiving.tags import read_tags, save_tags


def list_library(cloud, progress) -> list:
    log.info("Listing your iCloud library")
    progress.say("Listing your iCloud library")
    from icloud import AuthNeeded, PhotosUnavailable, cause_chain
    try:
        cloud.photos  # opens iCloud Photos (retrying for a few minutes if Apple isn't ready)
    except AuthNeeded as e:
        raise Fail(EXIT_RECONNECT, "Apple wants you to sign in again (the saved iCloud session expired). "
                                   "Open Keepsake > iCloud accounts > Reconnect.") from e
    except PhotosUnavailable as e:
        log.error("Apple's answer: %s", cause_chain(e.__cause__ or e, 1000))
        raise Fail(EXIT_ICLOUD, str(e)) from e
    try:
        assets = list(cloud.assets(on_progress=lambda n: progress.say(f"Listing your iCloud library: {n:,} so far")))
    except Exception as e:  # noqa: BLE001
        log.error("Apple's answer: %s", cause_chain(e, 1000))
        raise Fail(EXIT_ICLOUD, f"couldn't list the iCloud library: {e}. Nothing was deleted; "
                                "Keepsake will try again automatically.") from e
    log.info("iCloud has %s photos and videos", f"{len(assets):,}")
    return assets


def survey(run) -> tuple[list, ArchiveIndex]:
    """The library's assets, and the archive's index with every known name claimed."""
    assets = list_library(run.cloud, run.progress)
    read_tags(run.cloud, assets, run.progress)
    run.book.load()
    log.info("Checking what's already in the archive (%s in the ledger)", f"{len(run.book.rows):,}")
    run.progress.say("Checking what's already archived")
    index = ArchiveIndex.load(run.store, run.cfg.prefix)
    NameClaims(run.cfg, run.store, run.book, index, run.failed).claim()
    adopt(assets, run.book, index, run.cfg.previews_done)
    save_tags(run.cfg, run.store, run.book, assets)
    return assets, index
