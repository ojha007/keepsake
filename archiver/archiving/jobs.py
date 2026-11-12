"""The two jobs a task can run, each reporting to the account card as it goes:

    link     sign in to iCloud (asking the app for the 2FA code if Apple wants one) and save the session
    archive  restore the saved session and archive (no 2FA possible here: if Apple wants a code, Reconnect)
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from archiving.errors import EXIT_RECONNECT, EXIT_STOPPED, STOPPED_MESSAGE, Fail, Stopped
from archiving.logs import log
from archiving.run import Run
from archiving.session import SavedSession

CODE_WAIT = 600  # seconds to wait for the 2FA code


def link(cfg, st, store, cloud_cls) -> int:
    from icloud import AuthFailed
    log.info("Connecting iCloud for %s", cfg.apple_id)
    st.set_fields(status="linking", message="Contacting Apple…")
    session = SavedSession(cfg, store, st)
    session.restore()

    def ask_code():
        log.info("Apple sent a code to the trusted devices; waiting for it in the website")
        st.set_fields(status="needs_code", message="Enter the 6-digit code shown on your Apple device")
        code = st.wait_code(CODE_WAIT)
        if code:
            st.set_fields(status="verifying", message="Checking the code…")
        return code

    try:
        session.open(cloud_cls).connect(ask_code=ask_code)
    except AuthFailed as e:
        st.set_fields(status="failed", message=str(e))
        log.error("ERROR: %s", e)
        return 1
    except Exception as e:  # noqa: BLE001 - never leave the account stuck on "Connecting…"
        log.exception("ERROR: connecting failed")
        st.set_fields(status="failed", message=f"Couldn't connect to iCloud ({type(e).__name__}). Try again in a few minutes.")
        return 1
    session.save()
    st.set_fields(status="linked", message="Connected", linked_at=int(time.time()))
    session.record_expiry()
    log.info("Connected. Monthly archiving is on for this account.")
    return 0


def archive(cfg, st, store, cloud_cls, ledger_mod) -> int:
    st.run_fields(state="running", started=int(time.time()), message="Starting")
    run = None
    try:
        session = SavedSession(cfg, store, st)
        cloud = _connect(session, cloud_cls)
        run = Run(cfg, cloud, store, st, ledger_mod)
        message = run.run()
        session.save()
        _save_manifest(cfg, store, run)
        _finished(st, "ok", 0, run, message)
        log.info("Run complete. %s", message)
        return 0
    except Fail as e:
        log.error("ERROR: %s", e)
        if run:
            _save_manifest(cfg, store, run)
        _finished(st, "failed", e.code, run, str(e))
        if e.code == EXIT_RECONNECT:
            st.set_fields(status="needs_reconnect", message=_reconnect_reason(str(e)))
        return e.code
    except Stopped:
        log.error("ERROR: %s", STOPPED_MESSAGE)
        if run:
            try:
                run.flush()  # keep the ledger rows of everything finished
                _save_manifest(cfg, store, run)
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't save progress while stopping: %s", e)
        _finished(st, "failed", EXIT_STOPPED, run, STOPPED_MESSAGE)
        return EXIT_STOPPED
    except Exception as e:  # noqa: BLE001 - always report, never leave the run "running"
        log.exception("ERROR: unexpected failure")
        st.run_fields(state="failed", finished=int(time.time()), exit_code=1, message=f"Failed: {e}")
        return 1


def _connect(session: SavedSession, cloud_cls):
    from icloud import AuthFailed, AuthNeeded
    log.info("Restoring iCloud session")
    session.restore()
    cloud = session.open(cloud_cls)
    try:
        cloud.connect(ask_code=None)
    except AuthNeeded as e:
        raise Fail(EXIT_RECONNECT, "Apple wants you to sign in again (the saved iCloud session expired). "
                                   "Open Keepsake > iCloud accounts > Reconnect.") from e
    except AuthFailed as e:  # e.g. new terms to accept, a locked Apple ID: the message says what to do
        raise Fail(EXIT_RECONNECT, str(e)) from e
    session.save()
    session.record_expiry()
    return cloud


def _reconnect_reason(message: str) -> str:
    """What the account card says: Apple's own reason when it has one (new terms, ...), else a plain Reconnect."""
    if "Reconnect" in message and "session expired" not in message:
        return message
    return "Apple wants you to sign in again. Tap Reconnect."


def _finished(st, state: str, code: int, run: Run | None, message: str) -> None:
    st.run_fields(state=state, finished=int(time.time()), exit_code=code, files=run.new_files if run else 0, message=message)


def _save_manifest(cfg, store, run: Run) -> None:
    """Every ledger row this run wrote, kept in the state bucket (a record of what happened, for support)."""
    if not run.manifest:
        return
    name = f"manifests/{cfg.household}/{cfg.account}/ledger-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    try:
        store.s3.put_object(Bucket=cfg.state_bucket, Key=name, Body=json.dumps(run.manifest, default=str).encode())
    except Exception as e:  # noqa: BLE001
        log.warning("couldn't save the manifest: %s", e)
