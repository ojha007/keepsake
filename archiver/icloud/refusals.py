"""Why Apple refused a sign-in, in words for the account card."""
from __future__ import annotations


class AuthNeeded(Exception):
    """Apple wants a new 2FA code (the saved session expired). Needs Reconnect in the website."""


class AuthFailed(Exception):
    """Apple refused the sign-in; the message is shown to the user."""


TERMS = ("Apple has updated iCloud's terms and this Apple ID hasn't accepted them yet. Sign in at icloud.com "
         "(or open Settings on the iPhone) and accept them, then Reconnect.")


def refusal(e: Exception) -> str:
    """Why Apple refused, in words for the account card."""
    from pyicloud import exceptions as x

    if isinstance(e, x.PyiCloudAcceptTermsException):
        return TERMS
    if isinstance(e, x.PyiCloudAccountLockedException):
        return "Apple has locked this Apple ID. Unlock it at iforgot.apple.com, then Reconnect."
    if isinstance(e, x.PyiCloudServiceNotActivatedException):
        return explain("setup is not complete")
    if isinstance(e, (x.PyiCloudFailedLoginException, x.PyiCloudPasswordException)):
        return explain(str(e))
    if isinstance(e, (x.PyiCloudServiceUnavailable, x.PyiCloudConnectionException)):
        return "Apple's iCloud service isn't answering right now. Try again in a few minutes."
    return explain(str(e))


def explain(message: str) -> str:
    m = message.lower()
    if "terms" in m and "accept" in m:
        return TERMS
    if "setup is not complete" in m or "not complete" in m or "not activated" in m:
        return ("Apple says iCloud setup isn't finished. Sign in at icloud.com once; if Advanced Data Protection is on, "
                "turn on 'Access iCloud Data on the Web'. Then try again.")
    if "invalid" in m and ("password" in m or "email" in m) or "incorrect" in m:
        return "Apple didn't accept that Apple ID or password."
    return "Couldn't connect to iCloud. Try again in a few minutes."


class PhotosUnavailable(Exception):
    """iCloud Photos wouldn't open for this account even after retrying; the message is shown to the user."""


def cause_chain(e: BaseException, limit: int = 400) -> str:
    """Every message in an exception's chain. pyicloud wraps Apple's real answer (e.g. "not finished indexing")
    in a generic "Photos service not available", so the useful part is usually in __cause__."""
    parts, seen = [], set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        text = f"{type(e).__name__}: {e}".strip()
        if text not in parts:
            parts.append(text)
        e = e.__cause__ or e.__context__
    return " <- ".join(parts)[:limit]


def photos_refusal(e: BaseException) -> str:
    """Why iCloud Photos wouldn't open, in words for the account card."""
    m = cause_chain(e, 2000).lower()
    if "indexing" in m:
        return ("Apple is still preparing this iCloud Photos library (it does this after big changes, such as many "
                "photos being removed). Nothing was deleted; Keepsake will try again automatically.")
    if "pcs" in m or "advanced data protection" in m or "consent" in m or "web access" in m:
        return ("Apple won't let Keepsake open iCloud Photos. If Advanced Data Protection is on, turn on "
                "'Access iCloud Data on the Web' (iPhone Settings > your name > iCloud), then tap Archive now.")
    if "zone" in m and "not found" in m:
        return ("This Apple ID doesn't have iCloud Photos turned on. Turn it on (iPhone Settings > your name > "
                "iCloud > Photos), then tap Archive now.")
    return ("iCloud Photos didn't answer for this account (Apple's side). Nothing was deleted; Keepsake will try "
            "again automatically.")
