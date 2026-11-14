"""Background jobs by name. They arrive from the tasks queue (worker.py) or from EventBridge schedules
(the API Lambda, for "dispatch" and "daily"). Add a job by adding it to JOBS."""
from __future__ import annotations

from collections.abc import Callable

import jobs
from services import albums, backfill, library, merge, storage, tasks, trips


def daily(job: dict) -> dict:
    """Once a day: sign-in expiry emails, storage numbers, trips, and erasing what's been in Recently Deleted long enough."""
    try:
        tasks.erase()
    except Exception as e:  # noqa: BLE001 - not set up yet (older deployment): the rest still runs
        print(f"erase not queued: {e}")
    return {"sessions": jobs.check_sessions(job), "storage": storage.storage_stats(), "trips": trips.update_trips()}


JOBS: dict[str, Callable[[dict], object]] = {
    "dispatch": jobs.dispatch,                 # monthly: one archive run per linked account
    "check_sessions": jobs.check_sessions,
    "resume_interrupted": jobs.resume_interrupted,  # a Spot run was interrupted (EventBridge)
    "daily": daily,
    "storage_stats": storage.storage_stats,
    "backfill": backfill.backfill,
    "merge": merge.merge_people,
    "move_photos": library.move_photos,
    "clear_album": albums.clear_album,
    "trips": trips.update_trips,
}


def run(job: dict):
    fn = JOBS.get(job.get("job", ""))
    if fn is None:
        raise ValueError(f"unknown job {job.get('job')!r}")
    return fn(job)
