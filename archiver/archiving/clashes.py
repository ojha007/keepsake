"""Claim the names the ledger uses, repairing clashes from before November 2026: two assets downloaded in the same
batch could be given the same name (and one file overwrote the other). The asset whose file is really there keeps
the name (the archive records each original's asset ID); the others are downloaded again under their own names.
All of them get fresh previews."""
from __future__ import annotations

from archiving.archive_index import ArchiveIndex
from archiving.ledger_book import Book, used_names
from archiving.logs import log


class NameClaims:
    def __init__(self, cfg, store, book: Book, index: ArchiveIndex, failed: list[str]):
        self.cfg, self.store, self.book, self.index, self.failed = cfg, store, book, index, failed

    def claim(self) -> None:
        users = self._users()
        clashes = {rel: who for rel, who in users.items() if len({aid for aid, _ in who}) > 1}
        for rel, who in users.items():
            if rel not in clashes:
                self.index.claim([rel], who[0][0])
        if clashes:
            log.warning("%s file names were used by more than one photo; fixing them", len(clashes))
            for rel, who in clashes.items():
                self._repair(rel, who)
            self.book.flush()

    def _users(self) -> dict[str, list[tuple[str, str]]]:
        """{name: [(asset ID, version kind), ...]} for every name in the ledger."""
        users: dict[str, list[tuple[str, str]]] = {}
        for aid in sorted(self.book.rows):
            for kind, rel in used_names(self.book.rows[aid]).items():
                users.setdefault(rel, []).append((aid, kind))
        return users

    def _repair(self, rel: str, who: list[tuple[str, str]]) -> None:
        keeper = self._keeper(rel, who)
        if keeper:
            self.index.claim([rel], keeper)
        for aid, kind in who:
            row = dict(self.book.rows[aid])
            if aid != keeper:
                if row.get("deleted_at") and kind in (row.get("files") or {}):
                    self._lost(aid, row)
                row["files"] = {k: f for k, f in (row.get("files") or {}).items() if k != kind}
                row["paths"] = {k: r for k, r in (row.get("paths") or {}).items() if k != kind}
            row.pop("recent_at", None)
            row["previews_version"] = 0
            self.book.put(row)

    def _keeper(self, rel: str, who: list[tuple[str, str]]) -> str | None:
        """The asset whose file the archive really holds: by the asset ID recorded on upload, else by size."""
        ids = {aid for aid, _ in who}
        keeper = self.store.asset_of(self.cfg.photo_key(rel)) if rel in self.index.photos else None
        if keeper in ids:
            return keeper
        return next((aid for aid, kind in who if self._size(aid, kind) == self.index.photos.get(rel)), None)

    def _size(self, aid: str, kind: str) -> int | None:
        f = (self.book.rows[aid].get("files") or {}).get(kind)
        return int(f["size"]) if f else None

    def _lost(self, aid: str, row: dict) -> None:
        log.error("%s (%s) was removed from iCloud, but another photo with the same name overwrote its archived copy. "
                  "Recover it from iCloud's Recently Deleted (kept 30 days) and the next run archives it.",
                  row.get("filename", aid), (row.get("created") or "")[:10])
        self.failed.append(aid)
