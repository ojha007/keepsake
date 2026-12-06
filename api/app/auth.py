"""Sign-in with WorkOS AuthKit (server-side code flow) and Keepsake's own browser sessions.

  GET  /api/auth/login?next=/people     -> redirect to the AuthKit sign-in page
  GET  /api/auth/callback?code&state    -> WorkOS sends the user back here; we create a session cookie
  POST /api/auth/logout                 -> end the session; returns the WorkOS sign-out URL

Why server-side: the WorkOS secret key never reaches the browser, and the session lives in an
HttpOnly, Secure, SameSite cookie on the app's own domain (CloudFront serves /api on the same origin),
so it works on the default *.cloudfront.net address without a custom domain.

Who may sign in is decided here, not in WorkOS:
  - emails in OWNER_EMAILS become owners of the default household on first sign-in;
  - people invited from Settings (a MEMBER record) join that household;
  - anyone else is turned away, unless OPEN_SIGNUP=true (future hosted mode), in which case they get
    a brand-new household of their own.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request

import store

WORKOS_API = os.environ.get("WORKOS_API", "https://api.workos.com")
WORKOS_CLIENT_ID = os.environ.get("WORKOS_CLIENT_ID", "")
WORKOS_KEY_PARAM = os.environ.get("WORKOS_API_KEY_PARAM", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
OWNER_EMAILS = {e.strip().lower() for e in os.environ.get("OWNER_EMAILS", "").split(",") if e.strip()}
OPEN_SIGNUP = os.environ.get("OPEN_SIGNUP", "false") == "true"
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "30"))
SESSION_COOKIE = "__Host-keepsake"
STATE_COOKIE = "__Host-keepsake-state"

_api_key: str | None = None


class AuthError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ---------- WorkOS HTTP ----------
def api_key() -> str:
    global _api_key
    if _api_key is None:
        _api_key = store.client("ssm").get_parameter(Name=WORKOS_KEY_PARAM, WithDecryption=True)["Parameter"]["Value"]
    return _api_key


def workos(method: str, path: str, body: dict | None = None) -> dict:
    """Call the WorkOS API. Kept tiny on purpose: two endpoints, no SDK."""
    req = urllib.request.Request(
        f"{WORKOS_API}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json", "User-Agent": "keepsake"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        print(json.dumps({"level": "error", "msg": "workos error", "status": e.code, "path": path, "detail": detail}))
        raise AuthError(502, "Sign-in service error. Please try again.") from e


def send_invitation(email: str, inviter_user_id: str | None) -> None:
    body = {"email": email, "expires_in_days": 14}
    if inviter_user_id:
        body["inviter_user_id"] = inviter_user_id
    workos("POST", "/user_management/invitations", body)


# ---------- cookies ----------
def cookie(name: str, value: str, max_age: int) -> str:
    return f"{name}={value}; Path=/; Max-Age={max_age}; Secure; HttpOnly; SameSite=Lax"


def read_cookie(event: dict, name: str) -> str | None:
    for c in event.get("cookies") or []:
        k, _, v = c.partition("=")
        if k.strip() == name:
            return v.strip()
    return None


def redirect(location: str, cookies: list[str] | None = None) -> dict:
    return {"statusCode": 302, "headers": {"location": location, "cache-control": "no-store"}, "cookies": cookies or []}


def _safe_next(path: str | None) -> str:
    """Only a path on this site. Browsers treat "/\\evil.com" like "//evil.com", so backslashes (and control
    characters) are refused too: otherwise a crafted sign-in link could bounce someone to another site."""
    if (not path or not path.startswith("/") or path.startswith("//") or "\\" in path
            or any(ord(c) < 32 or ord(c) == 127 for c in path)):
        return "/"
    return path[:1000]


# ---------- sessions ----------
# The table only holds a hash of each session cookie, so a copy of the table (a backup, an export) can't be used to
# sign in. Each session is also listed under its person (USERSESS#<email>) for "Sign out everywhere".
def _session_key(sid: str) -> dict:
    return {"pk": "SESSION#h:" + hashlib.sha256(sid.encode()).hexdigest(), "sk": "META"}


def _new_session(sid: str, item: dict) -> None:
    key = _session_key(sid)
    store.table().put_item(Item={**key, **item})
    store.table().put_item(Item={"pk": f"USERSESS#{item['email']}", "sk": key["pk"], "ttl": item["ttl"]})


def _load_session(sid: str) -> dict | None:
    """The session for this cookie. Sessions from before December 2026 (stored under the raw cookie value) aren't
    accepted any more: everyone signs in once more, and any copy of those old values is useless. Their rows expire
    by themselves (TTL)."""
    return store.get(_session_key(sid)["pk"]) if sid else None


def _end_session(sid: str, email: str | None = None) -> None:
    key = _session_key(sid)
    store.table().delete_item(Key=key)
    if email:
        store.table().delete_item(Key={"pk": f"USERSESS#{email}", "sk": key["pk"]})


def end_all_sessions(email: str) -> int:
    """Sign this person out on every device. Returns how many sessions ended."""
    from boto3.dynamodb.conditions import Key

    rows = store.query_all(KeyConditionExpression=Key("pk").eq(f"USERSESS#{email}"))
    for r in rows:
        store.table().delete_item(Key={"pk": r["sk"], "sk": "META"})
        store.table().delete_item(Key={"pk": r["pk"], "sk": r["sk"]})
    return len(rows)


# ---------- flow ----------
def login(event: dict) -> dict:
    if not WORKOS_CLIENT_ID:
        raise AuthError(500, "Sign-in isn't configured (WORKOS_CLIENT_ID)")
    qs = event.get("queryStringParameters") or {}
    state = secrets.token_urlsafe(24)
    store.table().put_item(Item={"pk": f"AUTH#{state}", "sk": "META", "next": _safe_next(qs.get("next")),
                                 "ttl": store.now() + 600})
    params = {"response_type": "code", "client_id": WORKOS_CLIENT_ID, "provider": "authkit",
              "redirect_uri": f"{PUBLIC_URL}/api/auth/callback", "state": state}
    if qs.get("screen") in ("sign-up", "sign-in"):
        params["screen_hint"] = qs["screen"]
    return redirect(f"{WORKOS_API}/user_management/authorize?{urllib.parse.urlencode(params)}",
                    [cookie(STATE_COOKIE, state, 600)])


def callback(event: dict) -> dict:
    qs = event.get("queryStringParameters") or {}
    state, code = qs.get("state", ""), qs.get("code", "")
    pending = store.get(f"AUTH#{state}") if state else None
    clear_state = cookie(STATE_COOKIE, "", 0)
    if not code or not pending or read_cookie(event, STATE_COOKIE) != state or pending.get("ttl", 0) < store.now():
        return redirect("/signin?error=expired", [clear_state])
    store.table().delete_item(Key={"pk": f"AUTH#{state}", "sk": "META"})

    result = workos("POST", "/user_management/authenticate", {
        "client_id": WORKOS_CLIENT_ID, "client_secret": api_key(), "grant_type": "authorization_code", "code": code})
    user = result.get("user") or {}
    email = (user.get("email") or "").lower()
    if not email or user.get("email_verified") is False:
        return redirect("/signin?error=unverified", [clear_state])

    hid = admit(email)
    if not hid:
        return redirect(f"/signin?error=no_access&email={urllib.parse.quote(email)}", [clear_state])
    member = store.get_member(hid, email)
    store.table().update_item(
        Key={"pk": f"HH#{hid}", "sk": f"MEMBER#{email}"},
        UpdateExpression="SET #s = :a, user_id = :u, first_name = :f, last_seen = :t",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":a": "active", ":u": user.get("id"), ":f": user.get("first_name") or "", ":t": store.now()})

    sid = secrets.token_urlsafe(32)
    _new_session(sid, {"email": email, "household": hid, "user_id": user.get("id"),
                       "workos_session": _claim(result.get("access_token"), "sid"), "created": store.now(),
                       "ttl": store.now() + SESSION_DAYS * 86400})
    print(json.dumps({"level": "info", "msg": "signed in", "household": hid, "role": member["role"]}))
    return redirect(pending.get("next", "/"), [clear_state, cookie(SESSION_COOKIE, sid, SESSION_DAYS * 86400)])


def admit(email: str) -> str | None:
    """Household this email may use, creating membership for owners / open sign-up. None = no access."""
    hid = store.household_of(email)
    if hid:
        return hid
    if email in OWNER_EMAILS:
        store.ensure_household(store.DEFAULT_HOUSEHOLD, "Our family")
        store.put_member(store.DEFAULT_HOUSEHOLD, email, "owner", status="active")
        return store.DEFAULT_HOUSEHOLD
    if OPEN_SIGNUP:
        hid = secrets.token_hex(6)
        store.ensure_household(hid, f"{email.split('@')[0].title()}'s family")
        store.put_member(hid, email, "owner", status="active")
        return hid
    return None


def logout(event: dict) -> dict:
    sid = read_cookie(event, SESSION_COOKIE)
    session = _load_session(sid) if sid else None
    if sid:
        _end_session(sid, session.get("email") if session else None)
    url = f"{PUBLIC_URL}/signin"
    if session and session.get("workos_session"):
        url = f"{WORKOS_API}/user_management/sessions/logout?" + urllib.parse.urlencode(
            {"session_id": session["workos_session"], "return_to": f"{PUBLIC_URL}/signin"})
    return {"statusCode": 200, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "cookies": [cookie(SESSION_COOKIE, "", 0)], "body": json.dumps({"logout_url": url})}


def current_user(event: dict) -> dict:
    """The signed-in user for this request: {email, household, role, user_id}. Raises AuthError(401)."""
    sid = read_cookie(event, SESSION_COOKIE)
    session = _load_session(sid) if sid else None
    if not session or session.get("ttl", 0) < store.now():
        raise AuthError(401, "Please sign in")
    member = store.get_member(session["household"], session["email"])
    if not member:  # removed from the family since signing in
        _end_session(sid, session["email"])
        raise AuthError(401, "Your access has been removed")
    return {"email": session["email"], "household": session["household"], "role": member["role"],
            "user_id": session.get("user_id")}


def _claim(jwt: str | None, name: str) -> str | None:
    """Read one claim from a JWT we just received over TLS from WorkOS (used only for sign-out)."""
    try:
        payload = jwt.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get(name)
    except Exception:  # noqa: BLE001
        return None
