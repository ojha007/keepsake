"""Background jobs by name. They arrive from the tasks queue (worker.py) or from EventBridge schedules
(the API Lambda, for "dispatch" and "daily"). Add a job by adding it to JOBS."""
from __future__ import annotations

from collections.abc import Callable

import jobs
from services import albums, backfill, billing, duplicates, library, merge, same_person, storage, tasks, trips


def daily(job: dict) -> dict:
    """Once a day: sign-in expiry emails, retrying runs that failed for a passing reason, last month's AWS bill
    (fetched once a month), storage numbers, trips, and erasing what's been in Recently Deleted long enough."""
    try:
        tasks.erase()
    except Exception as e:  # noqa: BLE001 - not set up yet (older deployment): the rest still runs
        print(f"erase not queued: {e}")
    try:
        retried = jobs.retry_failed(job)
    except Exception as e:  # noqa: BLE001 - the rest still runs
        print(f"retry_failed: {e}")
        retried = {"error": str(e)}
    try:
        bill = billing.update()
    except Exception as e:  # noqa: BLE001 - e.g. Cost Explorer not enabled on this account yet
        print(f"bill: {e}")
        bill = {"error": str(e)}
    return {"sessions": jobs.check_sessions(job), "retried": retried, "bill": bill,
            "storage": storage.storage_stats(), "trips": trips.update_trips()}


JOBS: dict[str, Callable[[dict], object]] = {
    "dispatch": jobs.dispatch,                 # monthly: one archive run per linked account
    "check_sessions": jobs.check_sessions,
    "retry_failed": jobs.retry_failed,         # daily: runs that failed for a passing reason
    "resume_interrupted": jobs.resume_interrupted,  # a Spot run was interrupted (EventBridge)
    "daily": daily,
    "storage_stats": storage.storage_stats,
    "backfill": backfill.backfill,
    "merge": merge.merge_people,
    "move_photos": library.move_photos,
    "clear_album": albums.clear_album,
    "trips": trips.update_trips,
    "same_person": same_person.compute,       # People page: "Same person?" suggestions
    "duplicates": duplicates.compute,         # Albums > Possible duplicates
}


def run(job: dict):
    fn = JOBS.get(job.get("job", ""))
    if fn is None:
        raise ValueError(f"unknown job {job.get('job')!r}")
    return fn(job)
