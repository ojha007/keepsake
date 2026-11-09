"""Keepsake web API (API Gateway HTTP API, payload v2). CloudFront serves it at /api on the app's domain.

Sign-in (public)
  GET    /api/auth/login?next=            -> WorkOS AuthKit
  GET    /api/auth/callback               <- WorkOS; sets the session cookie
  POST   /api/auth/logout

Everyone signed in (always limited to their own household)
  GET    /api/me                          who am I, household, iCloud accounts (names + status)
  GET    /api/timeline?account=&before=   newest first
  GET    /api/search?q=&account=          people + scene search
  GET    /api/items/{id}                  details, preview, originals
  POST   /api/items/{id}/restore          bring originals back from deep storage (<=12 h)
  GET    /api/people?all=1                face groups
  GET    /api/people/{id}/items?before=
  PATCH  /api/people/{id}                 {name, aliases, hidden, me}
  POST   /api/people/{id}/merge           {into}
  GET    /api/items?ids=a,b               photo cards by id (map popups)
  PUT    /api/items/{id}/favorite         / DELETE: your favourites
  GET    /api/favorites
  GET    /api/albums                      shared family albums
  POST   /api/albums                      {name, item_ids?}
  GET    /api/albums/{id}?before=         / PATCH {name, cover} / DELETE
  POST   /api/albums/{id}/items           {item_ids}
  DELETE /api/albums/{id}/items/{item}
  GET    /api/map?account=                every photo with a location: [id, lat, lon, date]
  GET    /api/memories?tz=660             "on this day" in past years (tz = minutes east of UTC)

Admins (role owner/admin)
  PATCH  /api/household                   {name}
  GET    /api/accounts                    linked iCloud accounts with status and last run
  POST   /api/accounts                    {name, apple_id, password}  -> starts linking
  GET    /api/accounts/{id}
  PATCH  /api/accounts/{id}               {name, keep_days, delete_from_icloud, paused}
  DELETE /api/accounts/{id}               stop archiving (the archive itself is kept)
  POST   /api/accounts/{id}/link          {password?}  reconnect
  POST   /api/accounts/{id}/code          {code}       2FA code from the phone
  POST   /api/accounts/{id}/run           archive now
  GET    /api/accounts/{id}/runs          run history
  GET    /api/members                     who can sign in
  POST   /api/members                     {email, role}  invite (WorkOS emails them)
  PATCH  /api/members/{email}             {role}
  DELETE /api/members/{email}
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import time
import traceback
import urllib.parse
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import auth
import jobs
import media
import store
from query import parse
from store import client, table, to_dynamo

URL_TTL = 3600
PAGE = 60
MAX_PEOPLE_CANDIDATES = 4000
SCENE_TOP_K = 100
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ADMIN_ROLES = {"owner", "admin"}


class HttpError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def handler(event, context):
    if "job" in event:  # async background job (self-invoked)
        return run_job(event)
    try:
        method = event["requestContext"]["http"]["method"]
        path = event.get("rawPath", "")
        if path == "/api/auth/login" and method == "GET":
            return auth.login(event)
        if path == "/api/auth/callback" and method == "GET":
            return auth.callback(event)
        m = re.fullmatch(r"/api/public/shares/([^/]+)", path)
        if m and method == "GET":
            return public_share(event, m.group(1))
        if method not in ("GET", "HEAD"):
            # CSRF guard: browsers can't send custom headers cross-site without a CORS preflight, which we never allow
            headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
            if headers.get("x-keepsake") != "1":
                raise HttpError(403, "missing request header")
        if path == "/api/auth/logout" and method == "POST":
            resp = auth.logout(event)
            resp["cookies"] = [*resp.get("cookies", []), *media.clear()]
            return resp

        user = auth.current_user(event)
        qs = event.get("queryStringParameters") or {}
        body = json.loads(event["body"]) if event.get("body") else {}
        ctx = {**user, "admin": user["role"] in ADMIN_ROLES, "qs": qs, "body": body,
               "fn": getattr(context, "invoked_function_arn", None)}
        for m, pattern, fn, admin_only in ROUTES:
            match = re.fullmatch(pattern, path)
            if match and m == method:
                if admin_only and not ctx["admin"]:
                    raise HttpError(403, "Only family admins can do that")
                resp = _json(200, fn(ctx, *(urllib.parse.unquote(g) for g in match.groups())))
                if fn is me and media.enabled():
                    resp["cookies"] = media.cookies(ctx["household"], auth.PUBLIC_URL)
                return resp
        raise HttpError(404, "not found")
    except auth.AuthError as e:
        return _json(e.status, {"error": e.msg})
    except HttpError as e:
        return _json(e.status, {"error": e.msg})
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return _json(500, {"error": "Something went wrong"})


def _json(status: int, data: Any) -> dict:
    return {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(data, default=str)}


def _url(key: str, download_name: str | None = None) -> str:
    """Link for the signed-in app: previews, thumbnails and videos through CloudFront (cacheable, unlocked by the
    household's media cookies); anything else, or a download, as a signed S3 link."""
    if not download_name and media.enabled() and any(f"/{k}" in key for k in media.KINDS):
        return media.path(key)
    return _signed(key, download_name)


def _signed(key: str, download_name: str | None = None) -> str:
    """A signed S3 link (originals, shared albums), valid for an hour."""
    params = {"Bucket": store.ARCHIVE_BUCKET, "Key": key}
    if download_name:  # the name goes into a header: no quotes, backslashes or line breaks
        safe = re.sub(r'[\x00-\x1f\x7f"\\]', "_", download_name)[:200]
        params["ResponseContentDisposition"] = f'attachment; filename="{safe}"'
    return client("s3").generate_presigned_url("get_object", Params=params, ExpiresIn=URL_TTL)


def _people_map(hid: str) -> dict[str, dict]:
    return {p["id"]: p for p in store.list_people(hid)}


def _focus(item: dict) -> list[float] | None:
    """Where the people are (x, y as fractions of the photo), so square thumbnails crop around them.
    Uses the faces found when the photo was archived; tiny background faces are ignored."""
    boxes = [f["box"] for f in item.get("faces") or [] if f.get("box")]
    if not boxes:
        return None
    area = lambda b: float(b["width"]) * float(b["height"])  # noqa: E731
    biggest = max(area(b) for b in boxes)
    boxes = [b for b in boxes if area(b) >= biggest / 4]
    x1, y1 = min(float(b["left"]) for b in boxes), min(float(b["top"]) for b in boxes)
    x2 = max(float(b["left"]) + float(b["width"]) for b in boxes)
    y2 = max(float(b["top"]) + float(b["height"]) for b in boxes)
    return [round((x1 + x2) / 2, 3), round((y1 + y2) / 2, 3)]


def _card(item: dict, people: dict[str, dict], favs: set[str] | None = None) -> dict:
    names = [people[p]["name"] for p in item.get("people", []) if p in people and people[p].get("name")]
    return {"id": item["id"], "account": item["member"], "type": item["type"], "taken_at": item["taken_at"],
            "duration": item.get("duration"), "thumb_url": _url(item["thumb"]), "preview_url": _url(item["preview"]),
            "people": names,
            "w": item.get("width"), "h": item.get("height"), "archived": item.get("archived", True),
            "fav": item["id"] in favs if favs is not None else False, "focus": _focus(item)}


def _favs(ctx) -> set[str]:
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(_fav_pk(ctx)), ProjectionExpression="item_id")
    return {r["item_id"] for r in rows}


def _fav_pk(ctx) -> str:
    return f"FAV#{ctx['household']}#{ctx['email']}"


def _cards(ctx, items: list[dict], people: dict | None = None) -> list[dict]:
    people = people if people is not None else _people_map(ctx["household"])
    favs = _favs(ctx)
    return [_card(i, people, favs) for i in items]


def _own_item(ctx, item_id: str) -> dict:
    it = store.get_item(item_id)
    if not it or it.get("household") != ctx["household"]:
        raise HttpError(404, "not found")
    return it


def _own_person(ctx, pid: str) -> dict:
    p = store.get_person(pid)
    if not p or p.get("household") != ctx["household"] or p.get("merged_into"):
        raise HttpError(404, "not found")
    return p


# ---------- me & household ----------
def _account_summary(a: dict, full: bool) -> dict:
    out = {"id": a["id"], "name": a["name"], "status": a.get("status"), "message": a.get("message", ""),
           "session_expires": a.get("session_expires")}
    if full:
        out.update({"apple_id": a["apple_id"], "keep_days": a.get("keep_days"), "paused": a.get("paused", False),
                    "delete_from_icloud": a.get("delete_from_icloud", False), "last_run": a.get("last_run"),
                    "show_recent": a.get("show_recent", True), "recent_synced": a.get("recent_synced"),
                    "created": a.get("created")})
    return out


def me(ctx):
    hh = store.get_household(ctx["household"]) or {"id": ctx["household"], "name": "Our family"}
    accounts = sorted(store.list_accounts(ctx["household"]), key=lambda a: a.get("created", 0))
    mine = next((p for p in store.list_people(ctx["household"]) if ctx["email"] in p.get("me_for", [])), None)
    return {"email": ctx["email"], "role": ctx["role"], "admin": ctx["admin"],
            "household": {"id": hh["id"], "name": hh["name"]},
            "accounts": [_account_summary(a, False) for a in accounts],
            "me_person": mine["id"] if mine else None,
            "setup_needed": ctx["admin"] and not accounts}


def household_update(ctx):
    name = str(ctx["body"].get("name", "")).strip()[:60]
    if not name:
        raise HttpError(400, "Enter a name")
    table().update_item(Key={"pk": f"HH#{ctx['household']}", "sk": "META"}, UpdateExpression="SET #n = :n",
                        ExpressionAttributeNames={"#n": "name"}, ExpressionAttributeValues={":n": name})
    return {"ok": True}


# ---------- photos ----------
def _accounts(ctx) -> list[str]:
    ids = [a["id"] for a in store.list_accounts(ctx["household"])]
    want = ctx["qs"].get("account")
    if want and want != "all":
        if want not in ids:
            raise HttpError(400, "unknown account")
        return [want]
    return ids


def _tl_key(ctx, aid: str) -> str:
    return f"TL#{ctx['household']}#{aid}"


def timeline(ctx):
    after = ctx["qs"].get("after")
    if after:  # after jumping back in time: the next page of *newer* photos (returned newest first)
        found: list[dict] = []
        maybe_more = False
        for aid in _accounts(ctx):
            r = table().query(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(_tl_key(ctx, aid)) & Key("gsi1sk").gt(after),
                              ScanIndexForward=True, Limit=PAGE)
            found += [store.from_dynamo(i) for i in r["Items"]]
            maybe_more = maybe_more or "LastEvaluatedKey" in r
        found.sort(key=lambda i: i["gsi1sk"])
        page = found[:PAGE]
        return {"items": _cards(ctx, page[::-1]), "next": None, "newer": maybe_more or len(found) > PAGE}
    before = ctx["qs"].get("before") or "9999"
    items: list[dict] = []
    for aid in _accounts(ctx):
        r = table().query(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(_tl_key(ctx, aid)) & Key("gsi1sk").lt(before),
                          ScanIndexForward=False, Limit=PAGE)
        items += [store.from_dynamo(i) for i in r["Items"]]
    items.sort(key=lambda i: i["gsi1sk"], reverse=True)
    items = items[:PAGE]
    return {"items": _cards(ctx, items), "next": items[-1]["gsi1sk"] if len(items) == PAGE else None}


def timeline_months(ctx):
    """How many photos each month has (newest first), for the year rail. Counts come from small per-month rows
    kept by the indexer (and recounted by the backfill job), so the whole library's shape loads in one query."""
    accounts = set(_accounts(ctx))
    totals: dict[str, int] = {}
    for r in store.query_all(KeyConditionExpression=Key("pk").eq(f"MONTHS#{ctx['household']}")):
        member, _, month = r["sk"].rpartition("#")
        if member in accounts and int(r.get("count", 0)) > 0:
            totals[month] = totals.get(month, 0) + int(r["count"])
    return {"months": [[m, n] for m, n in sorted(totals.items(), reverse=True)]}


def search(ctx):
    q = (ctx["qs"].get("q") or "").strip()
    if not q:
        return timeline(ctx)
    hid = ctx["household"]
    accounts = set(_accounts(ctx))
    people = _people_map(hid)
    p = parse(q, list(people.values()), ctx["email"])
    note = 'Tip: open People and tap "This is me" on your face so "me" works in searches.' if p.unknown_me else None

    scored: list[tuple[str, float]]
    if p.person_ids:
        sets = [store.person_item_ids(pid)[:MAX_PEOPLE_CANDIDATES] for pid in p.person_ids]
        common = set(sets[0]).intersection(*map(set, sets[1:]))
        ordered = [i for i in sets[0] if i in common]  # newest first
        if p.text and ordered:
            tv = store.embed_text(p.text)
            vecs = store.get_vectors(ordered)
            scored = sorted(((i, store.cosine(tv, v)) for i, v in vecs.items()), key=lambda x: x[1], reverse=True)
        else:
            scored = [(i, 0.0) for i in ordered]
    elif p.text:
        clauses: list[dict] = []
        if len(accounts) == 1:
            clauses.append({"member": {"$eq": next(iter(accounts))}})
        if p.year:
            clauses.append({"year": {"$eq": p.year}})
        if p.videos_only:
            clauses.append({"type": {"$eq": "video"}})
        scored = store.query_vectors(store.embed_text(p.text), SCENE_TOP_K, store.household_filter(hid, *clauses))
    elif p.year or p.videos_only:
        return _filtered_timeline(ctx, accounts, p, people, note)
    else:
        scored = []

    items = store.batch_get_items([i for i, _ in scored[:400]])
    favs = _favs(ctx)
    out = []
    for i, _score in scored:
        it = items.get(i)
        if not it or it.get("household") != hid or it["member"] not in accounts:
            continue
        if p.year and not it["taken_at"].startswith(str(p.year)):
            continue
        if p.videos_only and it["type"] != "video":
            continue
        out.append(_card(it, people, favs))
        if len(out) >= 200:
            break
    return {"items": out, "next": None, "note": note, "parsed": {
        "people": [people[x].get("name") or "unnamed" for x in p.person_ids],
        "text": p.text, "year": p.year, "videos_only": p.videos_only}}


def _filtered_timeline(ctx, accounts, p, people, note):
    out, before = [], (f"{p.year + 1}" if p.year else "9999")
    lower = f"{p.year}" if p.year else "0"
    for aid in accounts:
        kw = {"IndexName": "gsi1", "ScanIndexForward": False,
              "KeyConditionExpression": Key("gsi1pk").eq(_tl_key(ctx, aid)) & Key("gsi1sk").between(lower, before)}
        while len(out) < 1000:
            r = table().query(**kw)
            out += [store.from_dynamo(i) for i in r["Items"] if not p.videos_only or i.get("type") == "video"]
            if "LastEvaluatedKey" not in r:
                break
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    out.sort(key=lambda i: i["gsi1sk"], reverse=True)
    return {"items": _cards(ctx, out[:200], people), "next": None, "note": note,
            "parsed": {"people": [], "text": "", "year": p.year, "videos_only": p.videos_only}}


def _file_status(key: str) -> dict:
    name = key.rsplit("/", 1)[-1]
    try:
        h = client("s3").head_object(Bucket=store.ARCHIVE_BUCKET, Key=key)
    except ClientError:
        return {"name": name, "status": "missing"}
    sc = h.get("StorageClass", "STANDARD")
    restore = h.get("Restore", "")
    info = {"name": name, "size": h["ContentLength"], "storage_class": sc}
    if sc not in ("GLACIER", "DEEP_ARCHIVE"):
        return {**info, "status": "available", "url": _url(key, name)}
    if 'ongoing-request="true"' in restore:
        return {**info, "status": "restoring"}
    if 'ongoing-request="false"' in restore:
        exp = re.search(r'expiry-date="([^"]+)"', restore)
        return {**info, "status": "restored", "url": _url(key, name), "expires": exp.group(1) if exp else None}
    return {**info, "status": "archived"}


def item_detail(ctx, item_id):
    it = _own_item(ctx, item_id)
    people = _people_map(ctx["household"])
    faces = [{"person_id": f["person_id"], "name": people.get(f["person_id"], {}).get("name", ""), "box": f["box"]}
             for f in it.get("faces", [])]
    files = [_file_status(f["key"]) for f in it.get("files", [])]
    if not it.get("archived", True):  # recent photo: originals are still only in iCloud
        files = [{**f, "status": "in_icloud"} if f["status"] == "missing" else f for f in files]
    return {**_card(it, people, _favs(ctx)), "preview_url": _url(it["preview"]), "gps": it.get("gps"), "camera": it.get("camera"),
            "video_url": _url(it["video"]) if it.get("video") else None,
            "faces": faces, "files": files}


def item_restore(ctx, item_id):
    it = _own_item(ctx, item_id)
    started = 0
    for f in it.get("files", []):
        if _file_status(f["key"])["status"] == "archived":
            try:
                client("s3").restore_object(Bucket=store.ARCHIVE_BUCKET, Key=f["key"], RestoreRequest={
                    "Days": 7, "GlacierJobParameters": {"Tier": "Standard"}})
                started += 1
            except ClientError as e:
                if e.response["Error"]["Code"] != "RestoreAlreadyInProgress":
                    raise
    return {"started": started, "message": "Restoring. Originals are usually ready within 12 hours and stay downloadable for 7 days."}


# ---------- people ----------
def people_list(ctx):
    show_all = ctx["qs"].get("all") == "1"
    out = []
    for p in store.list_people(ctx["household"]):
        if p.get("merged_into") or (p.get("hidden") and not show_all):
            continue
        if not show_all and not p.get("name") and p.get("face_count", 0) < 3:
            continue  # hide one-off strangers unless asked
        cover = p.get("cover")
        out.append({"id": p["id"], "name": p.get("name", ""), "aliases": p.get("aliases", []),
                    "hidden": p.get("hidden", False), "count": p.get("face_count", 0),
                    "is_me": ctx["email"] in p.get("me_for", []),
                    "cover_url": _url(cover["thumb"]) if cover else None, "cover_box": cover["box"] if cover else None})
    out.sort(key=lambda x: (not x["name"], -x["count"]))
    return {"people": out}


def person_items(ctx, pid):
    _own_person(ctx, pid)
    ids = store.person_item_ids(pid)
    before = ctx["qs"].get("before")
    if before:
        ids = ids[ids.index(before) + 1:] if before in ids else []
    page = ids[:PAGE]
    items = store.batch_get_items(page)
    people = _people_map(ctx["household"])
    return {"items": _cards(ctx, [items[i] for i in page if i in items], people), "next": page[-1] if len(ids) > PAGE else None}


def person_update(ctx, pid):
    p = _own_person(ctx, pid)
    b = ctx["body"]
    sets, vals = [], {}
    if "name" in b:
        sets.append("#n = :n"); vals[":n"] = str(b["name"]).strip()[:60]
    if "aliases" in b:
        sets.append("aliases = :a"); vals[":a"] = [str(a).strip()[:40] for a in b["aliases"] if str(a).strip()][:20]
    if "hidden" in b:
        sets.append("hidden = :h"); vals[":h"] = bool(b["hidden"])
    if "me" in b:
        if b["me"]:  # only one "me" person per user
            for other in store.list_people(ctx["household"]):
                if other["id"] != pid and ctx["email"] in other.get("me_for", []):
                    table().update_item(Key={"pk": f"PERSON#{other['id']}", "sk": "META"}, UpdateExpression="SET me_for = :m",
                                        ExpressionAttributeValues={":m": [e for e in other["me_for"] if e != ctx["email"]]})
            me_for = sorted(set(p.get("me_for", []) + [ctx["email"]]))
        else:
            me_for = [e for e in p.get("me_for", []) if e != ctx["email"]]
        sets.append("me_for = :m"); vals[":m"] = me_for
    if not sets:
        raise HttpError(400, "nothing to update")
    kw = {"ExpressionAttributeNames": {"#n": "name"}} if "name" in b else {}
    table().update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="SET " + ", ".join(sets),
                        ExpressionAttributeValues=vals, **kw)
    return {"ok": True}


def person_merge(ctx, pid):
    into = (ctx["body"] or {}).get("into")
    if not into or into == pid:
        raise HttpError(400, "Choose a different person")
    _own_person(ctx, pid)
    _own_person(ctx, into)
    # mark immediately so searches and the indexer follow the merge; move links in the background
    table().update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="SET merged_into = :i REMOVE gsi2pk",
                        ExpressionAttributeValues={":i": into})
    client("lambda").invoke(FunctionName=ctx["fn"], InvocationType="Event",
                            Payload=json.dumps({"job": "merge", "from": pid, "into": into}).encode())
    return {"ok": True}


# ---------- iCloud accounts (admins) ----------
def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20].strip("-")
    return s or "account"


def _own_account(ctx, aid: str) -> dict:
    a = store.get_account(ctx["household"], aid)
    if not a:
        raise HttpError(404, "not found")
    return a


def _save_password(ctx, aid: str, password: str) -> None:
    client("ssm").put_parameter(Name=store.password_param(ctx["household"], aid), Value=password,
                                Type="SecureString", Overwrite=True, Description="iCloud password (Keepsake)")


def _start(account: dict, mode: str) -> None:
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


def _heal_run(a: dict) -> dict:
    """If the account says a run is going but its task has stopped (killed, crashed, or out of memory before
    it could report), record that, so the app doesn't show "Archiving…" forever and Archive now works again."""
    run = a.get("last_run") or {}
    if run.get("state") not in ("starting", "running") or not run.get("task"):
        return a
    if store.now() - int(run.get("updated") or run.get("started") or 0) < 300:
        return a  # heard from it recently
    try:
        r = client("ecs").describe_tasks(cluster=jobs.CLUSTER, tasks=[run["task"]])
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


def accounts_list(ctx):
    accounts = sorted((_heal_run(a) for a in store.list_accounts(ctx["household"])), key=lambda a: a.get("created", 0))
    return {"accounts": [_account_summary(a, True) for a in accounts]}


def account_get(ctx, aid):
    return _account_summary(_own_account(ctx, aid), True)


def account_create(ctx):
    b = ctx["body"]
    name = str(b.get("name", "")).strip()[:40]
    apple_id = str(b.get("apple_id", "")).strip().lower()
    password = str(b.get("password", ""))
    if not name:
        raise HttpError(400, "Enter a name, e.g. Amir")
    if not EMAIL_RE.match(apple_id):
        raise HttpError(400, "Enter the Apple ID email address")
    if not password:
        raise HttpError(400, "Enter the Apple ID password")
    existing = store.list_accounts(ctx["household"])
    if any(a["apple_id"] == apple_id for a in existing):
        raise HttpError(409, "That Apple ID is already linked")
    aid, n = _slug(name), 2
    while any(a["id"] == aid for a in existing):
        aid, n = f"{_slug(name)[:17]}-{n}", n + 1
    hid = ctx["household"]
    account = {"pk": f"HH#{hid}", "sk": f"ACCOUNT#{aid}", "gsi2pk": "ACCOUNTS", "gsi2sk": f"{hid}#{aid}",
               "id": aid, "household": hid, "name": name, "apple_id": apple_id, "status": "new", "message": "",
               "keep_days": jobs.DEFAULT_KEEP_DAYS, "delete_from_icloud": False, "created": store.now(),
               "created_by": ctx["email"]}
    _save_password(ctx, aid, password)
    table().put_item(Item=account)
    _start(account, "link")
    return _account_summary(store.get_account(hid, aid), True)


def account_update(ctx, aid):
    a = _own_account(ctx, aid)
    b, fields = ctx["body"], {}
    if "name" in b:
        name = str(b["name"]).strip()[:40]
        if not name:
            raise HttpError(400, "Enter a name")
        fields["name"] = name
    if "keep_days" in b:
        days = int(b["keep_days"])
        if not 30 <= days <= 3650:
            raise HttpError(400, "Keep between 30 days and 10 years in iCloud")
        fields["keep_days"] = days
    if "delete_from_icloud" in b:
        fields["delete_from_icloud"] = bool(b["delete_from_icloud"])
        if fields["delete_from_icloud"] and not a.get("delete_from_icloud"):
            fields["delete_enabled_at"] = store.now()
    if "paused" in b:
        fields["paused"] = bool(b["paused"])
    if "show_recent" in b:
        fields["show_recent"] = bool(b["show_recent"])
    if not fields:
        raise HttpError(400, "nothing to update")
    store.update_account(ctx["household"], aid, **fields)
    return _account_summary(store.get_account(ctx["household"], aid), True)


def account_delete(ctx, aid):
    _own_account(ctx, aid)
    try:
        client("ssm").delete_parameter(Name=store.password_param(ctx["household"], aid))
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise
    table().delete_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"ACCOUNT#{aid}"})
    return {"ok": True, "message": "Stopped archiving this account. Photos already archived are kept."}


def account_link(ctx, aid):
    a = _own_account(ctx, aid)
    if a.get("status") in ("linking", "needs_code", "verifying") and store.now() - a.get("link_started", 0) < 900:
        raise HttpError(409, "Already connecting. Check your phone for the code.")
    if ctx["body"].get("password"):
        _save_password(ctx, aid, str(ctx["body"]["password"]))
    _start(a, "link")
    return _account_summary(store.get_account(ctx["household"], aid), True)


def account_code(ctx, aid):
    a = _own_account(ctx, aid)
    code = re.sub(r"\s+", "", str(ctx["body"].get("code", "")))
    if not re.fullmatch(r"\d{6}", code):
        raise HttpError(400, "Enter the 6-digit code")
    if a.get("status") != "needs_code":
        raise HttpError(409, "Apple isn't waiting for a code right now")
    store.update_account(ctx["household"], aid, pending_code=code, status="verifying", message="Checking the code…")
    return _account_summary(store.get_account(ctx["household"], aid), True)


def account_run(ctx, aid):
    a = _heal_run(_own_account(ctx, aid))
    if a.get("status") != "linked":
        raise HttpError(409, "Connect this iCloud account first")
    if (a.get("last_run") or {}).get("state") in ("starting", "running"):
        raise HttpError(409, "An archive run is already in progress")
    _start(a, "archive")
    return _account_summary(store.get_account(ctx["household"], aid), True)


# ---------- family members (admins) ----------
def members_list(ctx):
    members = store.list_members(ctx["household"])
    order = {"owner": 0, "admin": 1, "member": 2}
    members.sort(key=lambda m: (order.get(m["role"], 3), m["email"]))
    return {"members": [{"email": m["email"], "role": m["role"], "status": m.get("status", "invited"),
                         "name": m.get("first_name", ""), "last_seen": m.get("last_seen")} for m in members]}


def member_invite(ctx):
    email = str(ctx["body"].get("email", "")).strip().lower()
    role = ctx["body"].get("role", "member")
    if not EMAIL_RE.match(email):
        raise HttpError(400, "Enter a valid email address")
    if role not in ("admin", "member"):
        raise HttpError(400, "Role must be admin or member")
    other = store.household_of(email)
    if other == ctx["household"]:
        raise HttpError(409, "They already have access")
    if other:
        raise HttpError(409, "That email already belongs to another Keepsake family")
    store.put_member(ctx["household"], email, role, invited_by=ctx["email"])
    message = f"Invitation sent to {email}"
    try:
        auth.send_invitation(email, ctx.get("user_id"))
    except auth.AuthError:
        message = f"{email} can now sign in. (The invitation email couldn't be sent, so share the link with them.)"
    return {"ok": True, "message": message}


def member_update(ctx, email):
    email = email.lower()
    m = store.get_member(ctx["household"], email)
    role = ctx["body"].get("role")
    if not m:
        raise HttpError(404, "not found")
    if role not in ("admin", "member"):
        raise HttpError(400, "Role must be admin or member")
    if m["role"] == "owner" or email == ctx["email"]:
        raise HttpError(400, "You can't change that person's role")
    table().update_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"MEMBER#{email}"}, UpdateExpression="SET #r = :r",
                        ExpressionAttributeNames={"#r": "role"}, ExpressionAttributeValues={":r": role})
    return {"ok": True}


def member_remove(ctx, email):
    email = email.lower()
    m = store.get_member(ctx["household"], email)
    if not m:
        raise HttpError(404, "not found")
    if m["role"] == "owner" or email == ctx["email"]:
        raise HttpError(400, "You can't remove that person")
    store.delete_member(ctx["household"], email)  # their sessions stop working on the next request
    return {"ok": True}


def account_runs(ctx, aid):
    _own_account(ctx, aid)
    rows = table().query(KeyConditionExpression=Key("pk").eq(f"HH#{ctx['household']}") & Key("sk").begins_with(f"RUN#{aid}#"),
                         ScanIndexForward=False, Limit=24)["Items"]
    keep = ("state", "started", "finished", "files", "message", "exit_code")
    return {"runs": [{k: v for k, v in store.from_dynamo(r).items() if k in keep} for r in rows]}


ARCHIVER_LOG_GROUP = os.environ.get("ARCHIVER_LOG_GROUP", "")
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?\s*")
_TAG = re.compile(r"^\[[A-Za-z0-9_-]{1,40}\]\s*")
_LEVEL = re.compile(r"^(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\b:?\s*")
_PATHS = re.compile(r"(?:/[\w.-]+)*/(?:staging|batch|recent|extra|previews-out|recent-out)/")


def _activity_line(message: str) -> tuple[str, str] | None:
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


def account_activity(ctx, aid):
    """The latest archiver job's log for this account (link or archive run), newest last."""
    a = _own_account(ctx, aid)
    run = a.get("last_run") or {}
    task = run.get("task")
    if a.get("task") and (not task or int(a.get("link_started") or 0) > int(run.get("started") or 0)):
        task = a["task"]  # connecting is more recent than the last archive run
    out = {"running": run.get("state") in ("starting", "running") or a.get("status") in ("linking", "needs_code", "verifying"),
           "lines": []}
    if not task or not ARCHIVER_LOG_GROUP:
        return out
    stream = f"run/archiver/{task.rsplit('/', 1)[-1]}"
    try:
        events = client("logs").get_log_events(logGroupName=ARCHIVER_LOG_GROUP, logStreamName=stream,
                                               startFromHead=False, limit=150)["events"]
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceNotFoundException":  # task still starting
            return out
        raise
    for ev in events:
        line = _activity_line(ev.get("message", ""))
        if line:
            out["lines"].append({"t": ev["timestamp"] // 1000, "level": line[0], "text": line[1]})
    out["lines"] = out["lines"][-80:]
    return out


# ---------- favourites (per person) ----------
def items_batch(ctx):
    ids = [i for i in (ctx["qs"].get("ids") or "").split(",") if re.fullmatch(r"[0-9a-f]{20}", i)][:100]
    items = store.batch_get_items(ids)
    mine = [items[i] for i in ids if i in items and items[i].get("household") == ctx["household"]]
    return {"items": _cards(ctx, mine)}


def favorite_set(ctx, item_id):
    it = _own_item(ctx, item_id)
    table().put_item(Item={"pk": _fav_pk(ctx), "sk": f"ITEM#{item_id}", "item_id": item_id, "taken_at": it["taken_at"], "added": store.now()})
    return {"ok": True, "fav": True}


def favorite_unset(ctx, item_id):
    table().delete_item(Key={"pk": _fav_pk(ctx), "sk": f"ITEM#{item_id}"})
    return {"ok": True, "fav": False}


def favorites(ctx):
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(_fav_pk(ctx)))
    rows.sort(key=lambda r: r.get("taken_at", ""), reverse=True)
    items = store.batch_get_items([r["item_id"] for r in rows])
    return {"items": _cards(ctx, [items[r["item_id"]] for r in rows if r["item_id"] in items]), "next": None}


# ---------- albums (shared by the household) ----------
def _own_album(ctx, album_id: str) -> dict:
    a = store.get(f"HH#{ctx['household']}", f"ALBUM#{album_id}")
    if not a:
        raise HttpError(404, "not found")
    return a


def _album_cover(album: dict) -> str | None:
    cover = album.get("cover_item")
    it = store.get_item(cover) if cover else None
    return _url(it["thumb"]) if it else None


def albums_list(ctx):
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"HH#{ctx['household']}") & Key("sk").begins_with("ALBUM#"))
    rows.sort(key=lambda a: a.get("updated", a.get("created", 0)), reverse=True)
    return {"albums": [{"id": a["id"], "name": a["name"], "count": a.get("count", 0), "cover_url": _album_cover(a),
                        "created_by": a.get("created_by")} for a in rows]}


def album_create(ctx):
    name = str(ctx["body"].get("name", "")).strip()[:80]
    if not name:
        raise HttpError(400, "Give the album a name")
    album_id = secrets.token_hex(6)
    table().put_item(Item={"pk": f"HH#{ctx['household']}", "sk": f"ALBUM#{album_id}", "id": album_id, "name": name,
                           "count": 0, "created_by": ctx["email"], "created": store.now(), "updated": store.now()})
    if ctx["body"].get("item_ids"):
        _album_add(ctx, album_id, ctx["body"]["item_ids"])
    return {"id": album_id, "name": name}


def _album_add(ctx, album_id: str, item_ids: list) -> int:
    ids = [i for i in item_ids if isinstance(i, str) and re.fullmatch(r"[0-9a-f]{20}", i)][:500]
    items = store.batch_get_items(ids)
    added = 0
    for i in ids:
        it = items.get(i)
        if not it or it.get("household") != ctx["household"]:
            continue
        try:
            table().put_item(Item={"pk": f"ALBUM#{album_id}", "sk": f"ITEM#{i}", "item_id": i, "taken_at": it["taken_at"],
                                   "added_by": ctx["email"], "added": store.now()}, ConditionExpression="attribute_not_exists(pk)")
            added += 1
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    if added:
        first = next(i for i in ids if i in items)
        table().update_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"ALBUM#{album_id}"},
                            UpdateExpression="ADD #c :n SET updated = :t, cover_item = if_not_exists(cover_item, :i)",
                            ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": added, ":t": store.now(), ":i": first})
    return added


def album_get(ctx, album_id):
    a = _own_album(ctx, album_id)
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{album_id}"))
    rows.sort(key=lambda r: r.get("taken_at", ""), reverse=True)
    before = ctx["qs"].get("before")
    if before:
        rows = [r for r in rows if r.get("taken_at", "") < before]
    page = rows[:PAGE * 2]
    items = store.batch_get_items([r["item_id"] for r in page])
    cards = _cards(ctx, [items[r["item_id"]] for r in page if r["item_id"] in items])
    return {"album": {"id": a["id"], "name": a["name"], "count": a.get("count", 0), "created_by": a.get("created_by")},
            "items": cards, "next": page[-1]["taken_at"] if len(rows) > len(page) else None}


def album_update(ctx, album_id):
    _own_album(ctx, album_id)
    b, sets, vals = ctx["body"], [], {}
    if "name" in b:
        name = str(b["name"]).strip()[:80]
        if not name:
            raise HttpError(400, "Give the album a name")
        sets.append("#n = :n"); vals[":n"] = name
    if "cover" in b:
        _own_item(ctx, str(b["cover"]))
        sets.append("cover_item = :c"); vals[":c"] = str(b["cover"])
    if not sets:
        raise HttpError(400, "nothing to update")
    table().update_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"ALBUM#{album_id}"}, UpdateExpression="SET " + ", ".join(sets),
                        ExpressionAttributeValues=vals, **({"ExpressionAttributeNames": {"#n": "name"}} if "name" in b else {}))
    return {"ok": True}


def album_delete(ctx, album_id):
    _own_album(ctx, album_id)
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{album_id}"))
    with table().batch_writer() as bw:
        for r in rows:
            bw.delete_item(Key={"pk": r["pk"], "sk": r["sk"]})
    table().delete_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"ALBUM#{album_id}"})
    for sh in store.query_all(KeyConditionExpression=Key("pk").eq(f"HH#{ctx['household']}") & Key("sk").begins_with(f"SHARE#{album_id}#")):
        table().delete_item(Key={"pk": sh["pk"], "sk": sh["sk"]})  # its share links stop working
        table().delete_item(Key={"pk": f"SHARE#{sh['token']}", "sk": "META"})
    return {"ok": True, "message": "Album deleted. The photos themselves are kept."}


def album_add_items(ctx, album_id):
    _own_album(ctx, album_id)
    added = _album_add(ctx, album_id, ctx["body"].get("item_ids") or [])
    return {"ok": True, "added": added}


def album_remove_item(ctx, album_id, item_id):
    a = _own_album(ctx, album_id)
    try:
        table().delete_item(Key={"pk": f"ALBUM#{album_id}", "sk": f"ITEM#{item_id}"}, ConditionExpression="attribute_exists(pk)")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return {"ok": True}
        raise
    sets = "ADD #c :m SET updated = :t" + (" REMOVE cover_item" if a.get("cover_item") == item_id else "")
    table().update_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"ALBUM#{album_id}"}, UpdateExpression=sets,
                        ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":m": -1, ":t": store.now()})
    return {"ok": True}


# ---------- several photos at once ----------
MAX_BATCH = 500


def _ids(ctx) -> list[str]:
    ids = [i for i in (ctx["body"].get("item_ids") or []) if isinstance(i, str) and re.fullmatch(r"[0-9a-f]{20}", i)]
    if not ids:
        raise HttpError(400, "Choose some photos first")
    return list(dict.fromkeys(ids))[:MAX_BATCH]


def _own_items(ctx, ids: list[str]) -> list[dict]:
    items = store.batch_get_items(ids)
    return [items[i] for i in ids if i in items and items[i].get("household") == ctx["household"]]


def favorites_bulk(ctx):
    fav = bool(ctx["body"].get("fav", True))
    items = _own_items(ctx, _ids(ctx))
    with table().batch_writer() as w:
        for it in items:
            key = {"pk": _fav_pk(ctx), "sk": f"ITEM#{it['id']}"}
            if fav:
                w.put_item(Item={**key, "item_id": it["id"], "taken_at": it["taken_at"], "added": store.now()})
            else:
                w.delete_item(Key=key)
    return {"ok": True, "count": len(items), "fav": fav}


def album_remove_items(ctx, album_id):
    a = _own_album(ctx, album_id)
    removed = 0
    for item_id in _ids(ctx):
        try:
            table().delete_item(Key={"pk": f"ALBUM#{album_id}", "sk": f"ITEM#{item_id}"}, ConditionExpression="attribute_exists(pk)")
            removed += 1
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    if removed:
        drop_cover = a.get("cover_item") in ctx["body"]["item_ids"]
        table().update_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"ALBUM#{album_id}"},
                            UpdateExpression="ADD #c :m SET updated = :t" + (" REMOVE cover_item" if drop_cover else ""),
                            ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":m": -removed, ":t": store.now()})
    return {"ok": True, "removed": removed}


def _download_name(it: dict, ext: str) -> str:
    base = it.get("primary", "").rsplit("/", 1)[-1].rsplit(".", 1)[0] or it["id"]
    return f"{it['taken_at'][:10]} {re.sub(r'[^A-Za-z0-9_. -]', '_', base)}{ext}"


def items_download(ctx):
    """Signed links to the full-size previews (photos) and playable copies (videos), named by date."""
    files = []
    for it in _own_items(ctx, _ids(ctx)):
        if it.get("video") and it["type"] == "video":
            files.append({"id": it["id"], "name": _download_name(it, ".mp4"), "url": _url(it["video"])})
        else:
            files.append({"id": it["id"], "name": _download_name(it, ".jpg"), "url": _url(it["preview"])})
    return {"files": files}


def items_restore(ctx):
    started = 0
    for it in _own_items(ctx, _ids(ctx))[:100]:
        for f in it.get("files", []):
            try:
                client("s3").restore_object(Bucket=store.ARCHIVE_BUCKET, Key=f["key"], RestoreRequest={
                    "Days": 7, "GlacierJobParameters": {"Tier": "Standard"}})
                started += 1
            except ClientError as e:
                # already restoring/restored, not in deep storage, or a recent photo not archived yet
                if e.response["Error"]["Code"] not in ("RestoreAlreadyInProgress", "InvalidObjectState", "NoSuchKey", "404"):
                    raise
    return {"started": started, "message": "Getting the originals back. They're usually ready within 12 hours "
                                           "(open a photo to download it) and stay downloadable for 7 days."}


# ---------- share an album with a link (no account needed) ----------
SHARE_DAYS = (1, 7, 30, 90)


def _share_out(r: dict) -> dict:
    return {"token": r["token"], "expires": r["expires"], "created": r.get("created"), "created_by": r.get("created_by"),
            "views": r.get("views", 0)}


def _album_shares(hid: str, album_id: str) -> list[dict]:
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"HH#{hid}") & Key("sk").begins_with(f"SHARE#{album_id}#"))
    return [r for r in rows if r.get("expires", 0) > store.now()]


def album_shares(ctx, album_id):
    _own_album(ctx, album_id)
    return {"shares": [_share_out(r) for r in sorted(_album_shares(ctx["household"], album_id), key=lambda r: -r.get("created", 0))]}


def album_share_create(ctx, album_id):
    _own_album(ctx, album_id)
    days = int(ctx["body"].get("days") or 30)
    if days not in SHARE_DAYS:
        raise HttpError(400, "Choose how long the link works")
    if len(_album_shares(ctx["household"], album_id)) >= 20:
        raise HttpError(409, "This album has too many links. Turn some off first.")
    token = secrets.token_urlsafe(24)
    now = store.now()
    row = {"token": token, "album": album_id, "household": ctx["household"], "created": now, "created_by": ctx["email"],
           "expires": now + days * 86400, "ttl": now + days * 86400 + 86400}
    # one row to look the link up, one under the household to list/turn off links
    table().put_item(Item={"pk": f"SHARE#{token}", "sk": "META", **row})
    table().put_item(Item={"pk": f"HH#{ctx['household']}", "sk": f"SHARE#{album_id}#{token}", **row})
    return _share_out(row)


def album_share_delete(ctx, album_id, token):
    _own_album(ctx, album_id)
    table().delete_item(Key={"pk": f"HH#{ctx['household']}", "sk": f"SHARE#{album_id}#{token}"})
    table().delete_item(Key={"pk": f"SHARE#{token}", "sk": "META"})
    return {"ok": True}


def public_share(event, token: str) -> dict:
    """GET /api/public/shares/<token>: the shared album for anyone with the link. Only pictures and dates:
    no people's names, places, cameras or family details."""
    share = store.get(f"SHARE#{token}") if re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token) else None
    if not share or share.get("expires", 0) <= store.now():
        return _json(404, {"error": "This link has expired or been turned off."})
    a = store.get(f"HH#{share['household']}", f"ALBUM#{share['album']}")
    if not a:
        return _json(404, {"error": "This album no longer exists."})
    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"ALBUM#{share['album']}"))
    rows.sort(key=lambda r: (r.get("taken_at", ""), r["item_id"]), reverse=True)
    before = ((event.get("queryStringParameters") or {}).get("before") or "")
    if before:
        rows = [r for r in rows if (r.get("taken_at", ""), r["item_id"]) < tuple(before.split("|", 1) + [""])[:2]]
    page = rows[:PAGE * 2]
    items = store.batch_get_items([r["item_id"] for r in page])
    out = []
    for r in page:
        it = items.get(r["item_id"])
        if not it or it.get("household") != share["household"]:
            continue
        out.append({"id": it["id"], "type": it["type"], "taken_at": it["taken_at"], "duration": it.get("duration"),
                    "w": it.get("width"), "h": it.get("height"), "focus": _focus(it), "thumb_url": _signed(it["thumb"]),
                    "preview_url": _signed(it["preview"]), "video_url": _signed(it["video"]) if it.get("video") else None})
    if not before:  # count opens (not scrolling) on both copies of the link
        for key in ({"pk": f"SHARE#{token}", "sk": "META"}, {"pk": f"HH#{share['household']}", "sk": f"SHARE#{share['album']}#{token}"}):
            table().update_item(Key=key, UpdateExpression="ADD #v :one", ConditionExpression="attribute_exists(pk)",
                                ExpressionAttributeNames={"#v": "views"}, ExpressionAttributeValues={":one": 1})
    nxt = f"{page[-1].get('taken_at', '')}|{page[-1]['item_id']}" if len(rows) > len(page) else None
    hh = store.get_household(share["household"]) or {}
    r = _json(200, {"album": {"name": a["name"], "count": a.get("count", 0)}, "from": hh.get("name", ""),
                    "expires": share["expires"], "items": out, "next": nxt})
    r["headers"]["x-robots-tag"] = "noindex, nofollow"
    return r


# ---------- storage & savings ----------
PRICE_STANDARD_GB = float(os.environ.get("PRICE_STANDARD_GB", "0.025"))  # S3 Standard, US$/GB-month (Sydney)
PRICE_ARCHIVE_GB = float(os.environ.get("PRICE_ARCHIVE_GB", "0.002"))    # Glacier Deep Archive, US$/GB-month (Sydney)
GB = 1024 ** 3


def storage(ctx):
    accounts = sorted(store.list_accounts(ctx["household"]), key=lambda a: a.get("created", 0))
    out, totals = [], {"originals_bytes": 0, "originals_files": 0, "previews_bytes": 0, "freed_bytes": 0}
    for a in accounts:
        st = a.get("storage") or {}
        last_ok = (a.get("last_run") or {}).get("finished") if (a.get("last_run") or {}).get("state") == "ok" else None
        freeing = bool(a.get("delete_from_icloud"))
        # Everything archived is older than "Keep in iCloud", so once a run has finished with
        # "Free up iCloud space" on, all of it has left iCloud.
        freed = st.get("originals_bytes", 0) if freeing and last_ok and last_ok >= int(a.get("delete_enabled_at") or 0) else 0
        if (a.get("ledger") or {}).get("freed_bytes") is not None:  # exact, from the archive ledger
            freed = int(a["ledger"]["freed_bytes"])
        row = {"id": a["id"], "name": a["name"], "freeing": freeing, "freed_bytes": freed, "updated": st.get("updated"),
               **{k: st.get(k, 0) for k in ("originals_bytes", "originals_files", "previews_bytes", "videos_bytes")}}
        out.append(row)
        totals["originals_bytes"] += row["originals_bytes"]
        totals["originals_files"] += row["originals_files"]
        totals["previews_bytes"] += row["previews_bytes"] + row["videos_bytes"]
        totals["freed_bytes"] += freed
    cost = totals["originals_bytes"] / GB * PRICE_ARCHIVE_GB + totals["previews_bytes"] / GB * PRICE_STANDARD_GB
    return {"accounts": out, "totals": totals, "monthly_storage_usd": round(cost, 2),
            "prices": {"archive_gb": PRICE_ARCHIVE_GB, "standard_gb": PRICE_STANDARD_GB},
            "updated": min((r["updated"] for r in out if r["updated"]), default=None)}


def storage_refresh(ctx):
    client("lambda").invoke(FunctionName=ctx["fn"], InvocationType="Event",
                            Payload=json.dumps({"job": "storage_stats", "household": ctx["household"]}).encode())
    return {"ok": True, "message": "Counting your archive. This takes up to a minute."}


def storage_stats(household: str | None = None) -> dict:
    """Size up each account's archive in S3 (listing is free-ish: ~US$0.005 per 1,000 files)."""
    from concurrent.futures import ThreadPoolExecutor

    def size(prefix: str) -> tuple[int, int]:
        n = total = 0
        for page in client("s3").get_paginator("list_objects_v2").paginate(Bucket=store.ARCHIVE_BUCKET, Prefix=prefix):
            for o in page.get("Contents", []):
                n, total = n + 1, total + o["Size"]
        return n, total

    accounts = [a for a in store.all_accounts() if not household or a["household"] == household]
    jobs_ = {(a["household"], a["id"], kind): f"households/{a['household']}/{a['id']}/{kind}/"
             for a in accounts for kind in ("photos", "previews", "thumbs", "videos")}
    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = dict(zip(jobs_, pool.map(size, jobs_.values()), strict=True))
    for a in accounts:
        k = {kind: sizes[(a["household"], a["id"], kind)] for kind in ("photos", "previews", "thumbs", "videos")}
        stats = {"originals_files": k["photos"][0], "originals_bytes": k["photos"][1],
                 "previews_bytes": k["previews"][1] + k["thumbs"][1], "videos_bytes": k["videos"][1], "updated": store.now()}
        store.update_account(a["household"], a["id"], storage=stats)
    return {"accounts": len(accounts)}


# ---------- map ----------
def map_points(ctx):
    rows = store.query_all(IndexName="gsi3", KeyConditionExpression=Key("gsi3pk").eq(f"GEO#{ctx['household']}"))
    want = ctx["qs"].get("account")
    pts = [[r["id"], round(float(r["lat"]), 5), round(float(r["lon"]), 5), r["taken_at"][:10]]
           for r in rows if "lat" in r and (not want or want == "all" or r.get("member") == want)]
    return {"points": pts}


# ---------- on this day ----------
def memories(ctx):
    try:
        offset = int(ctx["qs"].get("tz", "0"))
    except ValueError:
        offset = 0
    offset = max(-14 * 60, min(14 * 60, offset))
    tz = dt.timezone(dt.timedelta(minutes=offset))
    today = dt.datetime.now(tz).date()
    accounts = [a["id"] for a in store.list_accounts(ctx["household"])]
    oldest = None
    for aid in accounts:
        r = table().query(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(_tl_key(ctx, aid)), Limit=1)["Items"]
        if r:
            y = int(r[0]["gsi1sk"][:4])
            oldest = y if oldest is None else min(oldest, y)
    groups = []
    if oldest is not None:
        people = _people_map(ctx["household"])
        favs = _favs(ctx)
        for year in range(today.year - 1, oldest - 1, -1):
            try:
                day = today.replace(year=year)
            except ValueError:  # 29 February
                continue
            start = dt.datetime.combine(day, dt.time(), tz).astimezone(dt.timezone.utc)
            end = start + dt.timedelta(days=1)
            lo, hi = start.strftime("%Y-%m-%dT%H:%M:%SZ"), end.strftime("%Y-%m-%dT%H:%M:%SZ")
            found = []
            for aid in accounts:
                found += table().query(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(_tl_key(ctx, aid)) & Key("gsi1sk").between(lo, hi),
                                       Limit=40)["Items"]
            if found:
                found = sorted((store.from_dynamo(i) for i in found), key=lambda i: i["taken_at"])
                groups.append({"year": year, "years_ago": today.year - year, "count": len(found),
                               "items": [_card(i, people, favs) for i in found[:24]]})
    return {"date": today.isoformat(), "groups": groups}


# ---------- background jobs ----------
def run_job(event):
    if event["job"] == "merge":
        merge_people(event["from"], event["into"])
    elif event["job"] == "dispatch":
        return jobs.dispatch(event)
    elif event["job"] == "check_sessions":
        return jobs.check_sessions(event)
    elif event["job"] == "storage_stats":
        return storage_stats(event.get("household"))
    elif event["job"] == "daily":
        return {"sessions": jobs.check_sessions(event), "storage": storage_stats()}
    elif event["job"] == "backfill":
        return backfill()
    return {"ok": True}


def backfill() -> dict:
    """Bring items indexed by an older version up to date: map index fields, and the per-month counts
    behind the timeline's year rail (recounted from scratch, so it also repairs any drift)."""
    from indexer import geo_fields

    updated = 0
    for acc in store.all_accounts():
        rows = store.query_all(IndexName="gsi1", KeyConditionExpression=Key("gsi1pk").eq(f"TL#{acc['household']}#{acc['id']}"))
        months: dict[str, int] = {}
        for it in rows:
            months[it["taken_at"][:7]] = months.get(it["taken_at"][:7], 0) + 1
        pk = f"MONTHS#{acc['household']}"
        old = store.query_all(KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with(f"{acc['id']}#"))
        with table().batch_writer() as w:
            for r in old:
                if r["sk"].rpartition("#")[2] not in months:
                    w.delete_item(Key={"pk": pk, "sk": r["sk"]})
            for m, n in months.items():
                w.put_item(Item={"pk": pk, "sk": f"{acc['id']}#{m}", "count": n})
        for it in rows:
            geo = geo_fields(it) if it.get("gps") and "gsi3pk" not in it else {}
            if geo:
                table().update_item(Key={"pk": it["pk"], "sk": "META"},
                                    UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in geo),
                                    ExpressionAttributeNames={f"#{k}": k for k in geo},
                                    ExpressionAttributeValues=to_dynamo({f":{k}": v for k, v in geo.items()}))
                updated += 1
    print(json.dumps({"level": "info", "msg": "backfill done", "updated": updated}))
    return {"updated": updated}


def merge_people(src: str, dst: str) -> None:
    t = table()
    src_p, dst_p = store.get_person(src) or {}, store.get_person(dst) or {}
    links = store.person_links(src, "")
    with t.batch_writer() as bw:
        for link in links:
            if link["sk"] == "META":
                continue
            bw.put_item(Item=to_dynamo({**link, "pk": f"PERSON#{dst}"}))
            bw.delete_item(Key={"pk": link["pk"], "sk": link["sk"]})
    for link in links:
        if link["sk"].startswith("FACE#"):
            t.update_item(Key={"pk": link["sk"], "sk": "META"}, UpdateExpression="SET person_id = :d",
                          ExpressionAttributeValues={":d": dst})
        elif link["sk"].startswith("ITEM#"):
            it = store.get_item(link["item_id"])
            if it:
                faces = [{**f, "person_id": dst if f["person_id"] == src else f["person_id"]} for f in it.get("faces", [])]
                t.update_item(Key={"pk": f"ITEM#{it['id']}", "sk": "META"}, UpdateExpression="SET faces = :f, people = :p",
                              ExpressionAttributeValues=to_dynamo({":f": faces, ":p": sorted({f["person_id"] for f in faces})}))
    extra = [src_p["name"]] if src_p.get("name") and src_p.get("name") != dst_p.get("name") else []
    aliases = sorted(set(dst_p.get("aliases", []) + src_p.get("aliases", []) + extra))
    t.update_item(Key={"pk": f"PERSON#{dst}", "sk": "META"},
                  UpdateExpression="SET aliases = :a, me_for = :m, #n = :n ADD face_count :c",
                  ExpressionAttributeNames={"#n": "name"},
                  ExpressionAttributeValues=to_dynamo({
                      ":a": aliases, ":m": sorted(set(dst_p.get("me_for", []) + src_p.get("me_for", []))),
                      ":n": dst_p.get("name") or src_p.get("name", ""), ":c": int(src_p.get("face_count", 0))}))
    t.update_item(Key={"pk": f"PERSON#{src}", "sk": "META"}, UpdateExpression="SET face_count = :z, merged_at = :t",
                  ExpressionAttributeValues={":z": 0, ":t": int(time.time())})


ACCOUNT = r"([a-z0-9-]{1,24})"
ROUTES = [  # method, path, handler, admin only
    ("GET", r"/api/me", me, False),
    ("PATCH", r"/api/household", household_update, True),
    ("GET", r"/api/timeline", timeline, False),
    ("GET", r"/api/timeline/months", timeline_months, False),
    ("GET", r"/api/search", search, False),
    ("GET", r"/api/items", items_batch, False),
    ("GET", r"/api/items/([0-9a-f]{20})", item_detail, False),
    ("PUT", r"/api/items/([0-9a-f]{20})/favorite", favorite_set, False),
    ("DELETE", r"/api/items/([0-9a-f]{20})/favorite", favorite_unset, False),
    ("GET", r"/api/favorites", favorites, False),
    ("GET", r"/api/albums", albums_list, False),
    ("POST", r"/api/albums", album_create, False),
    ("GET", r"/api/albums/([0-9a-f]{12})", album_get, False),
    ("PATCH", r"/api/albums/([0-9a-f]{12})", album_update, False),
    ("DELETE", r"/api/albums/([0-9a-f]{12})", album_delete, False),
    ("POST", r"/api/albums/([0-9a-f]{12})/items", album_add_items, False),
    ("DELETE", r"/api/albums/([0-9a-f]{12})/items/([0-9a-f]{20})", album_remove_item, False),
    ("GET", r"/api/map", map_points, False),
    ("GET", r"/api/memories", memories, False),
    ("POST", r"/api/items/([0-9a-f]{20})/restore", item_restore, False),
    ("POST", r"/api/items/download", items_download, False),
    ("POST", r"/api/items/restore", items_restore, False),
    ("POST", r"/api/favorites", favorites_bulk, False),
    ("POST", r"/api/albums/([0-9a-f]{12})/items/remove", album_remove_items, False),
    ("GET", r"/api/albums/([0-9a-f]{12})/shares", album_shares, False),
    ("POST", r"/api/albums/([0-9a-f]{12})/shares", album_share_create, False),
    ("DELETE", r"/api/albums/([0-9a-f]{12})/shares/([A-Za-z0-9_-]{20,64})", album_share_delete, False),
    ("GET", r"/api/storage", storage, True),
    ("POST", r"/api/storage/refresh", storage_refresh, True),
    ("GET", r"/api/people", people_list, False),
    ("GET", r"/api/people/([0-9a-f]{12})/items", person_items, False),
    ("PATCH", r"/api/people/([0-9a-f]{12})", person_update, False),
    ("POST", r"/api/people/([0-9a-f]{12})/merge", person_merge, False),
    ("GET", r"/api/accounts", accounts_list, True),
    ("POST", r"/api/accounts", account_create, True),
    ("GET", rf"/api/accounts/{ACCOUNT}", account_get, True),
    ("PATCH", rf"/api/accounts/{ACCOUNT}", account_update, True),
    ("DELETE", rf"/api/accounts/{ACCOUNT}", account_delete, True),
    ("POST", rf"/api/accounts/{ACCOUNT}/link", account_link, True),
    ("POST", rf"/api/accounts/{ACCOUNT}/code", account_code, True),
    ("POST", rf"/api/accounts/{ACCOUNT}/run", account_run, True),
    ("GET", rf"/api/accounts/{ACCOUNT}/runs", account_runs, True),
    ("GET", rf"/api/accounts/{ACCOUNT}/activity", account_activity, True),
    ("GET", r"/api/members", members_list, True),
    ("POST", r"/api/members", member_invite, True),
    ("PATCH", r"/api/members/([^/]+)", member_update, True),
    ("DELETE", r"/api/members/([^/]+)", member_remove, True),
]
