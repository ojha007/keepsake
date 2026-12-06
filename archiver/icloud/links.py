"""Fresh download links. Apple's links are signed and expire after a few minutes, and a big library takes hours to
download, so links are refreshed in small chunks right before downloading (one request per chunk: a CloudKit lookup
of the assets' master records, which hold the links)."""
from __future__ import annotations

import logging

from icloud.assets import Asset, to_asset

log = logging.getLogger("keepsake.icloud")
LOOKUP_MAX = 100  # records per CloudKit lookup


def refresh_links(photos, assets: list[Asset]) -> None:
    """photos: the opened iCloud Photos service."""
    client = getattr(photos, "private_client", None)
    if client is None:
        return
    for zone, group in _by_zone(assets).items():
        for i in range(0, len(group), LOOKUP_MAX):
            _refresh_chunk(client, zone, group[i:i + LOOKUP_MAX])


def _by_zone(assets: list[Asset]) -> dict[tuple, list[Asset]]:
    """Assets grouped by the library zone they're in (the personal library, a shared library)."""
    from pyicloud.services.photos_cloudkit import PRIMARY_ZONE

    out: dict[tuple, list[Asset]] = {}
    for a in assets:
        zone = dict(getattr(getattr(a._raw, "_library", None), "zone_id", None) or PRIMARY_ZONE)
        out.setdefault(tuple(sorted(zone.items())), []).append(a)
    return out


def _refresh_chunk(client, zone: tuple, chunk: list[Asset]) -> None:
    from pyicloud.common.cloudkit import CKRecord, CKZoneIDReq

    try:
        resp = client.lookup(record_names=[a._raw.master_id for a in chunk], zone_id=CKZoneIDReq(**dict(zone)))
    except Exception as e:  # noqa: BLE001 - downloads will retry and say why
        log.warning("couldn't refresh download links: %s", e)
        return
    masters = {r.recordName: r for r in resp.records if isinstance(r, CKRecord)}
    for a in chunk:
        m = masters.get(a._raw.master_id)
        if m is not None:
            _relink(a, m)


def _relink(a: Asset, master) -> None:
    """Point the asset's versions at the links in a freshly fetched master record."""
    raw = type(a._raw)(a._raw._service, master, a._raw.asset_record, library=getattr(a._raw, "_library", None))
    fresh = {v.kind: v.url for v in to_asset(raw).versions}
    for v in a.versions:
        v.url = fresh.get(v.kind) or v.url
    a._raw = raw
