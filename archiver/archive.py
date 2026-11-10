#!/usr/bin/env python3
"""Keepsake archiver: one iCloud account per run, tracked asset by asset in the archive ledger (ledger.py).

MODE=link     Sign in to iCloud. If Apple asks for a 2FA code, the account switches to "needs_code", the website
              asks for the code, and this job types it in. The session is saved to S3.
MODE=archive  1. Restore the iCloud session (no 2FA possible here: if Apple wants a code, exit 2 = Reconnect).
              2. List every asset in the library, each with its Apple asset ID, date and file sizes.
              3. Load the ledger. Assets already in the archive from icloudpd days are *adopted*: matched to their
                 files in S3 by month folder + name + exact size, so nothing is uploaded twice.
              4. Archive what's missing, in batches that fit on the disk: download (size-checked), upload
                 (S3 checks each upload's checksum; then the size is confirmed), previews + analysis, ledger rows.
              5. Recent photos (if "show recent" is on): previews only, originals stay in iCloud for now.
              6. If "Free up iCloud space" is on: move old assets to iCloud's Recently Deleted, one asset ID at a
                 time, and only assets whose every file is in the ledger AND still in S3 at the right size.
              7. Save totals for Storage & savings, a manifest, and the refreshed session.

Exit codes (alert emails explain them): 2 reconnect, 3 iCloud listing/download, 4 upload/verify, 5 some old items
couldn't be archived (the rest were), 6 removing from iCloud failed, 7 previews.
Set ARCHIVER_ENGINE=icloudpd to use the previous icloudpd-based script instead.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

PREVIEWS_VERSION = 2  # 2 = playable video previews
LINK_CHUNK = 40       # assets per download-link refresh (links expire after a few minutes)
EXIT_RECONNECT, EXIT_ICLOUD, EXIT_UPLOAD, EXIT_INCOMPLETE, EXIT_DELETE, EXIT_PREVIEWS = 2, 3, 4, 5, 6, 7

ENV = os.environ
ACCOUNT = ENV.get("ACCOUNT_ID", "?")
logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                    format=f"%(asctime)s [{ACCOUNT}] %(message)s", datefmt="%Y-%m-%dT%H:%M:%SZ")
logging.Formatter.converter = time.gmtime
for noisy in ("botocore", "boto3", "urllib3", "s3transfer"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("keepsake")


class Fail(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class Stopped(BaseException):
    """The task was stopped (SIGTERM). A BaseException, so the "skip one bad photo and carry on" handlers
    (which catch Exception) let it through and the run ends straight away."""


# ---------------------------------------------------------------------------- settings
class Config:
    def __init__(self, env=ENV):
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
        self.archive_from = env.get("ARCHIVE_FROM", "")
        self.previews_done = int(env.get("PREVIEWS_DONE") or 0)  # account-level, from the icloudpd days
        # each batch is downloaded, uploaded, previewed and saved to the ledger before the next: small batches
        # mean a stopped run loses little, at the cost of loading the AI models once per batch (~20 s)
        self.batch_bytes = int(float(env.get("BATCH_GB", "5")) * 1e9)
        self.work = Path(env.get("WORK_DIR", str(Path.home())))
        self.prefix = f"households/{self.household}/{self.account}"
        now = datetime.now(timezone.utc)
        self.cutoff = (now - timedelta(days=self.keep_days)).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------- S3
class Store:
    def __init__(self, cfg: Config):
        import boto3
        from boto3.s3.transfer import TransferConfig
        self.cfg = cfg
        from botocore.config import Config as BotoConfig
        # enough connections for the parallel uploads (4 originals x 8 parts, 16 previews), so none are thrown away
        self.s3 = boto3.client("s3", region_name=cfg.region, config=BotoConfig(max_pool_connections=64))
        self.tc = TransferConfig(multipart_threshold=64 << 20, multipart_chunksize=64 << 20, max_concurrency=8)

    def list(self, prefix: str) -> dict[str, int]:
        """{key relative to prefix: size}"""
        out = {}
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.cfg.archive_bucket, Prefix=prefix):
            for o in page.get("Contents", []):
                out[o["Key"][len(prefix):]] = o["Size"]
        return out

    def size(self, key: str) -> int | None:
        from botocore.exceptions import ClientError
        try:
            return self.s3.head_object(Bucket=self.cfg.archive_bucket, Key=key)["ContentLength"]
        except ClientError:
            return None

    def asset_of(self, key: str) -> str | None:
        """The Apple asset ID an archived original was uploaded for (recorded on upload since the ledger)."""
        from botocore.exceptions import ClientError
        try:
            return self.s3.head_object(Bucket=self.cfg.archive_bucket, Key=key).get("Metadata", {}).get("icloud-asset")
        except ClientError:
            return None

    def put(self, path: Path, key: str, storage_class: str, extra: dict | None = None) -> None:
        """Upload; S3 checks the transfer's checksum and rejects a corrupt upload. Then confirm the size."""
        args = {"StorageClass": storage_class, **(extra or {})}
        self.s3.upload_file(str(path), self.cfg.archive_bucket, key, ExtraArgs=args, Config=self.tc)
        if self.size(key) != path.stat().st_size:
            raise Fail(EXIT_UPLOAD, f"verification failed for {key}: size in S3 doesn't match. Nothing was deleted.")

    def put_json(self, key: str, data) -> bool:
        """Small JSON file (STANDARD storage); skipped when S3 already has exactly this content."""
        from botocore.exceptions import ClientError
        body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        md5 = hashlib.md5(body).hexdigest()
        try:
            if self.s3.head_object(Bucket=self.cfg.archive_bucket, Key=key)["ETag"].strip('"') == md5:
                return False
        except ClientError:
            pass
        self.s3.put_object(Bucket=self.cfg.archive_bucket, Key=key, Body=body, ContentType="application/json")
        return True

    # the saved iCloud session lives in the state bucket
    def pull_session(self, d: Path) -> None:
        prefix = f"cookies/{self.cfg.household}/{self.cfg.account}/"
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.cfg.state_bucket, Prefix=prefix):
            for o in page.get("Contents", []):
                name = o["Key"][len(prefix):]
                if name and "/" not in name:
                    self.s3.download_file(self.cfg.state_bucket, o["Key"], str(d / name))

    def push_session(self, d: Path) -> None:
        prefix = f"cookies/{self.cfg.household}/{self.cfg.account}/"
        for f in d.iterdir():
            if f.is_file() and not f.name.startswith("."):
                try:
                    self.s3.upload_file(str(f), self.cfg.state_bucket, prefix + f.name)
                except Exception as e:  # noqa: BLE001
                    log.warning("couldn't save the iCloud session: %s", e)


# ---------------------------------------------------------------------------- matching the existing archive
DEDUP = re.compile(r"-\d{3,}$")                                   # icloudpd's "-<size>" on name clashes
SUFFIXES = re.compile(r"(-adjusted|-alternative|_HEVC)$", re.IGNORECASE)


def norm_stem(name: str) -> str:
    stem = os.path.splitext(name)[0]
    return SUFFIXES.sub("", DEDUP.sub("", stem)).lower()


class ArchiveIndex:
    """The archive's existing files (photos/), to adopt assets icloudpd archived and to avoid name clashes.

    Every file name (rel path under photos/) belongs to one asset: `owner` maps names to the Apple asset ID using
    them, from the ledger and as assets are planned, so two assets can never be given the same name."""

    def __init__(self, photos: dict[str, int], previews: set[str], videos: set[str] = frozenset()):
        self.photos = photos
        self.previews = previews  # "<rel>.jpg" names under previews/
        self.videos = videos      # "<rel>.mp4" names under videos/ (playable copies, added in previews version 2)
        self.owner: dict[str, str] = {}
        self.by_stem: dict[tuple[str, str], list[str]] = {}
        for rel in photos:
            month, _, name = rel.rpartition("/")
            self.by_stem.setdefault((month, norm_stem(name)), []).append(rel)

    def find(self, month: str, name: str, size: int, alt_name: str = "") -> str | None:
        for stem in dict.fromkeys([norm_stem(name), norm_stem(alt_name) if alt_name else ""]):
            for rel in self.by_stem.get((month, stem), []):
                if rel not in self.owner and self.photos[rel] == size:
                    return rel
        return None

    def free_for(self, rel: str, aid: str) -> bool:
        """Can this asset use this name? Not if another asset has it, or it's an archived file nobody claimed."""
        owner = self.owner.get(rel)
        return owner == aid or (owner is None and rel not in self.photos)

    def claim(self, rels, aid: str) -> None:
        for rel in rels:
            self.owner[rel] = aid

    def has_preview(self, rels) -> bool:
        return any(f"{r}.jpg" in self.previews for r in rels)

    def previews_version(self, kind: str, rels: list[str], account_done: int) -> int:
        """Which previews an adopted asset already has, judged from what's in S3: photos' previews haven't
        changed between versions; videos and Live Photos are current once their playable copy exists."""
        if not self.has_preview(rels):
            return 0
        if kind == "photo" or account_done >= PREVIEWS_VERSION or any(f"{r}.mp4" in self.videos for r in rels):
            return PREVIEWS_VERSION
        return 1


IMAGE_EXT = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".webp", ".dng"}


def primary_rel(rels: list[str]) -> str:
    """The file make_previews.py shows for an asset (same rule as its pick_primary): the edited photo, then a
    non-HEIC one, then by name; a video's only file otherwise."""
    images = [r for r in rels if os.path.splitext(r)[1].lower() in IMAGE_EXT]
    if images:
        return min(images, key=lambda r: ("-adjusted" not in os.path.splitext(os.path.basename(r))[0].lower(),
                                             os.path.splitext(r)[1].lower() in {".heic", ".heif"}, os.path.basename(r)))
    return rels[0]


def item_id(prefix: str, rels: list[str]) -> str:
    """The Keepsake item an asset's files became (make_previews.py names items after the primary file)."""
    return hashlib.sha1(f"{prefix}/{primary_rel(rels)}".encode()).hexdigest()[:20]


def plan_paths(asset, row: dict, index: ArchiveIndex) -> dict[str, str]:
    """Where each of the asset's files goes (rel path under photos/), and claim those names for it. Kept on the ledger
    row so a photo previewed while recent ends up at the same place (and the same Keepsake item) when it's archived.
    Files already archived keep their place; a name another asset has (two photos called IMG_0001.HEIC in one month,
    or a video and a Live Photo's video sharing a name) gets the asset ID added."""
    files = row.get("files") or {}
    planned = row.get("paths") or {}
    out: dict[str, str] = {}
    for v in asset.versions:
        if v.kind in files:
            out[v.kind] = files[v.kind]["key"]
        elif planned.get(v.kind) and index.free_for(planned[v.kind], asset.id):
            out[v.kind] = planned[v.kind]
    fresh = {v.kind: f"{asset.month}/{v.name}" for v in asset.versions if v.kind not in out}
    if any(not index.free_for(rel, asset.id) for rel in fresh.values()):
        tag = re.sub(r"[^A-Za-z0-9]", "", asset.id)[:8] or "x"
        fresh = {k: f"{asset.month}/{_tagged(os.path.basename(rel), tag)}" for k, rel in fresh.items()}
    out.update(fresh)
    index.claim(out.values(), asset.id)
    return out


def _tagged(name: str, tag: str) -> str:
    stem, ext = os.path.splitext(name)
    m = SUFFIXES.search(stem)
    if m:  # keep -adjusted / _HEVC at the end so previews still group the files
        return f"{stem[:m.start()]}-{tag}{m.group(0)}{ext}"
    return f"{stem}-{tag}{ext}"


# ---------------------------------------------------------------------------- the run
class Run:
    def __init__(self, cfg: Config, cloud, store: Store, st, ledger_mod):
        self.cfg, self.cloud, self.store, self.st, self.ledger = cfg, cloud, store, st, ledger_mod
        self.rows: dict[str, dict] = {}
        self.changed: dict[str, dict] = {}
        self.total = 0
        self.done = 0
        self.failed: list[str] = []
        self.new_files = 0
        self.new_bytes = 0
        self.manifest: list[dict] = []

    # ---- helpers
    def progress(self, message: str) -> None:
        try:
            self.st.run_fields(progress_done=self.done, progress_total=self.total, message=message)
        except Exception as e:  # noqa: BLE001 - status is nice to have
            log.warning("couldn't update status: %s", e)

    def touch(self, row: dict) -> None:
        self.changed[row["sk"]] = row

    def flush(self) -> None:
        if self.changed:
            self.ledger.save(self.cfg.household, self.cfg.account, list(self.changed.values()))
            self.manifest += list(self.changed.values())
            self.changed = {}

    def is_old(self, a) -> bool:
        return a.date < self.cfg.cutoff and (not self.cfg.archive_from or a.date >= self.cfg.archive_from)

    # ---- 1-3: list, load, adopt
    def survey(self):
        log.info("Listing your iCloud library")
        self.progress("Listing your iCloud library")
        try:
            assets = list(self.cloud.assets(on_progress=lambda n: self.progress(f"Listing your iCloud library: {n:,} so far")))
        except Exception as e:  # noqa: BLE001
            raise Fail(EXIT_ICLOUD, f"couldn't list the iCloud library: {e}. Nothing was deleted.") from e
        log.info("iCloud has %s photos and videos", f"{len(assets):,}")
        self.add_smart_tags(assets)
        self.rows = self.ledger.load(self.cfg.household, self.cfg.account)
        log.info("Checking what's already in the archive (%s in the ledger)", f"{len(self.rows):,}")
        self.progress("Checking what's already archived")
        photos = self.store.list(f"{self.cfg.prefix}/photos/")
        previews = set(self.store.list(f"{self.cfg.prefix}/previews/"))
        videos = set(self.store.list(f"{self.cfg.prefix}/videos/"))
        index = ArchiveIndex(photos, previews, videos)
        self.claim_ledger(index)
        adopted = 0
        for a in assets:
            row = self.rows.get(a.id)
            if row and row.get("archived_at"):
                continue
            files = {}
            for v in a.versions:
                rel = index.find(a.month, v.name, v.size, alt_name=a.filename)
                if rel:
                    index.claim([rel], a.id)
                    files[v.kind] = {"key": rel, "size": v.size}
            if "original" in files:
                row = {**(row or {}), "sk": a.id, "filename": a.filename, "created": a.created.isoformat(), "kind": a.kind,
                       "files": files, "archived_at": int(time.time()), "adopted": True,
                       "previews_version": index.previews_version(a.kind, [f["key"] for f in files.values()], self.cfg.previews_done)}
                self.rows[a.id] = row
                self.touch(row)
                adopted += 1
        if adopted:
            log.info("Found %s photos and videos already archived earlier; recorded them in the ledger", f"{adopted:,}")
        self.flush()
        self.save_tags(assets)
        return assets, index

    def claim_ledger(self, index: ArchiveIndex) -> None:
        """Claim every name the ledger uses. Before November 2026, two assets downloaded in the same batch could be
        given the same name (and one file overwrote the other): find those, keep the name for the asset whose file
        is really there (the archive records each original's asset ID), and send the others back to be downloaded
        again under their own names. All of them get fresh previews."""
        users: dict[str, list[tuple[str, str]]] = {}
        for aid in sorted(self.rows):
            row = self.rows[aid]
            uses = {**{k: rel for k, rel in (row.get("paths") or {}).items()},
                    **{k: f["key"] for k, f in (row.get("files") or {}).items()}}
            for kind, rel in uses.items():
                users.setdefault(rel, []).append((aid, kind))
        clashes = {rel: who for rel, who in users.items() if len({aid for aid, _ in who}) > 1}
        for rel, who in users.items():
            if rel not in clashes:
                index.claim([rel], who[0][0])
        if not clashes:
            return
        log.warning("%s file names were used by more than one photo; fixing them", len(clashes))
        for rel, who in clashes.items():
            keeper = self.store.asset_of(f"{self.cfg.prefix}/photos/{rel}") if rel in index.photos else None
            if keeper not in {aid for aid, _ in who}:
                keeper = next((aid for aid, kind in who if self._size(aid, kind) == index.photos.get(rel)), None)
            if keeper:
                index.claim([rel], keeper)
            for aid, kind in who:
                row = dict(self.rows[aid])
                if aid != keeper and row.get("deleted_at") and kind in (row.get("files") or {}):
                    log.error("%s (%s) was removed from iCloud, but another photo with the same name overwrote its "
                              "archived copy. Recover it from iCloud's Recently Deleted (kept 30 days) and the next run "
                              "archives it.", row.get("filename", aid), (row.get("created") or "")[:10])
                    self.failed.append(aid)
                if aid != keeper:
                    row["files"] = {k: f for k, f in (row.get("files") or {}).items() if k != kind}
                    row["paths"] = {k: r for k, r in (row.get("paths") or {}).items() if k != kind}
                row.pop("recent_at", None)
                row["previews_version"] = 0
                self.rows[aid] = row
                self.touch(row)
        self.flush()

    def _size(self, aid: str, kind: str) -> int | None:
        f = (self.rows[aid].get("files") or {}).get(kind)
        return int(f["size"]) if f else None

    # ---- Apple's media types (Panoramas, Screenshots, ...) for the app's collections
    def add_smart_tags(self, assets) -> None:
        smart = getattr(self.cloud, "smart_tags", None)
        if smart is None:
            return
        self.progress("Reading Apple's media types")
        try:
            found = smart()
        except Exception as e:  # noqa: BLE001 - nice to have
            log.warning("couldn't read Apple's media types: %s", e)
            return
        for a in assets:
            a.tags |= found.get(a.id, set())

    def save_tags(self, assets) -> None:
        """Media types of photos already in Keepsake, by item, for the indexer to file into collections
        (photos archived from now on carry them in their own item file)."""
        tags = {}
        for a in assets:
            row = self.rows.get(a.id) or {}
            rels = [f["key"] for f in (row.get("files") or {}).values()] or list((row.get("paths") or {}).values())
            if a.tags and rels and not row.get("erased_at"):
                tags[item_id(self.cfg.prefix, rels)] = sorted(a.tags)
        try:
            if self.store.put_json(f"{self.cfg.prefix}/meta/apple.tags.json", {"v": 1, "items": tags}):
                log.info("Saved Apple's media types for %s photos and videos", f"{len(tags):,}")
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't save Apple's media types: %s", e)

    # ---- 4/5: archive (or preview) in batches
    def needs_work(self, a, recent: bool) -> bool:
        row = self.rows.get(a.id) or {}
        if row.get("erased_at"):  # deleted in Keepsake for good: never archive or preview it again
            return False
        if recent:
            return not row.get("archived_at") and (not row.get("recent_at") or row.get("previews_version", 0) < PREVIEWS_VERSION)
        files = row.get("files") or {}
        if not row.get("archived_at") or any(v.kind not in files for v in a.versions):
            return True
        return row.get("previews_version", 0) < PREVIEWS_VERSION

    def batches(self, todo):
        batch, size = [], 0
        for a in todo:
            if batch and size + a.size > self.cfg.batch_bytes:
                yield batch
                batch, size = [], 0
            batch.append(a)
            size += a.size
        if batch:
            yield batch

    def process(self, todo, index: ArchiveIndex, recent: bool) -> None:
        batches = list(self.batches(todo))
        for i, batch in enumerate(batches, 1):
            label = f"{'Recent photos' if recent else 'Batch'} {i} of {len(batches)}"
            log.info("%s: %s items (%.1f GB)", label, len(batch), sum(a.size for a in batch) / 1e9)
            staging = self.cfg.work / ("recent" if recent else "staging")
            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(parents=True)
            groups, ready = [], []
            # download
            self.progress(f"{label}: downloading from iCloud")

            def fetch(a, row, paths, staging=staging):
                got = {}
                for v in a.versions:
                    got[v.kind] = (v, paths[v.kind], self.cloud.download(v, str(staging / paths[v.kind]),
                                                                           on_retry=lambda a=a: self.cloud.refresh([a])))
                return a, row, paths, got

            # Apple's download links expire after a few minutes: get fresh ones for each small chunk just before it
            n = 0
            for start in range(0, len(batch), LINK_CHUNK):
                chunk = batch[start:start + LINK_CHUNK]
                self.cloud.refresh(chunk)
                # names are decided (and claimed) one asset at a time, before any download starts, so two photos
                # with the same name never download into the same file
                plans = []
                for a in chunk:
                    row = self.rows.get(a.id) or {"sk": a.id}
                    plans.append((a, row, plan_paths(a, row, index)))
                with ThreadPoolExecutor(max_workers=3) as pool:
                    for a, fut in zip(chunk, [pool.submit(fetch, *plan) for plan in plans], strict=True):
                        n += 1
                        try:
                            ready.append(fut.result())
                        except Exception as e:  # noqa: BLE001 - one bad file mustn't stop the batch
                            log.warning("couldn't download %s (%s): %s", a.filename, a.date, e)
                            self.failed.append(a.id)
                self.progress(f"{label}: downloading from iCloud ({n} of {len(batch)})")
                log.info("%s: downloaded %s of %s", label, n, len(batch))
            if len(batch) >= 3 and not ready:  # every download failed: iCloud trouble rather than one odd file
                raise Fail(EXIT_ICLOUD, f"downloads from iCloud failed in {label} (see the log). Nothing was deleted.")
            if not ready:
                continue
            # upload originals (not for recent photos: they stay in iCloud until they're old enough)
            if not recent:
                self.progress(f"{label}: uploading to the archive")
                uploads = []
                for a, row, _paths, got in ready:
                    have = row.get("files") or {}
                    for kind, (v, rel, sha) in got.items():
                        key = f"{self.cfg.prefix}/photos/{rel}"
                        if kind in have or index.photos.get(rel) == v.size:
                            continue  # already archived (previews being redone)
                        uploads.append((staging / rel, key, sha, a.id))
                with ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(lambda u: self.store.put(u[0], u[1], self.cfg.storage_class,
                                                           {"Metadata": {"sha256": u[2], "icloud-asset": u[3][:200]}}), uploads))
                self.new_files += len(uploads)
                self.new_bytes += sum(u[0].stat().st_size for u in uploads)
            # previews
            self.progress(f"{label}: making previews and analysing photos")
            for a, _row, _paths, got in ready:
                groups.append({"files": [rel for (_, rel, _) in got.values()], "tags": sorted(a.tags)})
            self.previews(staging, groups, recent)
            # ledger
            now = int(time.time())
            for a, row, paths, got in ready:
                row = {**row, "sk": a.id, "filename": a.filename, "created": a.created.isoformat(), "kind": a.kind,
                       "paths": paths, "previews_version": PREVIEWS_VERSION}
                if recent:
                    row["recent_at"] = now
                else:
                    files = dict(row.get("files") or {})
                    for kind, (v, rel, sha) in got.items():
                        files[kind] = {"key": rel, "size": v.size, "sha256": sha}
                    row.update(files=files, archived_at=row.get("archived_at") or now)
                self.rows[a.id] = row
                self.touch(row)
                self.done += 1
            self.flush()
            shutil.rmtree(staging, ignore_errors=True)
            log.info("%s: done", label)
            self.progress(f"{label}: done")

    def previews(self, staging: Path, groups: list[list[str]], recent: bool) -> None:
        if ENV.get("PREVIEWS_ENABLED", "true") != "true" or not groups:
            return
        out = self.cfg.work / "previews-out"
        shutil.rmtree(out, ignore_errors=True)
        gfile = self.cfg.work / "groups.json"
        gfile.write_text(json.dumps(groups))
        env = {**ENV, "RECENT": "true" if recent else "false"}
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("make_previews.py")), str(staging), str(out),
                            self.cfg.household, self.cfg.account, str(gfile)], env=env, check=False)
        if r.returncode != 0:
            if recent:
                log.warning("previews for recent photos failed; they'll be retried next run")
                return
            raise Fail(EXIT_PREVIEWS, "preview generation crashed. Nothing was deleted.")
        files = []
        for sub in ("previews", "thumbs", "videos", "items"):  # items last: indexing needs the previews in place
            base = out / sub
            if base.is_dir():
                files.append([(p, f"{self.cfg.prefix}/{sub}/{p.relative_to(base).as_posix()}") for p in sorted(base.rglob("*")) if p.is_file()])
        for group in files:
            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(lambda pk: self.store.put(pk[0], pk[1], "STANDARD"), group))
        shutil.rmtree(out, ignore_errors=True)

    # ---- 6: free up iCloud space
    def free_up(self, assets) -> int:
        candidates = []
        for a in assets:
            row = self.rows.get(a.id) or {}
            files = row.get("files") or {}
            if row.get("erased_at") and not row.get("deleted_at"):  # deleted in Keepsake: remove it from iCloud too
                candidates.append((a, row))
            elif (self.is_old(a) and row.get("archived_at") and not row.get("deleted_at")
                    and all(v.kind in files and int(files[v.kind]["size"]) == v.size for v in a.versions)
                    and row.get("previews_version", 0) >= 1):
                candidates.append((a, row))
        if not candidates:
            return 0
        log.info("Freeing up iCloud space: %s old photos and videos are safely archived", f"{len(candidates):,}")
        deleted, errors = 0, 0
        for n, (a, row) in enumerate(candidates, 1):
            # check again right before deleting: every file still in S3 at the right size
            if not row.get("erased_at") and any(self.store.size(f"{self.cfg.prefix}/photos/{f['key']}") != int(f["size"]) for f in row["files"].values()):
                log.warning("not removing %s from iCloud: its archived copy didn't check out", a.filename)
                continue
            try:
                self.cloud.delete(a)
            except Exception as e:  # noqa: BLE001
                errors += 1
                log.warning("couldn't remove %s from iCloud: %s", a.filename, e)
                if errors >= 5:
                    self.flush()
                    raise Fail(EXIT_DELETE, f"removing photos from iCloud kept failing ({e}). {deleted} were removed.") from e
                continue
            row = {**row, "deleted_at": int(time.time())}
            self.rows[a.id] = row
            self.touch(row)
            deleted += 1
            if n % 50 == 0:
                self.flush()
                self.progress(f"Freeing up iCloud space ({n:,} of {len(candidates):,})")
        self.flush()
        return deleted

    def mark_gone(self, assets) -> None:
        present = {a.id for a in assets}
        for row in self.rows.values():
            if row.get("archived_at") and not row.get("deleted_at") and not row.get("gone_at") and row["sk"] not in present:
                row = {**row, "gone_at": int(time.time())}
                self.rows[row["sk"]] = row
                self.touch(row)
        self.flush()

    # ---- everything
    def run(self) -> str:
        assets, index = self.survey()
        old = sorted((a for a in assets if self.is_old(a) and self.needs_work(a, False)), key=lambda a: a.created)
        recent = [a for a in assets if self.cfg.recent and a.date >= self.cfg.cutoff and self.needs_work(a, True)]
        self.total = len(old)
        log.info("To archive: %s photos and videos (%.1f GB)", f"{len(old):,}", sum(a.size for a in old) / 1e9)
        self.process(old, index, recent=False)
        if recent:
            log.info("Adding %s recent photos to the app (previews only)", f"{len(recent):,}")
            self.total, self.done = self.total + len(recent), self.done
            self.process(recent, index, recent=True)
        self.mark_gone(assets)
        removed = 0
        if self.cfg.delete:
            removed = self.free_up(assets)
        parts = [f"Archived {self.new_files:,} new files ({self.new_bytes / 1e9:.1f} GB)" if self.new_files else "Nothing new to archive"]
        if removed:
            parts.append(f"moved {removed:,} old photos to iCloud's Recently Deleted (kept there for 30 days)")
        elif not self.cfg.delete:
            parts.append("nothing removed from iCloud yet (turn on 'Free up iCloud space' when you're happy)")
        stats = self.ledger.stats(self.rows)
        self.st.set_fields(ledger=stats, previews_version=PREVIEWS_VERSION, recent_synced=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        if self.failed:
            raise Fail(EXIT_INCOMPLETE, f"{len(self.failed)} item(s) couldn't be downloaded and stay in iCloud; "
                       f"they'll be retried next run. {'; '.join(parts)}.")
        return "; ".join(parts) + "."


# ---------------------------------------------------------------------------- entry points
def link(cfg: Config, st, store: Store, cloud_cls) -> int:
    log.info("Connecting iCloud for %s", cfg.apple_id)
    st.set_fields(status="linking", message="Contacting Apple…")
    cookies = cfg.work / "cookies"
    shutil.rmtree(cookies, ignore_errors=True)
    store.pull_session(cookies)

    def ask_code():
        log.info("Apple sent a code to the trusted devices; waiting for it in the website")
        st.set_fields(status="needs_code", message="Enter the 6-digit code shown on your Apple device")
        code = st.wait_code(600)
        if code:
            st.set_fields(status="verifying", message="Checking the code…")
        return code

    from icloud import AuthFailed
    cloud = cloud_cls(cfg.apple_id, st.password(), str(cookies))
    try:
        cloud.connect(ask_code=ask_code)
    except AuthFailed as e:
        st.set_fields(status="failed", message=str(e))
        log.error("ERROR: %s", e)
        return 1
    except Exception as e:  # noqa: BLE001 - never leave the account stuck on "Connecting…"
        log.exception("ERROR: connecting failed")
        st.set_fields(status="failed", message=f"Couldn't connect to iCloud ({type(e).__name__}). Try again in a few minutes.")
        return 1
    store.push_session(cookies)
    st.set_fields(status="linked", message="Connected", linked_at=int(time.time()))
    try:
        st.record_session(str(cookies))
    except Exception as e:  # noqa: BLE001
        log.warning("couldn't record when the session expires: %s", e)
    log.info("Connected. Monthly archiving is on for this account.")
    return 0


def archive(cfg: Config, st, store: Store, cloud_cls, ledger_mod) -> int:
    from icloud import AuthFailed, AuthNeeded
    started = int(time.time())
    st.run_fields(state="running", started=started, message="Starting")
    run = None
    try:
        log.info("Restoring iCloud session")
        cookies = cfg.work / "cookies"
        shutil.rmtree(cookies, ignore_errors=True)
        store.pull_session(cookies)
        cloud = cloud_cls(cfg.apple_id, st.password(), str(cookies))
        try:
            cloud.connect(ask_code=None)
        except AuthNeeded as e:
            raise Fail(EXIT_RECONNECT, "Apple wants you to sign in again (the saved iCloud session expired). "
                                       "Open Keepsake > iCloud accounts > Reconnect.") from e
        except AuthFailed as e:  # e.g. new terms to accept, a locked Apple ID: the message says what to do
            raise Fail(EXIT_RECONNECT, str(e)) from e
        store.push_session(cookies)
        try:
            st.record_session(str(cookies))
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't record when the session expires: %s", e)
        run = Run(cfg, cloud, store, st, ledger_mod)
        message = run.run()
        store.push_session(cookies)
        _manifest(cfg, store, run)
        st.run_fields(state="ok", finished=int(time.time()), exit_code=0, files=run.new_files, message=message)
        log.info("Run complete. %s", message)
        return 0
    except Fail as e:
        log.error("ERROR: %s", e)
        if run:
            _manifest(cfg, store, run)
        st.run_fields(state="failed", finished=int(time.time()), exit_code=e.code,
                      files=run.new_files if run else 0, message=str(e))
        if e.code == EXIT_RECONNECT:
            reason = str(e) if "Reconnect" in str(e) and "session expired" not in str(e) else "Apple wants you to sign in again. Tap Reconnect."
            st.set_fields(status="needs_reconnect", message=reason)
        return e.code
    except Stopped:
        log.error("ERROR: %s", STOPPED_MESSAGE)
        if run:
            try:
                run.flush()  # keep the ledger rows of everything finished
                _manifest(cfg, store, run)
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't save progress while stopping: %s", e)
        st.run_fields(state="failed", finished=int(time.time()), exit_code=143,
                      files=run.new_files if run else 0, message=STOPPED_MESSAGE)
        return 143
    except Exception as e:  # noqa: BLE001 - always report, never leave the run "running"
        log.exception("ERROR: unexpected failure")
        st.run_fields(state="failed", finished=int(time.time()), exit_code=1, message=f"Failed: {e}")
        return 1


def _manifest(cfg: Config, store: Store, run: Run) -> None:
    if not run.manifest:
        return
    name = f"manifests/{cfg.household}/{cfg.account}/ledger-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    try:
        store.s3.put_object(Bucket=cfg.state_bucket, Key=name, Body=json.dumps(run.manifest, default=str).encode())
    except Exception as e:  # noqa: BLE001
        log.warning("couldn't save the manifest: %s", e)


STOPPED_MESSAGE = "The run was stopped before it finished. Everything archived so far is kept; the next run carries on."


def _stopped(signum, _frame):
    # ECS sends SIGTERM when a task is stopped (console, CLI, or a deploy): end cleanly so the account
    # records "stopped" instead of looking like it's still running
    raise Stopped()


def main() -> int:
    signal.signal(signal.SIGTERM, _stopped)
    if ENV.get("ARCHIVER_ENGINE") == "icloudpd":
        os.execv("/usr/local/bin/archive.sh", ["archive.sh"])
    sys.path.insert(0, str(Path(__file__).parent))
    import icloud
    import ledger
    import state
    try:
        cfg = Config()
    except Fail as e:
        log.error("ERROR: %s", e)
        return e.code
    store = Store(cfg)
    if cfg.mode == "link":
        return link(cfg, state, store, icloud.ICloud)
    return archive(cfg, state, store, icloud.ICloud, ledger)


if __name__ == "__main__":
    sys.exit(main())
