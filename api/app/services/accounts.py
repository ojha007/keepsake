"""Linked iCloud accounts: what the app sees, starting archiver jobs, and noticing jobs that died."""
from __future__ import annotations

import json
import re

from botocore.exceptions import ClientError

import jobs
import store
from web.http import HttpError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONNECTING = ("linking", "needs_code", "verifying")
RUNNING = ("starting", "running")


def summary(a: dict, full: bool) -> dict:
    out = {"id": a["id"], "name": a["name"], "status": a.get("status"), "message": a.get("message", ""),
           "session_expires": a.get("session_expires")}
    if full:
        out.update({"apple_id": a["apple_id"], "keep_days": a.get("keep_days"), "paused": a.get("paused", False),
                    "delete_from_icloud": a.get("delete_from_icloud", False), "last_run": a.get("last_run"),
                    "show_recent": a.get("show_recent", True), "recent_synced": a.get("recent_synced"),
                    "created": a.get("created"), "will_retry": jobs.will_retry(a),
                    "auto_retries": int(a.get("auto_retries") or 0)})
    return out


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20].strip("-")
    return s or "account"


def unique_id(name: str, existing: list[dict]) -> str:
    aid, n = slug(name), 2
    while any(a["id"] == aid for a in existing):
        aid, n = f"{slug(name)[:17]}-{n}", n + 1
    return aid


def save_password(household: str, aid: str, password: str) -> None:
    store.client("ssm").put_parameter(Name=store.password_param(household, aid), Value=password, Type="SecureString",
                                      Overwrite=True, Description="iCloud password (Keepsake)")


def delete_password(household: str, aid: str) -> None:
    try:
        store.client("ssm").delete_parameter(Name=store.password_param(household, aid))
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise


def start(account: dict, mode: str) -> None:
    """Start an archiver task: "link" (connect iCloud) or "archive"."""
    try:
        arn = jobs.start(account, mode)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"level": "error", "msg": "task start failed", "error": str(e)}))
        store.update_account(account["household"], account["id"], status="failed" if mode == "link" else account.get("status"),
                             message="Couldn't start the job. Try again in a minute.")
        raise HttpError(503, "Couldn't start the job. Try again in a minute.") from e
    if mode == "link":
        store.update_account(account["household"], account["id"], status="linking", message="Contacting Apple…",
                             task=arn, link_started=store.now())
    else:
        store.update_account(account["household"], account["id"], last_run={"state": "starting", "started": store.now(), "task": arn})


def heal_run(a: dict) -> dict:
    """If the account says a run is going but its task has stopped (killed, crashed, or out of memory before
    it could report), record that, so the app doesn't show "Archiving…" forever and Archive now works again."""
    run = a.get("last_run") or {}
    if run.get("state") not in RUNNING or not run.get("task"):
        return a
    if store.now() - int(run.get("updated") or run.get("started") or 0) < 300:
        return a  # heard from it recently
    try:
        r = store.client("ecs").describe_tasks(cluster=jobs.CLUSTER, tasks=[run["task"]])
    except ClientError as e:
        print(json.dumps({"level": "warn", "msg": "describe_tasks failed", "error": str(e)}))
        return a
    tasks = r.get("tasks") or []
    if tasks and tasks[0].get("lastStatus") != "STOPPED":
        return a
    reason = (tasks[0].get("stoppedReason") if tasks else "") or "the task is no longer running"
    healed = {**run, "state": "failed", "finished": store.now(), "message": f"The run stopped unexpectedly ({reason}). "
              "Everything archived so far is kept; the next run carries on."}
    store.update_account(a["household"], a["id"], last_run=healed)
    return {**a, "last_run": healed}


# ---------- the Activity panel: an archiver run's log, made readable ----------
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?\s*")
_TAG = re.compile(r"^\[[A-Za-z0-9_-]{1,40}\]\s*")
_LEVEL = re.compile(r"^(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\b:?\s*")
_PATHS = re.compile(r"(?:/[\w.-]+)*/(?:staging|batch|recent|extra|previews-out|recent-out)/")


def activity_line(message: str) -> tuple[str, str] | None:
    """One archiver log line made readable: no timestamps/tags/container paths, and nothing secret."""
    text = message.strip()
    for _ in range(3):  # "<ts> [acct] <ts> INFO ..." in any order
        text = _TAG.sub("", _TS.sub("", text))
    level = "info"
    m = _LEVEL.match(text)
    if m:
        level = {"WARN": "warning", "CRITICAL": "error"}.get(m.group(1), m.group(1).lower())
        text = text[m.end():]
    if text.startswith(("WARN:", "ERROR:")):
        level = "warning" if text.startswith("WARN") else "error"
    text = _PATHS.sub("", text).strip()
    if not text or "password" in text.lower() or text.startswith(("icloudpd ", "rclone ")):
        return None
    return level, text[:300]
