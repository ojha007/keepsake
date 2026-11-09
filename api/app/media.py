"""Photos for the app through CloudFront: stable addresses (/media/households/<hh>/<account>/previews/...) that
browsers and CloudFront can cache, unlocked by CloudFront signed cookies that cover one household's previews,
thumbnails and videos only. Set when the app loads (/api/me) and valid for 6 hours (the app renews them),
so someone removed from the family loses access to photos within hours.

Originals (deep storage) and shared-album links keep using short-lived signed S3 links.
Without MEDIA_KEY_ID / MEDIA_KEY_PARAM (an older deployment), everything falls back to signed S3 links.
"""
from __future__ import annotations

import base64
import json
import os
import time
from functools import cache

import store

KEY_ID = os.environ.get("MEDIA_KEY_ID", "")
KEY_PARAM = os.environ.get("MEDIA_KEY_PARAM", "")
HOURS = 6
KINDS = ("previews/", "thumbs/", "videos/")


def enabled() -> bool:
    return bool(KEY_ID and KEY_PARAM)


def path(key: str) -> str:
    """The app's address for a preview, thumbnail or video (same domain as the app)."""
    return f"/media/{key}"


@cache
def _private_key():
    from cryptography.hazmat.primitives import serialization

    pem = store.client("ssm").get_parameter(Name=KEY_PARAM, WithDecryption=True)["Parameter"]["Value"]
    return serialization.load_pem_private_key(pem.encode(), password=None)


def _b64(data: bytes) -> str:
    # CloudFront's URL-safe base64
    return base64.b64encode(data).decode().replace("+", "-").replace("=", "_").replace("/", "~")


def policy(household: str, base_url: str, expires: int) -> str:
    return json.dumps({"Statement": [{"Resource": f"{base_url}/media/households/{household}/*",
                                      "Condition": {"DateLessThan": {"AWS:EpochTime": expires}}}]}, separators=(",", ":"))


def cookies(household: str, base_url: str) -> list[str]:
    """The three CloudFront cookies, only sent to /media/ (never to the API)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    expires = int(time.time()) + HOURS * 3600
    p = policy(household, base_url, expires)
    signature = _private_key().sign(p.encode(), padding.PKCS1v15(), hashes.SHA1())  # what CloudFront requires
    attrs = f"; Path=/media/; Secure; HttpOnly; SameSite=Lax; Max-Age={HOURS * 3600}"
    return [f"CloudFront-Policy={_b64(p.encode())}{attrs}", f"CloudFront-Signature={_b64(signature)}{attrs}",
            f"CloudFront-Key-Pair-Id={KEY_ID}{attrs}"]


def clear() -> list[str]:
    attrs = "; Path=/media/; Secure; HttpOnly; SameSite=Lax; Max-Age=0"
    return [f"CloudFront-{n}={attrs}" for n in ("Policy", "Signature", "Key-Pair-Id")]
