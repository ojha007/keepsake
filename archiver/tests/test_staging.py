"""Batch planning and placeholder bookkeeping for big libraries (archiver/staging.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import staging  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def test_plan_groups_months_and_weighs_videos(tmp_path):
    st = str(tmp_path / "staging")
    lines = [f"{st}/2019/01/IMG_{i}.HEIC" for i in range(5)]
    lines += [f"{st}/2019/01/IMG_0_HEVC.MOV"]                   # Live Photo video (icloudpd's name): counts like a photo
    lines += [f"{st}/2019/02/IMG_9.HEIC", f"{st}/2019/03/CLIP.MOV"]  # a real video weighs 25
    lines += [f"{st}/2020/12/IMG_X.HEIC", "INFO something else"]
    write(str(tmp_path / "plan.log"), "\n".join(lines) + "\n")
    batches = staging.plan(str(tmp_path / "plan.log"), st, 10, "", "2025-11-07")
    # Jan (6 units) + Feb (1) fit together; the video (25 units) is a batch of its own
    assert batches == [("2018-12-31", "2019-03-02", 7), ("2019-02-28", "2019-04-02", 1), ("2020-11-30", "2021-01-02", 1)]
    # windows are clamped to the archive range
    assert staging.plan(str(tmp_path / "plan.log"), st, 1000, "2019-01-15", "2020-12-10") == [("2019-01-15", "2020-12-10", 9)]
    write(str(tmp_path / "empty.log"), "nothing\n")
    assert staging.plan(str(tmp_path / "empty.log"), st, 10) == []


def test_live_photo_names():
    stems = {staging.stem("2024/04/IMG_0666.HEIC")}
    assert staging.units("2024/04/IMG_0666_HEVC.MOV", stems) == 1
    assert staging.units("2024/04/IMG_0666.MOV", stems) == 1
    assert staging.units("2024/04/IMG_0700.MOV", stems) == staging.VIDEO_UNITS
    assert staging.stem("2024/03/IMG_0659-adjusted.HEIC") == staging.stem("2024/03/IMG_0659.HEIC")


def test_placeholders_retire_and_real_files(tmp_path):
    st, lst, man = tmp_path / "staging", str(tmp_path / "ph.list"), str(tmp_path / "manifest.tsv")
    write(str(tmp_path / "archived.tsv"), "2000\t2019/01/A.HEIC\n3000\t2023/08/B.HEIC\n5\t../evil\n")
    assert staging.placeholders(str(tmp_path / "archived.tsv"), str(st), lst) == 2
    assert os.path.getsize(st / "2019/01/A.HEIC") == 2000 and not (tmp_path / "evil").exists()
    if staging.sparse_ok(str(tmp_path)):
        assert os.stat(st / "2019/01/A.HEIC").st_blocks == 0

    # a resumed upgrade only trusts months before the recorded point
    lst2 = str(tmp_path / "ph2.list")
    assert staging.placeholders(str(tmp_path / "archived.tsv"), str(tmp_path / "s2"), lst2, "2023-08-02") == 1

    write(str(st / "2019/01/NEW.HEIC"), "new data")                # downloaded this run
    assert staging.real_files(str(st), lst) == ["2019/01/NEW.HEIC"]
    assert staging.collect(str(st), lst, str(tmp_path / "batch")) == 1
    assert staging.real_files(str(st), lst) == []
    n, size = staging.retire(str(tmp_path / "batch"), str(st), lst, man)
    assert (n, size) == (1, 8) and os.path.getsize(st / "2019/01/NEW.HEIC") == 8
    assert staging.real_files(str(st), lst) == [] and open(man).read() == "2019/01/NEW.HEIC\t8\n"
