"""The saved iCloud sign-in: cookie files kept in the state bucket between runs, and connecting with them."""
from __future__ import annotations

import os
import shutil

from archiving.logs import log


class SavedSession:
    def __init__(self, cfg, store, st):
        self.cfg, self.s3, self.st = cfg, store.s3, st
        self.dir = cfg.work / "cookies"
        self.prefix = f"cookies/{cfg.household}/{cfg.account}/"

    def restore(self) -> None:
        """Download the saved cookies into a fresh folder."""
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.cfg.state_bucket, Prefix=self.prefix):
            for o in page.get("Contents", []):
                name = o["Key"][len(self.prefix):]
                if name and "/" not in name:
                    self.s3.download_file(self.cfg.state_bucket, o["Key"], str(self.dir / name))

    def save(self) -> None:
        for f in self.dir.iterdir():
            if f.is_file() and not f.name.startswith("."):
                try:
                    self.s3.upload_file(str(f), self.cfg.state_bucket, self.prefix + f.name)
                except Exception as e:  # noqa: BLE001
                    log.warning("couldn't save the iCloud session: %s", e)

    def record_expiry(self) -> None:
        """Note when Apple will want a new sign-in, for the app's warning."""
        try:
            self.st.record_session(str(self.dir))
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't record when the session expires: %s", e)

    def open(self, cloud_cls):
        """The iCloud client for this account, using the saved cookies (call restore() first)."""
        return cloud_cls(self.cfg.apple_id, self.st.password(), str(self.dir))
