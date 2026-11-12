"""The ledger rows of one account, in memory: read once per run, changed rows written back in groups.
(ledger.py describes the rows and talks to DynamoDB.)"""
from __future__ import annotations


def used_names(row: dict) -> dict[str, str]:
    """{version kind: file name under photos/} that a row uses: archived files, else the planned names."""
    return {**(row.get("paths") or {}), **{k: f["key"] for k, f in (row.get("files") or {}).items()}}


def archived_names(row: dict) -> list[str]:
    """The asset's files under photos/: archived ones, else the planned ones (a recent photo)."""
    return [f["key"] for f in (row.get("files") or {}).values()] or list((row.get("paths") or {}).values())


class Book:
    def __init__(self, cfg, ledger_mod):
        self.cfg, self.ledger = cfg, ledger_mod
        self.rows: dict[str, dict] = {}
        self.changed: dict[str, dict] = {}
        self.manifest: list[dict] = []  # every row written this run, saved to the state bucket at the end

    def load(self) -> None:
        self.rows = self.ledger.load(self.cfg.household, self.cfg.account)

    def get(self, asset_id: str) -> dict:
        return self.rows.get(asset_id) or {}

    def put(self, row: dict) -> None:
        self.rows[row["sk"]] = row
        self.changed[row["sk"]] = row

    def update(self, asset_id: str, **fields) -> dict:
        row = {**self.get(asset_id), "sk": asset_id, **fields}
        self.put(row)
        return row

    def flush(self) -> None:
        if self.changed:
            self.ledger.save(self.cfg.household, self.cfg.account, list(self.changed.values()))
            self.manifest += list(self.changed.values())
            self.changed = {}

    def stats(self) -> dict:
        return self.ledger.stats(self.rows)
