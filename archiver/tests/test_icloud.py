"""icloud.to_asset with real pyicloud PhotoAsset objects built from CloudKit-shaped records."""
import base64
import os
import sys

import pytest

pytest.importorskip("pyicloud")
from pyicloud.services.photos_cloudkit.service import PhotoAsset  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import icloud  # noqa: E402


def rec(name, rtype, fields):
    return {"recordName": name, "recordType": rtype, "fields": {k: {"value": v} for k, v in fields.items()}}


def res(size, url):
    return {"size": size, "downloadURL": url, "fileChecksum": "ck"}


def enc(s):
    return base64.b64encode(s.encode()).decode()


def test_live_photo_with_an_edit():
    master = rec("M1", "CPLMaster", {
        "filenameEnc": enc("IMG_0665.HEIC"), "itemType": "public.heic", "resOriginalFileType": "public.heic",
        "resOriginalRes": res(2400000, "https://x/o"), "resOriginalVidComplRes": res(3100000, "https://x/v"),
        "resOriginalVidComplFileType": "com.apple.quicktime-movie",
        "resJPEGFullRes": res(1800000, "https://x/a"), "resJPEGFullFileType": "public.jpeg"})
    a = icloud.to_asset(PhotoAsset(None, master, rec("A1", "CPLAsset", {"assetDate": 1712900000000})))
    assert (a.id, a.kind, a.month) == ("A1", "live", "2024/04")
    assert [(v.kind, v.name, v.size) for v in a.versions] == [
        ("original", "IMG_0665.HEIC", 2400000), ("adjusted", "IMG_0665-adjusted.JPG", 1800000),
        ("live", "IMG_0665_HEVC.MOV", 3100000)]


def test_video_and_plain_photo():
    vm = rec("M2", "CPLMaster", {"filenameEnc": enc("IMG_0700.MOV"), "itemType": "com.apple.quicktime-movie",
                                 "resOriginalFileType": "com.apple.quicktime-movie", "resOriginalRes": res(5_000_000, "https://x/m")})
    v = icloud.to_asset(PhotoAsset(None, vm, rec("A2", "CPLAsset", {"assetDate": 1600000000000})))
    assert v.kind == "video" and [(x.kind, x.name) for x in v.versions] == [("original", "IMG_0700.MOV")]
    pm = rec("M3", "CPLMaster", {"filenameEnc": enc("IMG_1.JPG"), "itemType": "public.jpeg", "resOriginalFileType": "public.jpeg",
                                 "resOriginalRes": res(900, "https://x/p")})
    p = icloud.to_asset(PhotoAsset(None, pm, rec("A3", "CPLAsset", {"assetDate": 1600000000000})))
    assert p.kind == "photo" and [x.kind for x in p.versions] == ["original"]


def test_apple_media_types_on_the_record():
    pm = rec("M4", "CPLMaster", {"filenameEnc": enc("IMG_9.PNG"), "itemType": "public.png", "resOriginalFileType": "public.png",
                                 "resOriginalRes": res(900, "https://x/s")})
    shot = icloud.to_asset(PhotoAsset(None, pm, rec("A4", "CPLAsset", {"assetDate": 1600000000000, "assetSubtypeV2": 3})))
    burst = icloud.to_asset(PhotoAsset(None, pm, rec("A5", "CPLAsset", {"assetDate": 1600000000000, "burstId": "B-1"})))
    plain = icloud.to_asset(PhotoAsset(None, pm, rec("A6", "CPLAsset", {"assetDate": 1600000000000, "assetSubtypeV2": 0})))
    assert (shot.tags, burst.tags, plain.tags) == ({"screenshots"}, {"bursts"}, set())


def test_smart_albums_become_media_types():
    class Album(list):
        pass

    class P:
        def __init__(self, i):
            self.id = i

    class Albums:
        def find(self, name):
            if name == "Slo-mo":
                raise RuntimeError("Apple said no")
            return {"Panoramas": Album([P("A1")]), "Screenshots": Album([P("A1"), P("A2")])}.get(name)

    c = icloud.ICloud("a", "b", "/tmp")
    c.api = type("Api", (), {"photos": type("Ph", (), {"albums": Albums()})()})()
    assert c.smart_tags() == {"A1": {"panoramas", "screenshots"}, "A2": {"screenshots"}}


def test_apple_refusals_become_messages(monkeypatch, tmp_path):
    import pyicloud
    from pyicloud import exceptions as x

    class Service:
        requires_2fa, requires_2sa, is_trusted_session = True, False, False
        refuse = None

        def __init__(self, *a, **k):
            if Service.refuse == "login":
                raise x.PyiCloudFailedLoginException("Invalid email/password combination.")

        def validate_2fa_code(self, code):
            # what happened to Sadichhaya: the code is fine, but Apple's new terms block the trust step
            raise x.PyiCloudAcceptTermsException("You must accept the updated terms of service to continue.")

    monkeypatch.setattr(pyicloud, "PyiCloudService", Service)
    c = icloud.ICloud("s@example.com", "pw", str(tmp_path))
    with pytest.raises(icloud.AuthFailed, match="updated iCloud's terms"):
        c.connect(ask_code=lambda: "123456")
    with pytest.raises(icloud.AuthNeeded):
        c.connect(ask_code=None)  # a scheduled run can't type a code
    Service.refuse = "login"
    with pytest.raises(icloud.AuthFailed, match="didn't accept that Apple ID or password"):
        c.connect(ask_code=lambda: "123456")


def test_photos_open_with_retries_and_say_why_when_they_dont(monkeypatch):
    from pyicloud import exceptions as x

    class Api:
        tries, refreshed, requires_2fa, requires_2sa = 0, 0, False, False
        _photos = None

        @property
        def photos(self):
            Api.tries += 1
            if Api.tries < 3:
                try:
                    raise x.PyiCloudServiceNotActivatedException("iCloud Photo Library not finished indexing.")
                except Exception as e:
                    raise x.PyiCloudServiceUnavailable("Photos service not available") from e
            return "PHOTOS"

        def authenticate(self):
            Api.refreshed += 1

    c = icloud.ICloud("a", "b", "/tmp")
    c.api = Api()
    waits = []
    assert c.open_photos(waits=(1, 2, 3), sleep=waits.append) == "PHOTOS"
    assert (Api.tries, Api.refreshed, waits) == (3, 2, [1, 2])

    Api.tries = -100  # never opens: the message explains Apple's real reason, not "service not available"
    with pytest.raises(icloud.PhotosUnavailable, match="still preparing") as e:
        c.open_photos(waits=(1,), sleep=lambda s: None)
    assert "not finished indexing" in icloud.cause_chain(e.value.__cause__)


def test_photos_open_once_for_every_download():
    class Api:
        opened = 0

        @property
        def photos(self):
            Api.opened += 1
            return type("Ph", (), {"albums": {}})()

    c = icloud.ICloud("a", "b", "/tmp")
    c.api = Api()
    c.photos, c.photos, c.smart_tags()
    assert Api.opened == 1
