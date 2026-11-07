"""Starting archiver tasks (Fargate), for one iCloud account at a time.

  link     sign in to iCloud (asks the website for the 2FA code), save the session
  archive  the normal monthly run: download, verify, previews, (optionally) delete from iCloud

`dispatch` is invoked by the monthly EventBridge schedule and starts an archive run for every linked
account in every household.
"""
from __future__ import annotations

import json
import os

import store

CLUSTER = os.environ.get("CLUSTER", "")
TASK_DEFINITION = os.environ.get("TASK_DEFINITION", "")
SUBNETS = [s for s in os.environ.get("SUBNETS", "").split(",") if s]
SECURITY_GROUP = os.environ.get("SECURITY_GROUP", "")
DEFAULT_KEEP_DAYS = int(os.environ.get("DEFAULT_KEEP_DAYS", "365"))


def start(account: dict, mode: str) -> str:
    """Start an archiver task for this account. Returns the task ARN."""
    env = {
        "MODE": mode,
        "HOUSEHOLD_ID": account["household"],
        "ACCOUNT_ID": account["id"],
        "ICLOUD_USERNAME": account["apple_id"],
        "KEEP_DAYS": str(account.get("keep_days") or DEFAULT_KEEP_DAYS),
        "DELETE_FROM_ICLOUD": "true" if account.get("delete_from_icloud") else "false",
        "PREVIEW_RECENT": "false" if account.get("show_recent") is False else "true",
        "RECENT_SINCE": account.get("recent_synced", ""),
    }
    r = store.client("ecs").run_task(
        cluster=CLUSTER, taskDefinition=TASK_DEFINITION, launchType="FARGATE", count=1,
        networkConfiguration={"awsvpcConfiguration": {"subnets": SUBNETS, "securityGroups": [SECURITY_GROUP],
                                                      "assignPublicIp": "ENABLED"}},
        overrides={"containerOverrides": [{"name": "archiver", "environment": [{"name": k, "value": v} for k, v in env.items()]}]},
        startedBy=f"keepsake-{mode}"[:36],
        tags=[{"key": "household", "value": account["household"]}, {"key": "account", "value": account["id"]}],
    )
    if r.get("failures") or not r.get("tasks"):
        raise RuntimeError(f"could not start task: {r.get('failures')}")
    return r["tasks"][0]["taskArn"]


def dispatch(_event=None, _context=None) -> dict:
    started, skipped = [], []
    for acc in store.all_accounts():
        if acc.get("status") != "linked" or acc.get("paused"):
            skipped.append(f"{acc['household']}/{acc['id']}:{acc.get('status')}")
            continue
        try:
            arn = start(acc, "archive")
            store.update_account(acc["household"], acc["id"], last_run={"state": "starting", "started": store.now(), "task": arn})
            started.append(f"{acc['household']}/{acc['id']}")
        except Exception as e:  # noqa: BLE001 - one bad account must not stop the others
            print(json.dumps({"level": "error", "msg": "start failed", "account": acc["id"], "error": str(e)}))
            skipped.append(f"{acc['household']}/{acc['id']}:error")
    print(json.dumps({"level": "info", "msg": "monthly dispatch", "started": started, "skipped": skipped}))
    return {"started": started, "skipped": skipped}
