"""Storage & savings (admins): how big the archive is, what it costs, how much iCloud space it freed."""
from __future__ import annotations

import os

import store
from services import billing, tasks
from web.http import Request
from web.router import Access, router

PRICE_STANDARD_GB = float(os.environ.get("PRICE_STANDARD_GB", "0.025"))  # S3 Standard, US$/GB-month (Sydney)
PRICE_ARCHIVE_GB = float(os.environ.get("PRICE_ARCHIVE_GB", "0.002"))    # Glacier Deep Archive, US$/GB-month (Sydney)
GB = 1024 ** 3


def _freed(a: dict, st: dict) -> int:
    if (a.get("ledger") or {}).get("freed_bytes") is not None:  # exact, from the archive ledger
        return int(a["ledger"]["freed_bytes"])
    # older archives: everything archived is older than "Keep in iCloud", so once a run has finished with
    # "Free up iCloud space" on, all of it has left iCloud
    run = a.get("last_run") or {}
    last_ok = run.get("finished") if run.get("state") == "ok" else None
    if a.get("delete_from_icloud") and last_ok and last_ok >= int(a.get("delete_enabled_at") or 0):
        return st.get("originals_bytes", 0)
    return 0


@router.get("/api/storage", access=Access.ADMIN)
def storage(req: Request):
    out, totals = [], {"originals_bytes": 0, "originals_files": 0, "previews_bytes": 0, "freed_bytes": 0}
    for a in sorted(store.list_accounts(req.household), key=lambda a: a.get("created", 0)):
        st = a.get("storage") or {}
        row = {"id": a["id"], "name": a["name"], "freeing": bool(a.get("delete_from_icloud")), "freed_bytes": _freed(a, st),
               "updated": st.get("updated"),
               **{k: st.get(k, 0) for k in ("originals_bytes", "originals_files", "previews_bytes", "videos_bytes")}}
        out.append(row)
        totals["originals_bytes"] += row["originals_bytes"]
        totals["originals_files"] += row["originals_files"]
        totals["previews_bytes"] += row["previews_bytes"] + row["videos_bytes"]
        totals["freed_bytes"] += row["freed_bytes"]
    cost = totals["originals_bytes"] / GB * PRICE_ARCHIVE_GB + totals["previews_bytes"] / GB * PRICE_STANDARD_GB
    return {"accounts": out, "totals": totals, "monthly_storage_usd": round(cost, 2),
            "prices": {"archive_gb": PRICE_ARCHIVE_GB, "standard_gb": PRICE_STANDARD_GB}, "bill": billing.latest(),
            "updated": min((r["updated"] for r in out if r["updated"]), default=None)}


@router.post("/api/storage/refresh", access=Access.ADMIN)
def storage_refresh(req: Request):
    tasks.enqueue("storage_stats", req.household)
    return {"ok": True, "message": "Counting your archive. This takes up to a minute."}
