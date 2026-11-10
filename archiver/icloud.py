"""iCloud Photos through pyicloud: sign in (with the 2FA code from the website), list every asset with its
Apple asset ID, stream files to disk, and delete by asset ID.

Each asset becomes an `Asset` with up to three files ("versions"):
  original  the photo or video as taken                       IMG_0665.HEIC
  adjusted  the edited version, if it was edited               IMG_0665-adjusted.JPEG
  live      a Live Photo's short video                         IMG_0665_HEVC.MOV (or IMG_0665.MOV for JPEG photos)
Files go in a YYYY/MM folder by capture date (UTC), the same layout icloudpd used, so the existing archive lines up.

Each asset also carries Apple's media types (`tags`), for the app's collections: screenshots and bursts come from
the asset record; panoramas, slo-mo and time-lapse from Apple's smart albums (see ICloud.smart_tags).
"""
from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone

log = logging.getLogger("keepsake.icloud")

UNSAFE = re.compile(r"[\x00-\x1f/\\:*?\"<>|]+")
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".3gp"}


class AuthNeeded(Exception):
    """Apple wants a new 2FA code (the saved session expired). Needs Reconnect in the website."""


class AuthFailed(Exception):
    """Apple refused the sign-in; the message is shown to the user."""


@dataclass(slots=True)
class Version:
    kind: str            # original | adjusted | live
    name: str            # file name in the archive
    size: int
    url: str | None
    fingerprint: str | None = None


@dataclass(slots=True)
class Asset:
    id: str
    filename: str
    created: datetime    # capture date, UTC
    kind: str            # photo | live | video
    versions: list[Version] = field(default_factory=list)
    tags: set[str] = field(default_factory=set)  # Apple's media types: screenshots, bursts, panoramas, ...
    _raw: object = None  # the pyicloud PhotoAsset (for downloading and deleting)

    @property
    def month(self) -> str:
        return self.created.strftime("%Y/%m")

    @property
    def date(self) -> str:
        return self.created.strftime("%Y-%m-%d")

    @property
    def size(self) -> int:
        return sum(v.size for v in self.versions)


# Apple's smart albums that become Keepsake collections (Videos and Live Photos come from the files themselves)
SMART_ALBUMS = {"Panoramas": "panoramas", "Slo-mo": "slomo", "Time-lapse": "timelapse", "Screenshots": "screenshots"}
SCREENSHOT_SUBTYPE = 3  # assetSubtypeV2 of a screenshot (the value pyicloud itself uses)


def record_tags(p) -> set[str]:
    """Media types written on the asset record itself."""
    from pyicloud.services.photos_cloudkit.mappers import record_field_value

    tags: set[str] = set()
    rec = getattr(p, "asset_record", None)
    if rec is None:
        return tags
    try:
        if record_field_value(rec, "assetSubtypeV2") == SCREENSHOT_SUBTYPE:
            tags.add("screenshots")
        if record_field_value(rec, "burstId"):
            tags.add("bursts")
    except Exception:  # noqa: BLE001 - media types are nice to have
        pass
    return tags


def clean_name(name: str) -> str:
    name = UNSAFE.sub("_", name).strip(" .") or "file"
    return name[:200]


def version_names(filename: str, original_name: str, adjusted_name: str | None, has_live: bool) -> dict[str, str]:
    """File names for an asset's versions (see the module docstring)."""
    stem, ext = os.path.splitext(clean_name(original_name or filename))
    names = {"original": f"{stem}{ext}"}
    if adjusted_name:
        names["adjusted"] = f"{stem}-adjusted{os.path.splitext(adjusted_name)[1] or '.JPEG'}"
    if has_live:
        names["live"] = f"{stem}_HEVC.MOV" if ext.lower() in (".heic", ".heif") else f"{stem}.MOV"
    return names


def to_asset(p) -> Asset:
    """Turn a pyicloud PhotoAsset into an Asset."""
    from pyicloud.services.photos_cloudkit.mappers import build_photo_resource

    res = p.resources
    original = res.get("original")
    adjusted = None
    if p.item_type != "movie":  # the edited full-size version isn't in pyicloud's default list
        adjusted = build_photo_resource(key="adjusted", prefix="resJPEGFull", master_record=p.master_record,
                                        filename=p.filename, item_type_extensions=p.FILE_TYPE_EXTENSIONS,
                                        is_live_photo=False, item_type_lookup=p.ITEM_TYPES)
        if adjusted and (not adjusted.url or not adjusted.size):
            adjusted = None
    live = res.get("original_video") if p.is_live_photo else None
    names = version_names(p.filename, original.filename if original else p.filename,
                          adjusted.filename if adjusted else None, live is not None)
    created = p.asset_date
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    a = Asset(id=p.id, filename=p.filename, created=created.astimezone(timezone.utc),
              kind="video" if p.item_type == "movie" else ("live" if live else "photo"), tags=record_tags(p), _raw=p)
    for kind, r in (("original", original), ("adjusted", adjusted), ("live", live)):
        if r is not None and r.url:
            a.versions.append(Version(kind, names[kind], int(r.size or 0), r.url, r.checksum))
    return a


class ICloud:
    """One signed-in iCloud account."""

    def __init__(self, apple_id: str, password: str, cookie_dir: str):
        self.apple_id, self.password, self.cookie_dir = apple_id, password, cookie_dir
        self.api = None

    # ---------- sign in ----------
    def connect(self, ask_code: Callable[[], str | None] | None = None) -> None:
        """Sign in using the saved session if it's still trusted. If Apple wants a 2FA code: with ask_code
        (connecting from the website) ask for it; without (a scheduled run) raise AuthNeeded.
        Apple's other reasons to refuse become AuthFailed with a message for the account card."""
        from pyicloud import PyiCloudService

        try:
            self.api = PyiCloudService(self.apple_id, self.password, cookie_directory=self.cookie_dir)
            if self.api.requires_2fa or self.api.requires_2sa:
                if ask_code is None:
                    raise AuthNeeded("Apple wants you to sign in again")
                code = ask_code()
                if not code:
                    raise AuthFailed("Timed out waiting for the code. Try connecting again.")
                if not self.api.validate_2fa_code(code):
                    raise AuthFailed("That code didn't work. Try connecting again and use the newest code.")
                if not self.api.is_trusted_session:
                    self.api.trust_session()
        except (AuthNeeded, AuthFailed):
            raise
        except Exception as e:  # noqa: BLE001 - every refusal becomes a message, never a crash
            raise AuthFailed(refusal(e)) from e

    # ---------- photos ----------
    def assets(self, on_progress: Callable[[int], None] | None = None) -> Iterator[Asset]:
        """Every photo and video in the library (newest first)."""
        n = 0
        for p in self.api.photos.all:
            try:
                yield to_asset(p)
            except Exception as e:  # noqa: BLE001 - one odd record must not stop the listing
                log.warning("skipping an asset Apple returned incompletely (%s): %s", getattr(p, "id", "?"), e)
                continue
            n += 1
            if on_progress and n % 500 == 0:
                on_progress(n)

    def smart_tags(self) -> dict[str, set[str]]:
        """Asset ID -> Apple media types, from Apple's smart albums (Panoramas, Slo-mo, ...). Best effort:
        an album that can't be listed is skipped."""
        out: dict[str, set[str]] = {}
        albums = self.api.photos.albums
        for name, tag in SMART_ALBUMS.items():
            try:
                album = albums.find(name) if hasattr(albums, "find") else albums[name]
                if album is None:
                    continue
                for p in album:
                    out.setdefault(p.id, set()).add(tag)
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't list the %s album: %s", name, e)
        return out

    def _chunks(self, url: str) -> Iterator[bytes]:
        photos = self.api.photos
        client = getattr(photos, "private_client", None)
        if client is not None and hasattr(client, "download_asset_stream"):
            try:
                yield from client.download_asset_stream(url, chunk_size=1 << 20)
                return
            except TypeError:  # older signature
                yield from client.download_asset_stream(url)
                return
        r = self.api.session.get(url, stream=True, timeout=300)
        r.raise_for_status()
        yield from r.iter_content(1 << 20)

    def refresh(self, assets: list[Asset]) -> None:
        """Get fresh download links. Apple's links are signed and expire after a few minutes, and a big library
        takes hours to download, so links are refreshed in small chunks right before downloading (one request
        per chunk: a CloudKit lookup of the assets' master records, which hold the links)."""
        from pyicloud.common.cloudkit import CKRecord, CKZoneIDReq
        from pyicloud.services.photos_cloudkit import PRIMARY_ZONE

        client = getattr(self.api.photos, "private_client", None)
        if client is None:
            return
        by_zone: dict[tuple, list[Asset]] = {}
        for a in assets:
            zone = dict(getattr(getattr(a._raw, "_library", None), "zone_id", None) or PRIMARY_ZONE)
            by_zone.setdefault(tuple(sorted(zone.items())), []).append(a)
        for zone, group in by_zone.items():
            for i in range(0, len(group), 100):
                chunk = group[i:i + 100]
                try:
                    resp = client.lookup(record_names=[a._raw.master_id for a in chunk], zone_id=CKZoneIDReq(**dict(zone)))
                except Exception as e:  # noqa: BLE001 - downloads will retry and say why
                    log.warning("couldn't refresh download links: %s", e)
                    continue
                masters = {r.recordName: r for r in resp.records if isinstance(r, CKRecord)}
                for a in chunk:
                    m = masters.get(a._raw.master_id)
                    if m is None:
                        continue
                    raw = type(a._raw)(a._raw._service, m, a._raw.asset_record, library=getattr(a._raw, "_library", None))
                    fresh = {v.kind: v.url for v in to_asset(raw).versions}
                    for v in a.versions:
                        v.url = fresh.get(v.kind) or v.url
                    a._raw = raw

    def download(self, v: Version, dest: str, attempts: int = 4, on_retry: Callable[[], None] | None = None) -> str:
        """Stream one file to dest; check its size. Returns its SHA-256. Retries with backoff, refreshing the
        download link first (on_retry), since an expired link is the usual reason a download fails."""
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        last: Exception | None = None
        for i in range(attempts):
            if i and on_retry:
                try:
                    on_retry()
                except Exception as e:  # noqa: BLE001
                    log.warning("couldn't refresh the link for %s: %s", v.name, e)
            h, n = hashlib.sha256(), 0
            part = f"{dest}.{os.getpid()}-{threading.get_ident()}.part"  # this download's own temp file
            try:
                with open(part, "wb") as f:
                    for chunk in self._chunks(v.url):
                        f.write(chunk)
                        h.update(chunk)
                        n += len(chunk)
                if v.size and n != v.size:
                    raise OSError(f"got {n} bytes, Apple said {v.size}")
                os.replace(part, dest)
                return h.hexdigest()
            except Exception as e:  # noqa: BLE001
                last = e
                with contextlib.suppress(OSError):
                    os.remove(part)
                log.warning("download of %s failed (try %d of %d): %s", v.name, i + 1, attempts, e)
                time.sleep(min(60, 3 * 2 ** i))
        raise OSError(f"couldn't download {v.name}: {last}")

    @staticmethod
    def delete(a: Asset) -> None:
        """Move one asset to iCloud's Recently Deleted (by its Apple asset ID, nothing else)."""
        a._raw.delete()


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
