"""The archiver, one job per module. archive.py (the container's command) is the entry point.

    config      settings from the environment
    errors      exit codes, Fail and Stopped
    logs        the log format
    s3          the archive bucket: list, upload (verified), small JSON files
    session     the saved iCloud sign-in (state bucket) and connecting with it
    ledger_book the ledger rows of one account, in memory, written back in groups
    progress    the run's progress on the account card
    names       file names: matching icloudpd's, the primary file, item IDs, adding a tag on a clash
    archive_index  what's already in the archive, and which asset owns each name
    plan        where each of an asset's files goes
    clashes     repairing names two assets were given before November 2026
    adopt       recording files icloudpd archived before the ledger existed
    tags        Apple's media types (Panoramas, Screenshots, ...)
    survey      steps 1-3: list iCloud, load the ledger, look at the archive
    selection   which assets need archiving, and which recent ones need previews
    download    downloading a batch from iCloud
    upload      uploading a batch's originals
    previews    making previews (make_previews.py) and uploading them
    batches     archiving (or previewing) assets a disk-sized batch at a time
    free_up     moving safely archived assets to iCloud's Recently Deleted
    run         one archive run, start to finish
    jobs        MODE=link and MODE=archive, with status reporting
"""
