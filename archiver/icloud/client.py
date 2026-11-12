"""One signed-in iCloud account: sign in (with the 2FA code from the website), list the library, download, delete."""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator

from icloud.assets import SMART_ALBUMS, Asset, Version, to_asset
from icloud.links import refresh_links
from icloud.refusals import AuthFailed, AuthNeeded, refusal
from icloud.streaming import download

log = logging.getLogger("keepsake.icloud")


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
                self._verify(ask_code)
        except (AuthNeeded, AuthFailed):
            raise
        except Exception as e:  # noqa: BLE001 - every refusal becomes a message, never a crash
            raise AuthFailed(refusal(e)) from e

    def _verify(self, ask_code: Callable[[], str | None] | None) -> None:
        """Type in the 2FA code Apple sent, and keep the session trusted so scheduled runs don't need one."""
        if ask_code is None:
            raise AuthNeeded("Apple wants you to sign in again")
        code = ask_code()
        if not code:
            raise AuthFailed("Timed out waiting for the code. Try connecting again.")
        if not self.api.validate_2fa_code(code):
            raise AuthFailed("That code didn't work. Try connecting again and use the newest code.")
        if not self.api.is_trusted_session:
            self.api.trust_session()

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
        """Fresh download links for these assets (links.py)."""
        refresh_links(self.api, assets)

    def download(self, v: Version, dest: str, attempts: int = 4, on_retry: Callable[[], None] | None = None) -> str:
        """Stream one file to dest (streaming.py). Returns its SHA-256."""
        return download(self._chunks, v, dest, attempts, on_retry)

    @staticmethod
    def delete(a: Asset) -> None:
        """Move one asset to iCloud's Recently Deleted (by its Apple asset ID, nothing else)."""
        a._raw.delete()
