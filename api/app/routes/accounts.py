"""Linked iCloud accounts (admins): connect with the 2FA code, settings, archive now, history and activity."""
from __future__ import annotations

import os
import re

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import jobs
import store
from services import accounts, guards
from web.http import HttpError, Request
from web.router import Access, router

ARCHIVER_LOG_GROUP = os.environ.get("ARCHIVER_LOG_GROUP", "")
KEEP_DAYS = (30, 3650)


def _fresh(req: Request, aid: str) -> dict:
    return accounts.summary(store.get_account(req.household, aid), True)


@router.get("/api/accounts", access=Access.ADMIN)
def accounts_list(req: Request):
    linked = sorted((accounts.heal_run(a) for a in store.list_accounts(req.household)), key=lambda a: a.get("created", 0))
    return {"accounts": [accounts.summary(a, True) for a in linked]}


@router.post("/api/accounts", access=Access.ADMIN)
def account_create(req: Request):
    """{name, apple_id, password}: saves the password (encrypted, write-only) and starts connecting."""
    b = req.body
    name = str(b.get("name", "")).strip()[:40]
    apple_id = str(b.get("apple_id", "")).strip().lower()
    password = str(b.get("password", ""))
    if not name:
        raise HttpError(400, "Enter a name, e.g. Amir")
    if not accounts.EMAIL_RE.match(apple_id):
        raise HttpError(400, "Enter the Apple ID email address")
    if not password:
        raise HttpError(400, "Enter the Apple ID password")
    existing = store.list_accounts(req.household)
    if any(a["apple_id"] == apple_id for a in existing):
        raise HttpError(409, "That Apple ID is already linked")
    aid, hid = accounts.unique_id(name, existing), req.household
    account = {"pk": f"HH#{hid}", "sk": f"ACCOUNT#{aid}", "gsi2pk": "ACCOUNTS", "gsi2sk": f"{hid}#{aid}",
               "id": aid, "household": hid, "name": name, "apple_id": apple_id, "status": "new", "message": "",
               "keep_days": jobs.DEFAULT_KEEP_DAYS, "delete_from_icloud": False, "created": store.now(), "created_by": req.email}
    accounts.save_password(hid, aid, password)
    store.table().put_item(Item=account)
    accounts.start(account, "link")
    return _fresh(req, aid)


@router.get("/api/accounts/{account}", access=Access.ADMIN)
def account_get(req: Request, aid: str):
    return accounts.summary(guards.account(req, aid), True)


@router.patch("/api/accounts/{account}", access=Access.ADMIN)
def account_update(req: Request, aid: str):
    """{name, keep_days, delete_from_icloud, paused, show_recent}"""
    a, b, fields = guards.account(req, aid), req.body, {}
    if "name" in b:
        fields["name"] = str(b["name"]).strip()[:40]
        if not fields["name"]:
            raise HttpError(400, "Enter a name")
    if "keep_days" in b:
        fields["keep_days"] = int(b["keep_days"])
        if not KEEP_DAYS[0] <= fields["keep_days"] <= KEEP_DAYS[1]:
            raise HttpError(400, "Keep between 30 days and 10 years in iCloud")
    if "delete_from_icloud" in b:
        fields["delete_from_icloud"] = bool(b["delete_from_icloud"])
        if fields["delete_from_icloud"] and not a.get("delete_from_icloud"):
            fields["delete_enabled_at"] = store.now()
    for flag in ("paused", "show_recent"):
        if flag in b:
            fields[flag] = bool(b[flag])
    if not fields:
        raise HttpError(400, "nothing to update")
    store.update_account(req.household, aid, **fields)
    return _fresh(req, aid)


@router.delete("/api/accounts/{account}", access=Access.ADMIN)
def account_delete(req: Request, aid: str):
    guards.account(req, aid)
    accounts.delete_password(req.household, aid)
    store.table().delete_item(Key={"pk": f"HH#{req.household}", "sk": f"ACCOUNT#{aid}"})
    return {"ok": True, "message": "Stopped archiving this account. Photos already archived are kept."}


@router.post("/api/accounts/{account}/link", access=Access.ADMIN)
def account_link(req: Request, aid: str):
    """{password?}: reconnect."""
    a = guards.account(req, aid)
    if a.get("status") in accounts.CONNECTING and store.now() - a.get("link_started", 0) < 900:
        raise HttpError(409, "Already connecting. Check your phone for the code.")
    if req.body.get("password"):
        accounts.save_password(req.household, aid, str(req.body["password"]))
    accounts.start(a, "link")
    return _fresh(req, aid)


@router.post("/api/accounts/{account}/code", access=Access.ADMIN)
def account_code(req: Request, aid: str):
    """{code}: the 6-digit code Apple showed on a trusted device."""
    a = guards.account(req, aid)
    code = re.sub(r"\s+", "", str(req.body.get("code", "")))
    if not re.fullmatch(r"\d{6}", code):
        raise HttpError(400, "Enter the 6-digit code")
    if a.get("status") != "needs_code":
        raise HttpError(409, "Apple isn't waiting for a code right now")
    store.update_account(req.household, aid, pending_code=code, status="verifying", message="Checking the code…")
    return _fresh(req, aid)


@router.post("/api/accounts/{account}/run", access=Access.ADMIN)
def account_run(req: Request, aid: str):
    """Archive now."""
    a = accounts.heal_run(guards.account(req, aid))
    if a.get("status") != "linked":
        raise HttpError(409, "Connect this iCloud account first")
    if (a.get("last_run") or {}).get("state") in accounts.RUNNING:
        raise HttpError(409, "An archive run is already in progress")
    store.update_account(req.household, aid, auto_retries=0)  # someone's watching: a fresh set of automatic retries
    accounts.start(a, "archive")
    return _fresh(req, aid)


@router.get("/api/accounts/{account}/runs", access=Access.ADMIN)
def account_runs(req: Request, aid: str):
    guards.account(req, aid)
    rows = store.table().query(KeyConditionExpression=Key("pk").eq(f"HH#{req.household}") & Key("sk").begins_with(f"RUN#{aid}#"),
                               ScanIndexForward=False, Limit=24)["Items"]
    keep = ("state", "started", "finished", "files", "message", "exit_code")
    return {"runs": [{k: v for k, v in store.from_dynamo(r).items() if k in keep} for r in rows]}


@router.get("/api/accounts/{account}/activity", access=Access.ADMIN)
def account_activity(req: Request, aid: str):
    """The latest archiver job's log for this account (connecting or an archive run), newest last."""
    a = guards.account(req, aid)
    run = a.get("last_run") or {}
    task = run.get("task")
    if a.get("task") and (not task or int(a.get("link_started") or 0) > int(run.get("started") or 0)):
        task = a["task"]  # connecting is more recent than the last archive run
    out = {"running": run.get("state") in accounts.RUNNING or a.get("status") in accounts.CONNECTING, "lines": []}
    if not task or not ARCHIVER_LOG_GROUP:
        return out
    try:
        events = store.client("logs").get_log_events(logGroupName=ARCHIVER_LOG_GROUP, logStreamName=f"run/archiver/{task.rsplit('/', 1)[-1]}",
                                                     startFromHead=False, limit=150)["events"]
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceNotFoundException":  # task still starting
            return out
        raise
    for ev in events:
        line = accounts.activity_line(ev.get("message", ""))
        if line:
            out["lines"].append({"t": ev["timestamp"] // 1000, "level": line[0], "text": line[1]})
    out["lines"] = out["lines"][-80:]
    return out
