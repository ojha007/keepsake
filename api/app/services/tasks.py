"""Background work, through queues (retried, with a dead-letter queue, never inside a web request):

    TASKS_QUEUE_URL  FIFO queue, in order per household -> worker Lambda (worker.py -> background.py)
                     big hide/delete/recover batches, deleting albums, merging people, storage counts, backfill
    ERASE_QUEUE_URL  -> the purge Lambda (purge.py), the only part of Keepsake allowed to delete from the archive

Routes call enqueue()/erase() and answer straight away; the app has already updated what's on screen.
"""
from __future__ import annotations

import json
import os
import uuid

import store
from web.http import HttpError


def _queue(name: str) -> str:
    q = os.environ.get(name, "")
    if not q:
        raise HttpError(503, "Background jobs aren't set up on this installation yet. Run make deploy.")
    return q


def enqueue(job: str, household: str | None = None, **payload) -> None:
    """Run background.JOBS[job](payload) soon. Jobs for one household run in the order they were queued."""
    body = {"job": job, **({"household": household} if household else {}), **payload}
    store.client("sqs").send_message(QueueUrl=_queue("TASKS_QUEUE_URL"), MessageBody=json.dumps(body),
                                     MessageGroupId=household or "system", MessageDeduplicationId=uuid.uuid4().hex)


def erase(household: str | None = None, item_ids: list[str] | None = None, now: bool = False) -> None:
    """Ask the purge Lambda to erase photos in Recently Deleted (all due ones, or these, straight away)."""
    body = {"household": household, "item_ids": item_ids, "now": now}
    store.client("sqs").send_message(QueueUrl=_queue("ERASE_QUEUE_URL"), MessageBody=json.dumps(body))
