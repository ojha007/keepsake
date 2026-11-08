#!/usr/bin/env python3
"""Tiny bridge between the archiver and Keepsake's database / secrets.

Importable (archive.py uses the functions) and a command line (the icloudpd fallback script uses that):

    state.py password                      print the account's iCloud password (from SSM)
    state.py set status=linked message=…   update fields on the account record (shown in the web app)
    state.py run state=running files=12    update the account's last_run (state=ok|failed also saves it to history)
    state.py wait-code [seconds]           wait for the 2FA code typed into the website, print it
    state.py session COOKIE_DIR            save when Apple's trust in this session runs out (session_expires)

Uses HOUSEHOLD_ID, ACCOUNT_ID, TABLE, PROJECT and AWS_REGION from the environment.
"""
from __future__ import annotations

import glob
import http.cookiejar
import os
import sys
import time
from functools import cache

import boto3
from botocore.exceptions import ClientError

SESSION_DAYS = 60  # Apple asks for a new 2FA code about every 2 months; used if the cookie doesn't say


def _ids() -> tuple[str, str]:
    return os.environ["HOUSEHOLD_ID"], os.environ["ACCOUNT_ID"]


def _region() -> str:
    return os.environ.get("AWS_REGION", "ap-southeast-2")


@cache
def table():
    return boto3.resource("dynamodb", region_name=_region()).Table(os.environ["TABLE"])


def key() -> dict:
    hid, aid = _ids()
    return {"pk": f"HH#{hid}", "sk": f"ACCOUNT#{aid}"}


def _update(expr_parts, names, values):
    kw = {"ExpressionAttributeNames": names} if names else {}
    table().update_item(Key=key(), UpdateExpression="SET " + ", ".join(expr_parts), ExpressionAttributeValues=values,
                        ConditionExpression="attribute_exists(pk)", **kw)


def account() -> dict:
    return table().get_item(Key=key(), ConsistentRead=True).get("Item") or {}


def password() -> str:
    hid, aid = _ids()
    name = f"/{os.environ.get('PROJECT', 'keepsake')}/accounts/{hid}/{aid}/icloud-password"
    return boto3.client("ssm", region_name=_region()).get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def set_fields(**fields) -> None:
    """Update fields on the account record."""
    if fields:
        _update([f"#{k} = :{k}" for k in fields], {f"#{k}": k for k in fields}, {f":{k}": v for k, v in fields.items()})


def run_fields(**fields) -> None:
    """Update the account's last_run; a finished run (state ok/failed) is also saved to the run history."""
    hid, aid = _ids()
    fields = {**fields, "updated": int(time.time())}
    try:
        _update([f"last_run.#{k} = :{k}" for k in fields], {f"#{k}": k for k in fields}, {f":{k}": v for k, v in fields.items()})
    except ClientError:  # no last_run map yet
        _update(["last_run = :r"], {}, {":r": fields})
    if fields.get("state") in ("ok", "failed"):
        run = account().get("last_run") or fields
        started = int(run.get("started") or fields.get("finished") or time.time())
        table().put_item(Item={"pk": f"HH#{hid}", "sk": f"RUN#{aid}#{started:012d}", "account": aid, **run})


def trust_expiry(cookie_dir: str) -> int | None:
    """Expiry of Apple's 2FA trust cookie (X-APPLE-WEBAUTH-HSA-TRUST) in the saved session, if present."""
    best = None
    for path in glob.glob(os.path.join(cookie_dir, "*")):
        jar = http.cookiejar.LWPCookieJar()
        try:
            jar.load(path, ignore_discard=True, ignore_expires=True)
        except (OSError, http.cookiejar.LoadError, ValueError, UnicodeDecodeError):
            continue
        for c in jar:
            if "HSA-TRUST" in c.name.upper() and c.expires:
                best = c.expires if best is None else min(best, c.expires)
    return int(best) if best else None


def record_session(cookie_dir: str) -> tuple[int, str]:
    expires, source = trust_expiry(cookie_dir), "apple"
    if not expires:
        expires = int(account().get("linked_at") or time.time()) + SESSION_DAYS * 86400
        source = "estimate"
    _update(["session_expires = :e", "session_source = :s"], {}, {":e": expires, ":s": source})
    return expires, source


def wait_code(seconds: int = 600) -> str | None:
    """Wait for the 2FA code typed into the website (the API stores it on the account as pending_code)."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        code = account().get("pending_code")
        if code:
            table().update_item(Key=key(), UpdateExpression="REMOVE pending_code")
            return str(code)
        time.sleep(3)
    return None


def _parse(args):
    out = {}
    for a in args:
        k, _, v = a.partition("=")
        out[k] = int(v) if v.isdigit() else v
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "password":
        print(password())
    elif cmd == "set":
        set_fields(**_parse(args))
    elif cmd == "run":
        run_fields(**_parse(args))
    elif cmd == "session":
        print(*record_session(args[0]))
    elif cmd == "wait-code":
        code = wait_code(int(args[0]) if args else 600)
        if not code:
            return 1
        print(code)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
