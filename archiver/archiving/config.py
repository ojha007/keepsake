"""The run's settings, from the task's environment (set by the API when it starts the task)."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from archiving.errors import Fail

PREVIEWS_VERSION = 2  # 2 = playable video previews


class Config:
    def __init__(self, env=os.environ):
        self.household = env["HOUSEHOLD_ID"]
        self.account = env["ACCOUNT_ID"]
        self.apple_id = env["ICLOUD_USERNAME"]
        self.archive_bucket = env["ARCHIVE_BUCKET"]
        self.state_bucket = env["STATE_BUCKET"]
        self.region = env.get("AWS_REGION", "ap-southeast-2")
        self.mode = env.get("MODE", "archive")
        self.keep_days = int(env.get("KEEP_DAYS", "365"))
        if self.keep_days < 30:
            raise Fail(1, "KEEP_DAYS must be at least 30")
        self.storage_class = env.get("STORAGE_CLASS", "DEEP_ARCHIVE")
        self.delete = env.get("DELETE_FROM_ICLOUD", "false") == "true"
        self.recent = env.get("PREVIEW_RECENT", "true") == "true"
        self.previews_enabled = env.get("PREVIEWS_ENABLED", "true") == "true"
        self.archive_from = env.get("ARCHIVE_FROM", "")
        self.previews_done = int(env.get("PREVIEWS_DONE") or 0)  # account-level, from the icloudpd days
        # each batch is downloaded, uploaded, previewed and saved to the ledger before the next: small batches
        # mean a stopped run loses little, at the cost of loading the AI models once per batch (~20 s)
        self.batch_bytes = int(float(env.get("BATCH_GB", "5")) * 1e9)
        self.work = Path(env.get("WORK_DIR", str(Path.home())))
        self.prefix = f"households/{self.household}/{self.account}"
        self.cutoff = (datetime.now(timezone.utc) - timedelta(days=self.keep_days)).strftime("%Y-%m-%d")
        self.env = env

    def photo_key(self, rel: str) -> str:
        """S3 key of an archived original (rel = its path under photos/)."""
        return f"{self.prefix}/photos/{rel}"
