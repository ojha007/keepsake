"""AWS clients, made once per Lambda container."""
from __future__ import annotations

from functools import lru_cache

import boto3
from botocore.config import Config

from store.settings import REGION, TABLE

_cfg = Config(retries={"max_attempts": 8, "mode": "adaptive"})


@lru_cache(maxsize=None)
def client(name: str):
    if name == "s3":
        return boto3.client("s3", region_name=REGION, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return boto3.client(name, region_name=REGION, config=_cfg)


@lru_cache(maxsize=None)
def table():
    return boto3.resource("dynamodb", region_name=REGION, config=_cfg).Table(TABLE)
