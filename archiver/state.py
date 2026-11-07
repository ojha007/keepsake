#!/usr/bin/env python3
"""Tiny bridge between the archiver (bash) and Keepsake's database / secrets.

    state.py password                      print the account's iCloud password (from SSM)
    state.py set status=linked message=…   update fields on the account record (shown in the web app)
    state.py run state=running files=12    update the account's last_run (state=ok|failed also saves it to history)
    state.py wait-code [seconds]           wait for the 2FA code typed into the website, print it
    state.py session COOKIE_DIR            save when Apple's trust in this session runs out (session_expires)

Uses HOUSEHOLD_ID, ACCOUNT_ID, TABLE, PROJECT and AWS_REGION from the environment.
"""
import glob
import http.cookiejar
import os
import sys
import time

import boto3
from botocore.exceptions import ClientError

HID, AID = os.environ["HOUSEHOLD_ID"], os.environ["ACCOUNT_ID"]
REGION = os.environ.get("AWS_REGION", "ap-southeast-2")
KEY = {"pk": f"HH#{HID}", "sk": f"ACCOUNT#{AID}"}
table = boto3.resource("dynamodb", region_name=REGION).Table(os.environ["TABLE"])


def parse(args):
    out = {}
    for a in args:
        k, _, v = a.partition("=")
        out[k] = int(v) if v.isdigit() else v
    return out


def update(expr_parts, names, values):
    kw = {"ExpressionAttributeNames": names} if names else {}
    table.update_item(Key=KEY, UpdateExpression="SET " + ", ".join(expr_parts), ExpressionAttributeValues=values,
                      ConditionExpression="attribute_exists(pk)", **kw)


SESSION_DAYS = 60  # Apple asks for a new 2FA code about every 2 months; used if the cookie doesn't say


def trust_expiry(cookie_dir: str) -> int | None:
    """Expiry of Apple's 2FA trust cookie (X-APPLE-WEBAUTH-HSA-TRUST) in the saved session, if present."""
    best = None
    for path in glob.glob(os.path.join(cookie_dir, "*")):
        jar = http.cookiejar.LWPCookieJar()
        try:
            jar.load(path, ignore_discard=True, ignore_expires=True)
        except (OSError, http.cookiejar.LoadError, ValueError):
            continue
        for c in jar:
            if "HSA-TRUST" in c.name.upper() and c.expires:
                best = c.expires if best is None else min(best, c.expires)
    return int(best) if best else None


def main():
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "password":
        name = f"/{os.environ.get('PROJECT', 'keepsake')}/accounts/{HID}/{AID}/icloud-password"
        print(boto3.client("ssm", region_name=REGION).get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"])
    elif cmd == "set":
        fields = parse(args)
        update([f"#{k} = :{k}" for k in fields], {f"#{k}": k for k in fields}, {f":{k}": v for k, v in fields.items()})
    elif cmd == "run":
        fields = {**parse(args), "updated": int(time.time())}
        parts = [f"last_run.#{k} = :{k}" for k in fields]
        try:
            update(parts, {f"#{k}": k for k in fields}, {f":{k}": v for k, v in fields.items()})
        except ClientError:  # no last_run map yet
            update(["last_run = :r"], {}, {":r": fields})
        if fields.get("state") in ("ok", "failed"):  # finished: keep it in the run history too
            run = (table.get_item(Key=KEY, ConsistentRead=True).get("Item") or {}).get("last_run") or fields
            started = int(run.get("started") or fields.get("finished") or time.time())
            table.put_item(Item={"pk": KEY["pk"], "sk": f"RUN#{AID}#{started:012d}", "account": AID, **run})
    elif cmd == "session":
        expires = trust_expiry(args[0])
        source = "apple"
        if not expires:
            item = table.get_item(Key=KEY, ConsistentRead=True).get("Item") or {}
            expires = int(item.get("linked_at") or time.time()) + SESSION_DAYS * 86400
            source = "estimate"
        update(["session_expires = :e", "session_source = :s"], {}, {":e": expires, ":s": source})
        print(expires, source)
    elif cmd == "wait-code":
        deadline = time.time() + (int(args[0]) if args else 600)
        while time.time() < deadline:
            item = table.get_item(Key=KEY, ConsistentRead=True).get("Item") or {}
            code = item.get("pending_code")
            if code:
                table.update_item(Key=KEY, UpdateExpression="REMOVE pending_code")
                print(code)
                return 0
            time.sleep(3)
        return 1
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
