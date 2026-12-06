"""The pyicloud-based archiver (archive.py + ledger.py) against a fake iCloud library and a fake AWS (moto)."""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import archive  # noqa: E402
from archiving import download  # noqa: E402
import icloud  # noqa: E402
import ledger  # noqa: E402

HH, ACC, BUCKET, STATE = "home", "amir", "archive-test", "state-test"
PREFIX = f"households/{HH}/{ACC}"
NOW = datetime.now(timezone.utc)


def days_ago(n):
    return NOW - timedelta(days=n)


def content(asset_id, kind, size):
    return (f"{asset_id}:{kind}:".encode() * (size // 8 + 2))[:size]


def make_asset(aid, name, created, kind="photo", size=1000, adjusted=0, live=0):
    a = icloud.Asset(id=aid, filename=name, created=created, kind=kind)
    stem, ext = os.path.splitext(name)
    names = icloud.version_names(name, name, f"{stem}.JPEG" if adjusted else None, bool(live))
    a.versions.append(icloud.Version("original", names["original"], size, f"u:{aid}:original"))
    if adjusted:
        a.versions.append(icloud.Version("adjusted", names["adjusted"], adjusted, f"u:{aid}:adjusted"))
    if live:
        a.versions.append(icloud.Version("live", names["live"], live, f"u:{aid}:live"))
    return a


class FakeCloud:
    def __init__(self, assets, fail=(), auth=None, stale=(), photos_error=None):
        self.library = {a.id: a for a in assets}
        self.fail, self.auth, self.stale, self.refreshed = set(fail), auth, set(stale), []
        self.downloads, self.deleted = [], []
        self.photos_error = photos_error

    @property
    def photos(self):
        if self.photos_error:
            raise self.photos_error
        return object()

    def connect(self, ask_code=None):
        if self.auth:
            raise self.auth

    def assets(self, on_progress=None):
        return iter(sorted(self.library.values(), key=lambda a: a.created, reverse=True))

    refreshed: list

    def refresh(self, assets):
        self.refreshed.append([a.id for a in assets])
        for a in assets:
            if a.id in self.stale:  # a fresh link works
                self.stale.discard(a.id)

    def download(self, v, dest, attempts=1, on_retry=None):
        aid = v.url.split(":")[1]
        if aid in self.stale:
            if not on_retry:
                raise OSError("410 link expired")
            on_retry()
        if aid in self.fail:
            raise OSError("network down")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(content(aid, v.kind, v.size))
        self.downloads.append(v.url)
        return "sha-" + aid

    def delete(self, a):
        self.deleted.append(a.id)
        del self.library[a.id]


class FakeState:
    def __init__(self):
        self.fields, self.runs = {}, []

    def set_fields(self, **f):
        self.fields.update(f)

    def run_fields(self, **f):
        self.runs.append(f)

    def password(self):
        return "pw"

    def record_session(self, d):
        return (0, "estimate")

    def wait_code(self, seconds=600):
        return "123456"


@pytest.fixture()
def aws(monkeypatch, tmp_path):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-2")
    monkeypatch.setenv("TABLE", "photos")
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"})
        boto3.client("s3").create_bucket(Bucket=STATE, CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"})
        boto3.client("dynamodb").create_table(
            TableName="photos", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}])
        ledger.table.cache_clear()
        yield tmp_path


def config(tmp_path, **env):
    base = {"HOUSEHOLD_ID": HH, "ACCOUNT_ID": ACC, "ICLOUD_USERNAME": "a@icloud.com", "ARCHIVE_BUCKET": BUCKET,
            "STATE_BUCKET": STATE, "AWS_REGION": "ap-southeast-2", "KEEP_DAYS": "365", "WORK_DIR": str(tmp_path / "work"),
            "PREVIEWS_DONE": "2"}
    return archive.Config({**base, **{k: str(v) for k, v in env.items()}})


def run(tmp_path, cloud, monkeypatch, **env):
    """One archive run. Previews are faked: each asset gets previews/<first file>.jpg."""
    made = []

    def fake_previews(self, staging, groups, recent):
        for group in groups:
            g = group["files"]
            made.append((g, recent))
            boto3.client("s3").put_object(Bucket=BUCKET, Key=f"{PREFIX}/previews/{g[0]}.jpg", Body=b"p")
    monkeypatch.setattr(archive.Run, "previews", fake_previews)
    st = FakeState()
    cfg = config(tmp_path, **env)
    code = archive.archive(cfg, st, archive.Store(cfg), lambda *a: cloud, ledger)
    return code, st, made


def s3_photos():
    s3 = boto3.client("s3")
    out = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=f"{PREFIX}/photos/"):
        for o in page.get("Contents", []):
            out[o["Key"][len(PREFIX) + 8:]] = o["Size"]
    return out


def put_old(rel, size, preview=True):
    s3 = boto3.client("s3")
    s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{rel}", Body=b"x" * size, StorageClass="DEEP_ARCHIVE")
    if preview:
        s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}/previews/{rel}.jpg", Body=b"p")


# ------------------------------------------------------------------------------------------------ tests
def test_names_follow_the_icloudpd_layout():
    assert icloud.version_names("IMG_1.HEIC", "IMG_1.HEIC", "IMG_1.JPEG", True) == {
        "original": "IMG_1.HEIC", "adjusted": "IMG_1-adjusted.JPEG", "live": "IMG_1_HEVC.MOV"}
    assert icloud.version_names("IMG_2.JPG", "IMG_2.JPG", None, True)["live"] == "IMG_2.MOV"
    assert icloud.clean_name("a/b:c?.HEIC") == "a_b_c_.HEIC"
    assert archive.norm_stem("IMG_1-adjusted-12345.JPEG") == "img_1" and archive.norm_stem("IMG_1_HEVC.MOV") == "img_1"


def test_adopts_what_icloudpd_archived_and_archives_the_rest(aws, monkeypatch):
    d = days_ago(800)
    month = d.strftime("%Y/%m")
    # icloudpd's files: a Live Photo with an edit, and a clash it de-duplicated with "-<size>"
    put_old(f"{month}/IMG_1.HEIC", 1000)
    put_old(f"{month}/IMG_1-adjusted.JPEG", 400, preview=False)
    put_old(f"{month}/IMG_1_HEVC.MOV", 300, preview=False)
    put_old(f"{month}/IMG_2.HEIC", 500)
    put_old(f"{month}/IMG_2-777.HEIC", 777)
    assets = [make_asset("A1", "IMG_1.HEIC", d, "live", 1000, adjusted=400, live=300),
              make_asset("A2", "IMG_2.HEIC", d, size=500),
              make_asset("A3", "IMG_2.HEIC", d + timedelta(hours=1), size=777),
              make_asset("A4", "IMG_9.HEIC", d, size=900),                       # never archived
              make_asset("A5", "IMG_2.HEIC", d + timedelta(hours=2), size=600),  # name taken by another photo
              make_asset("R1", "IMG_5.HEIC", days_ago(10), size=200)]           # recent: preview only
    cloud = FakeCloud(assets)
    code, st, made = run(aws, cloud, monkeypatch)
    assert code == 0, st.runs[-1]

    rows = ledger.load(HH, ACC)
    assert rows["A1"]["adopted"] and set(rows["A1"]["files"]) == {"original", "adjusted", "live"}
    assert rows["A3"]["files"]["original"]["key"] == f"{month}/IMG_2-777.HEIC"
    # only the new photos were downloaded and uploaded
    assert sorted(u.split(":")[1] for u in cloud.downloads) == ["A4", "A5", "R1"]
    photos = s3_photos()
    assert photos[f"{month}/IMG_9.HEIC"] == 900
    clash = rows["A5"]["files"]["original"]["key"]
    assert clash == f"{month}/IMG_2-A5.HEIC" and photos[clash] == 600 and photos[f"{month}/IMG_2.HEIC"] == 500
    assert boto3.client("s3").head_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{clash}")["Metadata"]["sha256"] == "sha-A5"
    # the recent photo got previews but its original wasn't archived
    assert rows["R1"]["recent_at"] and not rows["R1"].get("archived_at") and not any("IMG_5" in k for k in photos)
    assert ([["%s/IMG_5.HEIC" % days_ago(10).strftime("%Y/%m")], True]) in [[g, r] for g, r in made]
    assert st.runs[-1]["state"] == "ok" and "Archived 2 new files" in st.runs[-1]["message"]
    assert st.fields["ledger"]["assets"] == 5 and st.fields["ledger"]["freed_bytes"] == 0

    # a second run has nothing to do
    cloud.downloads.clear()
    code, st, made = run(aws, cloud, monkeypatch)
    assert code == 0 and cloud.downloads == [] and "Nothing new to archive" in st.runs[-1]["message"]


def test_previews_upgrade_redownloads_only_what_needs_it(aws, monkeypatch):
    d = days_ago(500)
    m = f"{d:%Y/%m}"
    put_old(f"{m}/IMG_1.HEIC", 100)                                 # plain photo with a preview: current
    put_old(f"{m}/IMG_2.HEIC", 200)
    put_old(f"{m}/IMG_2_HEVC.MOV", 50, preview=False)              # Live Photo, no playable copy yet: redo
    put_old(f"{m}/IMG_3.HEIC", 300)
    put_old(f"{m}/IMG_3_HEVC.MOV", 60, preview=False)
    boto3.client("s3").put_object(Bucket=BUCKET, Key=f"{PREFIX}/videos/{m}/IMG_3.HEIC.mp4", Body=b"v")  # current
    cloud = FakeCloud([make_asset("A1", "IMG_1.HEIC", d, size=100),
                       make_asset("A2", "IMG_2.HEIC", d, "live", 200, live=50),
                       make_asset("A3", "IMG_3.HEIC", d, "live", 300, live=60)])
    code, st, made = run(aws, cloud, monkeypatch, PREVIEWS_DONE=0)  # the account never recorded new previews
    assert code == 0 and sorted(cloud.downloads) == ["u:A2:live", "u:A2:original"]
    assert made == [([f"{m}/IMG_2.HEIC", f"{m}/IMG_2_HEVC.MOV"], False)]
    assert "Nothing new to archive" in st.runs[-1]["message"]  # previews redone, nothing uploaded again
    assert all(r["previews_version"] == archive.PREVIEWS_VERSION for r in ledger.load(HH, ACC).values())


def test_frees_icloud_space_only_for_verified_assets(aws, monkeypatch):
    old = [make_asset(f"A{i}", f"IMG_{i}.HEIC", days_ago(400 + i), size=100 + i) for i in range(4)]
    recent = make_asset("R1", "IMG_R.HEIC", days_ago(5))
    cloud = FakeCloud([*old, recent], fail={"A3"})
    code, st, _ = run(aws, cloud, monkeypatch)  # first: archive only
    assert code == archive.EXIT_INCOMPLETE and cloud.deleted == []
    assert "1 item(s) couldn't be downloaded" in st.runs[-1]["message"]

    # someone damaged A2's archived copy: it must not be removed from iCloud
    rows = ledger.load(HH, ACC)
    boto3.client("s3").put_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{rows['A2']['files']['original']['key']}", Body=b"oops")
    code, st, _ = run(aws, cloud, monkeypatch, DELETE_FROM_ICLOUD="true")
    assert code == archive.EXIT_INCOMPLETE  # A3 still failing
    assert sorted(cloud.deleted) == ["A0", "A1"]  # not A2 (bad copy), not A3 (not archived), not R1 (recent)
    rows = ledger.load(HH, ACC)
    assert rows["A0"]["deleted_at"] and not rows["A2"].get("deleted_at")
    assert st.fields["ledger"]["freed_bytes"] == 100 + 101 and st.fields["ledger"]["freed_files"] == 2

    # A2 is archived again (its name is taken by the file that's there now, so under a name of its own),
    # and removed from iCloud once its new copy checks out
    damaged = rows["A2"]["files"].get("original")
    assert damaged is None and not rows["A2"].get("paths", {}).get("original")
    cloud.fail = set()
    code, st, _ = run(aws, cloud, monkeypatch, DELETE_FROM_ICLOUD="true")
    rows = ledger.load(HH, ACC)
    assert code == 0 and "A2" in cloud.deleted
    new_key = rows["A2"]["files"]["original"]["key"]
    assert new_key != rows["A0"]["files"]["original"]["key"] and "-A2" in new_key
    assert boto3.client("s3").head_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{new_key}")["ContentLength"] == 102


def test_items_deleted_on_a_phone_are_noted(aws, monkeypatch):
    a = make_asset("A1", "IMG_1.HEIC", days_ago(400))
    cloud = FakeCloud([a])
    run(aws, cloud, monkeypatch)
    cloud.library.clear()
    code, _, _ = run(aws, cloud, monkeypatch)
    assert code == 0 and ledger.load(HH, ACC)["A1"]["gone_at"]


def test_expired_session_asks_to_reconnect(aws, monkeypatch):
    code, st, _ = run(aws, FakeCloud([], auth=icloud.AuthNeeded("2fa")), monkeypatch)
    assert code == archive.EXIT_RECONNECT and st.fields["status"] == "needs_reconnect"
    assert st.runs[-1]["state"] == "failed" and st.runs[-1]["exit_code"] == 2


def test_icloud_outage_stops_before_anything_is_removed(aws, monkeypatch):
    assets = [make_asset(f"A{i}", f"IMG_{i}.HEIC", days_ago(400 + i)) for i in range(4)]
    cloud = FakeCloud(assets, fail={a.id for a in assets})
    code, st, _ = run(aws, cloud, monkeypatch, DELETE_FROM_ICLOUD="true")
    assert code == archive.EXIT_ICLOUD and cloud.deleted == [] and "Nothing was deleted" in st.runs[-1]["message"]


def test_download_links_are_refreshed_in_chunks(aws, monkeypatch):
    monkeypatch.setattr(download, "LINK_CHUNK", 2)
    cloud = FakeCloud([make_asset(f"A{i}", f"IMG_{i}.HEIC", days_ago(400 + i)) for i in range(5)], stale={"A0", "A3"})
    code, _, _ = run(aws, cloud, monkeypatch)
    assert code == 0 and [len(c) for c in cloud.refreshed] == [2, 2, 1] and len(s3_photos()) == 5


def test_an_expired_link_is_refreshed_before_retrying(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    c = icloud.ICloud("a", "b", str(tmp_path))
    v = icloud.Version("original", "IMG_1.HEIC", 5, "https://expired")

    def chunks(url):
        if url == "https://expired":
            raise OSError("410 Gone")
        yield b"hello"
    monkeypatch.setattr(c, "_chunks", chunks)
    refreshed = []

    def refresh():
        refreshed.append(1)
        v.url = "https://fresh"
    sha = c.download(v, str(tmp_path / "x" / "IMG_1.HEIC"), on_retry=refresh)
    assert refreshed == [1] and (tmp_path / "x" / "IMG_1.HEIC").read_bytes() == b"hello" and len(sha) == 64
    with pytest.raises(OSError, match="couldn't download"):
        c.download(icloud.Version("original", "IMG_2.HEIC", 5, "https://expired"), str(tmp_path / "y"), attempts=2)


def test_a_stopped_run_records_that_it_stopped(aws, monkeypatch):
    class Stopping(FakeCloud):
        def assets(self, on_progress=None):
            archive._stopped(15, None)
    code, st, _ = run(aws, Stopping([]), monkeypatch)
    assert code == 143 and st.runs[-1]["state"] == "failed" and "stopped before it finished" in st.runs[-1]["message"]

    # stopped in the middle of downloading: the "skip a bad photo" handler mustn't swallow it
    class StopsMidway(FakeCloud):
        def download(self, v, dest, attempts=1, on_retry=None):
            if v.url.startswith("u:A2"):
                archive._stopped(15, None)
            return super().download(v, dest, attempts, on_retry)
    cloud = StopsMidway([make_asset(f"A{i}", f"IMG_{i}.HEIC", days_ago(400 + i)) for i in range(4)])
    monkeypatch.setattr(download, "LINK_CHUNK", 1)
    code, st, _ = run(aws, cloud, monkeypatch)
    assert code == 143 and "stopped" in st.runs[-1]["message"]
    assert len(cloud.downloads) < 4


def test_batches_fit_the_disk(aws, monkeypatch):
    cloud = FakeCloud([make_asset(f"A{i}", f"IMG_{i}.HEIC", days_ago(400 + i), size=600) for i in range(5)])
    code, st, made = run(aws, cloud, monkeypatch, BATCH_GB=1.5e-6)  # 1,500 bytes: two photos per batch
    assert code == 0 and len(s3_photos()) == 5
    batches = [r["message"] for r in st.runs if str(r.get("message", "")).endswith(": done")]
    assert batches == ["Batch 1 of 3: done", "Batch 2 of 3: done", "Batch 3 of 3: done"]
    assert max(r.get("progress_done", 0) for r in st.runs) == 5


def test_recent_photo_keeps_its_place_when_archived_later(aws, monkeypatch):
    d = days_ago(100)
    month = d.strftime("%Y/%m")
    put_old(f"{month}/IMG_1.HEIC", 50)  # an unrelated older photo already has the name
    cloud = FakeCloud([make_asset("R1", "IMG_1.HEIC", d, size=80)])
    run(aws, cloud, monkeypatch)
    planned = ledger.load(HH, ACC)["R1"]["paths"]["original"]
    assert planned == f"{month}/IMG_1-R1.HEIC"
    code, _, _ = run(aws, cloud, monkeypatch, KEEP_DAYS=30)  # now it's old enough to archive
    assert code == 0 and ledger.load(HH, ACC)["R1"]["files"]["original"]["key"] == planned and s3_photos()[planned] == 80


def test_link_types_in_the_code_from_the_website(aws):
    class TwoFactorCloud(FakeCloud):
        def connect(self, ask_code=None):
            self.code = ask_code()

    cloud = TwoFactorCloud([])
    st = FakeState()
    cfg = config(aws, MODE="link")
    assert archive.link(cfg, st, archive.Store(cfg), lambda *a: cloud) == 0
    assert cloud.code == "123456" and st.fields["status"] == "linked"


def test_connecting_never_crashes_or_hangs(aws):
    class Terms(FakeCloud):
        def connect(self, ask_code=None):
            raise icloud.AuthFailed(icloud.TERMS)

    class Boom(FakeCloud):
        def connect(self, ask_code=None):
            raise RuntimeError("something unexpected")

    cfg = config(aws, MODE="link")
    st = FakeState()
    assert archive.link(cfg, st, archive.Store(cfg), lambda *a: Terms([])) == 1
    assert st.fields["status"] == "failed" and "accept them, then Reconnect" in st.fields["message"]
    st = FakeState()
    assert archive.link(cfg, st, archive.Store(cfg), lambda *a: Boom([])) == 1
    assert st.fields["status"] == "failed" and "RuntimeError" in st.fields["message"]


def test_a_scheduled_run_blocked_by_new_terms_says_why(aws, monkeypatch):
    code, st, _ = run(aws, FakeCloud([], auth=icloud.AuthFailed(icloud.TERMS)), monkeypatch)
    assert code == archive.EXIT_RECONNECT and st.fields["status"] == "needs_reconnect"
    assert "updated iCloud's terms" in st.fields["message"] and "updated iCloud's terms" in st.runs[-1]["message"]


def test_apple_media_types_reach_keepsake(aws, monkeypatch):
    d = days_ago(800)
    month = d.strftime("%Y/%m")
    put_old(f"{month}/IMG_1.HEIC", 1000)              # archived earlier (adopted): tagged through the tags file
    put_old(f"{month}/IMG_1-adjusted.JPEG", 400, preview=False)
    pano = make_asset("A1", "IMG_1.HEIC", d, size=1000, adjusted=400)
    shot = make_asset("A2", "IMG_2.PNG", d, size=500)  # new: tagged in its own item file (groups.json)
    shot.tags.add("screenshots")
    cloud = FakeCloud([pano, shot])
    cloud.smart_tags = lambda: {"A1": {"panoramas"}}
    code, _st, _made = run(aws, cloud, monkeypatch)
    assert code == 0
    body = json.loads(boto3.client("s3").get_object(Bucket=BUCKET, Key=f"{PREFIX}/meta/apple.tags.json")["Body"].read())
    # the adopted photo's Keepsake item is named after its primary file (the edit), like make_previews does
    assert body["items"] == {archive.item_id(PREFIX, [f"{month}/IMG_1.HEIC", f"{month}/IMG_1-adjusted.JPEG"]): ["panoramas"]}
    assert archive.primary_rel([f"{month}/IMG_1.HEIC", f"{month}/IMG_1-adjusted.JPEG"]).endswith("-adjusted.JPEG")


def test_new_assets_carry_their_media_types_to_previews(aws, monkeypatch):
    shot = make_asset("A2", "IMG_2.PNG", days_ago(800), size=500)
    shot.tags.add("screenshots")
    seen = []
    monkeypatch.setattr(archive.Run, "previews", lambda self, staging, gs, recent: seen.extend(gs))
    st = FakeState()
    cfg = config(aws)
    assert archive.archive(cfg, st, archive.Store(cfg), lambda *a: FakeCloud([shot]), ledger) == 0
    assert seen and seen[0]["tags"] == ["screenshots"] and seen[0]["files"][0].endswith("IMG_2.PNG")


def test_item_ids_match_make_previews():
    pytest.importorskip("pillow_heif")
    from pathlib import Path

    import make_previews
    for rels in (["2020/01/IMG_1.HEIC", "2020/01/IMG_1-adjusted.JPEG", "2020/01/IMG_1_HEVC.MOV"],
                 ["2020/01/IMG_3.HEIC", "2020/01/IMG_3.MOV"], ["2020/01/IMG_4.MOV"], ["2020/01/IMG_5.JPG", "2020/01/IMG_5.HEIC"]):
        primary, _ = make_previews.pick_primary([Path(r) for r in rels])
        assert archive.primary_rel(rels) == primary.as_posix()


def test_photos_erased_in_keepsake_never_come_back(aws, monkeypatch):
    a = make_asset("A1", "IMG_1.HEIC", days_ago(400))
    r = make_asset("R1", "IMG_R.HEIC", days_ago(5))
    cloud = FakeCloud([a, r])
    run(aws, cloud, monkeypatch)
    # erased from Recently Deleted (purge.py marks the ledger), and its archived copy is gone
    rows = ledger.load(HH, ACC)
    boto3.client("s3").delete_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{rows['A1']['files']['original']['key']}")
    for aid in ("A1", "R1"):
        rows[aid]["erased_at"] = 1
    ledger.save(HH, ACC, [rows["A1"], rows["R1"]])
    cloud.downloads.clear()
    code, st, made = run(aws, cloud, monkeypatch, PREVIEWS_DONE="0")
    assert code == 0 and cloud.downloads == [] and made == []  # not re-archived or re-previewed
    assert st.fields["ledger"]["assets"] == 0
    assert cloud.deleted == []  # "Free up iCloud space" is off: left in iCloud
    run(aws, cloud, monkeypatch, DELETE_FROM_ICLOUD="true")
    assert sorted(cloud.deleted) == ["A1", "R1"]  # on: removed from iCloud too, recent or not


def holder(rel):
    """(asset ID, size) of an archived original (Deep Archive can't be read back in the test, so its metadata)."""
    h = boto3.client("s3").head_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{rel}")
    return h["Metadata"].get("icloud-asset"), h["ContentLength"]


def test_photos_with_the_same_name_never_share_a_file(aws, monkeypatch):
    d = days_ago(800)
    month = d.strftime("%Y/%m")
    # three different photos called IMG_7.HEIC in one month, plus a video whose name is a Live Photo video's name
    same = [make_asset(f"S{i}", "IMG_7.HEIC", d + timedelta(minutes=i), size=100 + i) for i in range(3)]
    live = make_asset("L1", "IMG_8.JPG", d, "live", 200, live=50)            # its video: IMG_8.MOV
    video = make_asset("V1", "IMG_8.MOV", d + timedelta(hours=1), "video", 300)
    cloud = FakeCloud([*same, live, video])
    code, _st, _ = run(aws, cloud, monkeypatch)
    assert code == 0
    rows = ledger.load(HH, ACC)
    keys = [f["key"] for r in rows.values() for f in r["files"].values()]
    assert len(keys) == len(set(keys)) == 6  # every file has its own name
    for aid in ("S0", "S1", "S2", "V1"):
        f = rows[aid]["files"]["original"]
        assert holder(f["key"]) == (aid, f["size"])  # and holds its own photo
    assert holder(rows["L1"]["files"]["live"]["key"]) == ("L1", 50)
    assert f"{month}/IMG_7.HEIC" in keys  # the first keeps the plain name


def test_names_shared_by_mistake_are_repaired(aws, monkeypatch):
    """Ledgers written before the fix: two assets recorded with the same name."""
    d = days_ago(800)
    month = d.strftime("%Y/%m")
    a = make_asset("A1", "IMG_9.HEIC", d, size=111)
    b = make_asset("B1", "IMG_9.HEIC", d + timedelta(minutes=1), size=222)
    r1 = make_asset("R1", "IMG_5.HEIC", days_ago(10), size=10)   # recent: previews only
    r2 = make_asset("R2", "IMG_5.HEIC", days_ago(9), size=20)
    rel, rrel = f"{month}/IMG_9.HEIC", f"{days_ago(10).strftime('%Y/%m')}/IMG_5.HEIC"
    # B's file was the one uploaded last, so it's what's in the archive
    boto3.client("s3").put_object(Bucket=BUCKET, Key=f"{PREFIX}/photos/{rel}", Body=content("B1", "original", 222),
                                  Metadata={"icloud-asset": "B1"})
    now = int(time.time())
    ledger.save(HH, ACC, [
        {"sk": "A1", "files": {"original": {"key": rel, "size": 111}}, "paths": {"original": rel}, "archived_at": now, "previews_version": 2},
        {"sk": "B1", "files": {"original": {"key": rel, "size": 222}}, "paths": {"original": rel}, "archived_at": now, "previews_version": 2},
        {"sk": "R1", "paths": {"original": rrel}, "recent_at": now, "previews_version": 2},
        {"sk": "R2", "paths": {"original": rrel}, "recent_at": now, "previews_version": 2},
    ])
    cloud = FakeCloud([a, b, r1, r2])
    code, _st, made = run(aws, cloud, monkeypatch, DELETE_FROM_ICLOUD="true")
    assert code == 0
    rows = ledger.load(HH, ACC)
    assert rows["B1"]["files"]["original"]["key"] == rel                    # B keeps the name: its photo is there
    assert rows["A1"]["files"]["original"]["key"] != rel                    # A was archived again under its own
    assert holder(rows["A1"]["files"]["original"]["key"]) == ("A1", 111)
    assert holder(rel) == ("B1", 222)
    assert rows["R1"]["paths"]["original"] != rows["R2"]["paths"]["original"]
    redone = {g[0] for g, _recent in made}
    assert {rows[x]["paths"]["original"] for x in ("A1", "B1", "R1", "R2")} <= redone  # all get fresh previews
    # and only then may they leave iCloud: both old ones did, neither recent one
    assert sorted(cloud.deleted) == ["A1", "B1"]


def test_downloaded_files_carry_the_date_they_were_taken(aws, monkeypatch):
    """make_previews files each photo by its file's date, so a download must keep iCloud's, not today's."""
    old = make_asset("A3", "IMG_3.HEIC", days_ago(900), size=500)
    dates = []

    def look(self, staging, groups, recent):
        dates.extend((staging / f).stat().st_mtime for g in groups for f in g["files"])
    monkeypatch.setattr(archive.Run, "previews", look)
    cfg = config(aws)
    assert archive.archive(cfg, FakeState(), archive.Store(cfg), lambda *a: FakeCloud([old]), ledger) == 0
    assert dates and all(abs(d - old.created.timestamp()) < 1 for d in dates)


def test_photos_that_wont_open_fail_safely_with_apples_reason(aws, monkeypatch):
    err = icloud.PhotosUnavailable("Apple is still preparing this iCloud Photos library")
    code, st, _ = run(aws, FakeCloud([make_asset("A1", "IMG_1.HEIC", days_ago(400))], photos_error=err), monkeypatch)
    assert code == 3 and st.runs[-1]["state"] == "failed"
    assert "still preparing" in st.runs[-1]["message"]


def test_photos_wanting_a_new_sign_in_means_reconnect(aws, monkeypatch):
    code, st, _ = run(aws, FakeCloud([make_asset("A1", "IMG_1.HEIC", days_ago(400))], photos_error=icloud.AuthNeeded("again")), monkeypatch)
    assert code == 2 and st.fields.get("status") == "needs_reconnect"
