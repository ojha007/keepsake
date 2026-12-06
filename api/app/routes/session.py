"""Signing in and out (WorkOS AuthKit, see auth.py), who am I, and the household's name."""
from __future__ import annotations

import json

import auth
import media
import store
from services import accounts
from web.http import HttpError, Request, Response
from web.router import Access, router


@router.get("/api/auth/login", access=Access.PUBLIC)
def login(req: Request):
    return auth.login(req.event)


@router.get("/api/auth/callback", access=Access.PUBLIC)
def callback(req: Request):
    return auth.callback(req.event)


@router.post("/api/auth/logout", access=Access.PUBLIC)  # works even if the session has already expired
def logout(req: Request):
    resp = auth.logout(req.event)
    resp["cookies"] = [*resp.get("cookies", []), *media.clear()]
    return resp


@router.post("/api/auth/logout-all", access=Access.MEMBER)
def logout_all(req: Request):
    """Sign out on every device (a lost phone, a shared computer), this one included."""
    n = auth.end_all_sessions(req.email)
    resp = auth.logout(req.event)
    resp["cookies"] = [*resp.get("cookies", []), *media.clear()]
    body = json.loads(resp["body"])
    resp["body"] = json.dumps({**body, "ended": max(n, 1)})
    return resp


@router.get("/api/me", access=Access.MEMBER)
def me(req: Request):
    hh = store.get_household(req.household) or {"id": req.household, "name": "Our family"}
    linked = sorted(store.list_accounts(req.household), key=lambda a: a.get("created", 0))
    mine = next((p for p in store.list_people(req.household) if req.email in p.get("me_for", [])), None)
    body = {"email": req.email, "role": req.role, "admin": req.admin, "household": {"id": hh["id"], "name": hh["name"]},
            "accounts": [accounts.summary(a, False) for a in linked], "me_person": mine["id"] if mine else None,
            "setup_needed": req.admin and not linked}
    # photos load through CloudFront with cookies that only unlock this household's previews (see media.py)
    return Response(200, body, cookies=media.cookies(req.household, auth.PUBLIC_URL) if media.enabled() else [])


@router.patch("/api/household", access=Access.ADMIN)
def household_update(req: Request):
    name = str(req.body.get("name", "")).strip()[:60]
    if not name:
        raise HttpError(400, "Enter a name")
    store.set_fields(f"HH#{req.household}", "META", name=name)
    return {"ok": True}
