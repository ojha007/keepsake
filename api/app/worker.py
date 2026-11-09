"""Worker Lambda: runs jobs from the tasks queue (SQS FIFO, in order per household). A job that fails is retried,
then parked in the dead-letter queue (an alert email says so)."""
from __future__ import annotations

import json

import background


def handler(event, _context=None):
    failures = []
    for record in event.get("Records", []):
        try:
            job = json.loads(record["body"])
            result = background.run(job)
            print(json.dumps({"level": "info", "msg": "job done", "job": job.get("job"), "result": result}, default=str))
        except Exception as e:  # noqa: BLE001 - reported back so SQS retries just this message
            print(json.dumps({"level": "error", "msg": "job failed", "error": str(e), "message_id": record.get("messageId")}))
            failures.append({"itemIdentifier": record["messageId"]})
            break  # FIFO: keep the rest of this household's jobs in order behind it
    if failures:  # everything after a failure in this batch is retried too
        ids = [r["messageId"] for r in event.get("Records", [])]
        failures = [{"itemIdentifier": i} for i in ids[ids.index(failures[0]["itemIdentifier"]):]]
    return {"batchItemFailures": failures}
