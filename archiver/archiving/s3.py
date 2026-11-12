"""The archive bucket: listing, verified uploads and small JSON files."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from archiving.errors import EXIT_UPLOAD, Fail


class Store:
    def __init__(self, cfg):
        self.cfg = cfg
        self.bucket = cfg.archive_bucket
        # enough connections for the parallel uploads (4 originals x 8 parts, 16 previews), so none are thrown away
        self.s3 = boto3.client("s3", region_name=cfg.region, config=BotoConfig(max_pool_connections=64))
        self.tc = TransferConfig(multipart_threshold=64 << 20, multipart_chunksize=64 << 20, max_concurrency=8)

    def list(self, prefix: str) -> dict[str, int]:
        """{key relative to prefix: size}"""
        out = {}
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            for o in page.get("Contents", []):
                out[o["Key"][len(prefix):]] = o["Size"]
        return out

    def _head(self, key: str) -> dict | None:
        try:
            return self.s3.head_object(Bucket=self.bucket, Key=key)
        except ClientError:
            return None

    def size(self, key: str) -> int | None:
        h = self._head(key)
        return h["ContentLength"] if h else None

    def asset_of(self, key: str) -> str | None:
        """The Apple asset ID an archived original was uploaded for (recorded on upload since the ledger)."""
        h = self._head(key)
        return h.get("Metadata", {}).get("icloud-asset") if h else None

    def put(self, path: Path, key: str, storage_class: str, extra: dict | None = None) -> None:
        """Upload; S3 checks the transfer's checksum and rejects a corrupt upload. Then confirm the size."""
        args = {"StorageClass": storage_class, **(extra or {})}
        self.s3.upload_file(str(path), self.bucket, key, ExtraArgs=args, Config=self.tc)
        if self.size(key) != path.stat().st_size:
            raise Fail(EXIT_UPLOAD, f"verification failed for {key}: size in S3 doesn't match. Nothing was deleted.")

    def put_json(self, key: str, data) -> bool:
        """Small JSON file (STANDARD storage); skipped when S3 already has exactly this content."""
        body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        h = self._head(key)
        if h and h["ETag"].strip('"') == hashlib.md5(body).hexdigest():
            return False
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType="application/json")
        return True
