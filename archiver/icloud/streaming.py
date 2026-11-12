"""Streaming one file from iCloud to disk: size-checked, hashed, into its own temporary file, with retries."""
from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import threading
import time
from collections.abc import Callable, Iterable

from icloud.assets import Version

log = logging.getLogger("keepsake.icloud")


def download(chunks: Callable[[str], Iterable[bytes]], v: Version, dest: str, attempts: int = 4,
             on_retry: Callable[[], None] | None = None) -> str:
    """Stream v to dest and return its SHA-256. Retries with backoff, refreshing the link first (on_retry),
    since an expired link is the usual reason a download fails."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    last: Exception | None = None
    for i in range(attempts):
        if i and on_retry:
            try:
                on_retry()
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't refresh the link for %s: %s", v.name, e)
        try:
            return _save(chunks(v.url), v, dest)
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("download of %s failed (try %d of %d): %s", v.name, i + 1, attempts, e)
            time.sleep(min(60, 3 * 2 ** i))
    raise OSError(f"couldn't download {v.name}: {last}")


def _save(chunks: Iterable[bytes], v: Version, dest: str) -> str:
    """Write to this download's own temporary file, check the size, then move it into place."""
    part = f"{dest}.{os.getpid()}-{threading.get_ident()}.part"
    h, n = hashlib.sha256(), 0
    try:
        with open(part, "wb") as f:
            for chunk in chunks:
                f.write(chunk)
                h.update(chunk)
                n += len(chunk)
        if v.size and n != v.size:
            raise OSError(f"got {n} bytes, Apple said {v.size}")
        os.replace(part, dest)
        return h.hexdigest()
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise
