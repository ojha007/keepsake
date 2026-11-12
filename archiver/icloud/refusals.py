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
