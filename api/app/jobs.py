"""Starting archiver tasks (Fargate), for one iCloud account at a time.

  link     sign in to iCloud (asks the website for the 2FA code), save the session
  archive  the normal monthly run: download, verify, previews, (optionally) delete from iCloud

`dispatch` is invoked by the monthly EventBridge schedule and starts an archive run for every linked
account in every household.

Archive runs use Fargate Spot (ARCHIVER_SPOT): spare AWS capacity at a large discount, which AWS can take back
with two minutes' warning. The archiver saves its progress when that happens (like ./keepsake stop), and
`resume_interrupted` starts it again; after SPOT_TRIES interruptions in a row it carries on with regular capacity.
Connecting an account (2FA) always uses regular capacity, so it's never interrupted while you type the code. `check_sessions` runs daily and emails a warning before Apple's sign-in for an
account runs out (Apple asks for a new 2FA code about every 2 months).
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
ALERTS_TOPIC = os.environ.get("ALERTS_TOPIC", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
WARN_DAYS = int(os.environ.get("SESSION_WARN_DAYS", "7"))
SPOT = os.environ.get("ARCHIVER_SPOT", "false") == "true"
SPOT_TRIES = 3
# Runs that failed for reasons that usually pass by themselves (iCloud not answering, a few downloads failing) are
# started again by the daily job, at most RETRY_TRIES times, at least RETRY_AFTER seconds after they ended, so a bad
# day at Apple doesn't mean waiting a month. A run someone stopped (143) or one needing Reconnect (2) isn't retried.
RETRYABLE = {3, 5}
RETRY_TRIES = 3
RETRY_AFTER = 6 * 3600


def start(account: dict, mode: str, spot: bool | None = None) -> str:
    """Start an archiver task for this account. Returns the task ARN. Archive runs use Spot unless told not to."""
    use_spot = (SPOT and mode == "archive") if spot is None else spot
    capacity = ({"capacityProviderStrategy": [{"capacityProvider": "FARGATE_SPOT", "weight": 1}]} if use_spot
                else {"launchType": "FARGATE"})
    env = {
        "MODE": mode,
        "HOUSEHOLD_ID": account["household"],
        "ACCOUNT_ID": account["id"],
        "ICLOUD_USERNAME": account["apple_id"],
        "KEEP_DAYS": str(account.get("keep_days") or DEFAULT_KEEP_DAYS),
        "DELETE_FROM_ICLOUD": "true" if account.get("delete_from_icloud") else "false",
        "PREVIEW_RECENT": "false" if account.get("show_recent") is False else "true",
        "RECENT_SINCE": account.get("recent_synced", ""),
        "PREVIEWS_DONE": str(account.get("previews_version") or 0),
        "UPGRADE_THROUGH": account.get("upgrade_through", ""),
    }
    r = store.client("ecs").run_task(
        cluster=CLUSTER, taskDefinition=TASK_DEFINITION, count=1, **capacity,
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
            store.update_account(acc["household"], acc["id"], spot_interruptions=0, auto_retries=0,
                                 last_run={"state": "starting", "started": store.now(), "task": arn})
            started.append(f"{acc['household']}/{acc['id']}")
        except Exception as e:  # noqa: BLE001 - one bad account must not stop the others
            print(json.dumps({"level": "error", "msg": "start failed", "account": acc["id"], "error": str(e)}))
            skipped.append(f"{acc['household']}/{acc['id']}:error")
    print(json.dumps({"level": "info", "msg": "monthly dispatch", "started": started, "skipped": skipped}))
    return {"started": started, "skipped": skipped}


def resume_interrupted(job: dict) -> dict:
    """AWS took back the Spot capacity a run was using (EventBridge passes the task). The run saved its progress;
    start it again where it left off."""
    task = job.get("task", "")
    for acc in store.all_accounts():
        if (acc.get("last_run") or {}).get("task") != task:
            continue
        n = int(acc.get("spot_interruptions") or 0) + 1
        spot = n < SPOT_TRIES
        arn = start(acc, "archive", spot=spot)
        store.update_account(acc["household"], acc["id"], spot_interruptions=n if spot else 0,
                             last_run={"state": "starting", "started": store.now(), "task": arn, "resumed": n})
        print(json.dumps({"level": "info", "msg": "resumed after Spot interruption", "account": acc["id"], "spot": spot}))
        return {"resumed": acc["id"], "spot": spot}
    return {"resumed": None}


def will_retry(acc: dict) -> bool:
    """Whether the daily job will start this account's failed run again by itself (shown on the account card)."""
    run = acc.get("last_run") or {}
    return (acc.get("status") == "linked" and not acc.get("paused") and run.get("state") == "failed"
            and int(run.get("exit_code") or 0) in RETRYABLE and int(acc.get("auto_retries") or 0) < RETRY_TRIES)


def retry_failed(_event=None, _context=None) -> dict:
    """Daily: start again the archive runs that failed for a passing reason (see RETRYABLE)."""
    now, retried = store.now(), []
    for acc in store.all_accounts():
        run = acc.get("last_run") or {}
        n = int(acc.get("auto_retries") or 0)
        if run.get("state") == "ok":
            if n:
                store.update_account(acc["household"], acc["id"], auto_retries=0)
            continue
        if not will_retry(acc) or now - int(run.get("finished") or now) < RETRY_AFTER:
            continue
        try:
            arn = start(acc, "archive")
            store.update_account(acc["household"], acc["id"], auto_retries=n + 1,
                                 last_run={"state": "starting", "started": now, "task": arn, "retry": n + 1})
            retried.append(f"{acc['household']}/{acc['id']}")
        except Exception as e:  # noqa: BLE001 - one bad account must not stop the others
            print(json.dumps({"level": "error", "msg": "retry failed to start", "account": acc["id"], "error": str(e)}))
    print(json.dumps({"level": "info", "msg": "retry failed runs", "retried": retried}))
    return {"retried": retried}


def check_sessions(_event=None, _context=None) -> dict:
    """Email once per sign-in when an account's Apple session will run out within WARN_DAYS."""
    now, warned = store.now(), []
    for acc in store.all_accounts():
        expires = int(acc.get("session_expires") or 0)
        if acc.get("status") != "linked" or not expires or int(acc.get("expiry_warned") or 0) == expires:
            continue
        days = (expires - now) / 86400
        if days > WARN_DAYS:
            continue
        when = "has run out" if days <= 0 else f"runs out in about {max(1, round(days))} day{'s' if round(days) > 1 else ''}"
        text = (f"Apple's sign-in for {acc['name']}'s iCloud ({acc.get('apple_id', '')}) {when}.\n\n"
                f"To keep archiving without a gap, open {PUBLIC_URL or 'Keepsake'}/settings, tap Reconnect next to "
                f"{acc['name']}, and type in the code that appears on their iPhone. It takes a minute.\n\n"
                "Nothing is lost if you miss it: archiving just pauses until you reconnect.")
        try:
            if ALERTS_TOPIC:
                store.client("sns").publish(TopicArn=ALERTS_TOPIC, Subject=f"Keepsake: reconnect {acc['name']}'s iCloud soon"[:99],
                                            Message=text)
            store.update_account(acc["household"], acc["id"], expiry_warned=expires)
            warned.append(f"{acc['household']}/{acc['id']}")
        except Exception as e:  # noqa: BLE001 - one bad account must not stop the others
            print(json.dumps({"level": "error", "msg": "expiry warning failed", "account": acc["id"], "error": str(e)}))
    print(json.dumps({"level": "info", "msg": "session check", "warned": warned}))
    return {"warned": warned}
