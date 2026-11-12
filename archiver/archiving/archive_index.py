"""What's already in the archive (photos/, previews/, videos/), and which asset owns each file name.

Every name (rel path under photos/) belongs to one asset: `owner` maps names to the Apple asset ID using them,
from the ledger and as assets are planned, so two assets can never be given the same name."""
from __future__ import annotations

from archiving.config import PREVIEWS_VERSION
from archiving.names import norm_stem


class ArchiveIndex:
    def __init__(self, photos: dict[str, int], previews: set[str], videos: set[str] = frozenset()):
        self.photos = photos      # {rel: size}
        self.previews = previews  # "<rel>.jpg" names under previews/
        self.videos = videos      # "<rel>.mp4" names under videos/ (playable copies, added in previews version 2)
        self.owner: dict[str, str] = {}
        self.by_stem: dict[tuple[str, str], list[str]] = {}
        for rel in photos:
            month, _, name = rel.rpartition("/")
            self.by_stem.setdefault((month, norm_stem(name)), []).append(rel)

    @classmethod
    def load(cls, store, prefix: str) -> ArchiveIndex:
        return cls(store.list(f"{prefix}/photos/"), set(store.list(f"{prefix}/previews/")), set(store.list(f"{prefix}/videos/")))

    def find(self, month: str, name: str, size: int, alt_name: str = "") -> str | None:
        """An unclaimed archived file in that month folder with this name (give or take icloudpd's additions) and size."""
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
