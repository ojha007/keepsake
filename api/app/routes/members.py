"""Who can sign in to the family's Keepsake (admins)."""
from __future__ import annotations

import auth
import store
from services.accounts import EMAIL_RE
from web.http import HttpError, Request
from web.router import Access, router

ROLES = ("admin", "member")
ORDER = {"owner": 0, "admin": 1, "member": 2}


def _role(raw) -> str:
    if raw not in ROLES:
        raise HttpError(400, "Role must be admin or member")
    return raw


def _changeable(req: Request, email: str) -> dict:
    """A member other than the owner and yourself."""
    m = store.get_member(req.household, email)
    if not m:
        raise HttpError(404, "not found")
    if m["role"] == "owner" or email == req.email:
        raise HttpError(400, "You can't change that person's access")
    return m


@router.get("/api/members", access=Access.ADMIN)
def members_list(req: Request):
    members = sorted(store.list_members(req.household), key=lambda m: (ORDER.get(m["role"], 3), m["email"]))
    return {"members": [{"email": m["email"], "role": m["role"], "status": m.get("status", "invited"),
                         "name": m.get("first_name", ""), "last_seen": m.get("last_seen")} for m in members]}


@router.post("/api/members", access=Access.ADMIN)
def member_invite(req: Request):
    """{email, role}: WorkOS emails them an invitation."""
    email = str(req.body.get("email", "")).strip().lower()
    if not EMAIL_RE.match(email):
        raise HttpError(400, "Enter a valid email address")
    role = _role(req.body.get("role", "member"))
    other = store.household_of(email)
    if other == req.household:
        raise HttpError(409, "They already have access")
    if other:
        raise HttpError(409, "That email already belongs to another Keepsake family")
    store.put_member(req.household, email, role, invited_by=req.email)
    try:
        auth.send_invitation(email, req.user_id)
        message = f"Invitation sent to {email}"
    except auth.AuthError:
        message = f"{email} can now sign in. (The invitation email couldn't be sent, so share the link with them.)"
    return {"ok": True, "message": message}


@router.patch("/api/members/{email}", access=Access.ADMIN)
def member_update(req: Request, email: str):
    """{role}"""
    email = email.lower()
    _changeable(req, email)
    store.set_fields(f"HH#{req.household}", f"MEMBER#{email}", role=_role(req.body.get("role")))
    return {"ok": True}


@router.delete("/api/members/{email}", access=Access.ADMIN)
def member_remove(req: Request, email: str):
    email = email.lower()
    _changeable(req, email)
    store.delete_member(req.household, email)  # their sessions stop working on the next request...
    auth.end_all_sessions(email)               # ...and are removed now
    return {"ok": True}
