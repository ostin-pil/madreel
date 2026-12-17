"""Cut versions, the journal and the history built from them."""

import json
import os
import subprocess
import time

import pytest

from conftest import make_capture, needs_ffmpeg
from madreel import actions, cut, history, jobs, journal, ledger, manifest, media, metrics, versions
from test_desk import running  # noqa: F401  (the fixture)
from test_jobs import wait_for


def fake_ffmpeg(tag=b"take"):
    """A runner that writes a small file where ffmpeg would write the cut."""
    calls = []

    def runner(argv, **kwargs):
        calls.append(argv)
        with open(argv[-1], "wb") as handle:
            handle.write(tag + b" " + str(len(calls)).encode())
        return subprocess.CompletedProcess(argv, 0, "", "")

    runner.calls = calls
    return runner


def failing_ffmpeg(argv, **kwargs):
    with open(argv[-1], "wb") as handle:
        handle.write(b"half")
    return subprocess.CompletedProcess(argv, 1, "", "boom")


@pytest.fixture
def source(repo):
    if not media.TOOLS:  # pragma: no cover
        pytest.skip()
    return make_capture(repo.path("marketing", "captures", "c.avi"), seconds=3)


def cuts_dir(repo):
    return repo.path("marketing", "cuts")


def events(repo, kind=None):
    data = manifest.load(repo.manifest)
    return [e for e in journal.load(journal.location(data, repo.root))
            if kind is None or e["kind"] == kind]


@needs_ffmpeg
def test_cutting_again_makes_the_next_version_and_keeps_the_last(repo, source):
    data = manifest.load(repo.manifest)
    first = cut.cut(data, repo.root, source, "pov-01", hook="a", runner=fake_ffmpeg(b"one"))
    assert [s["version"] for _, s, _ in first] == [1, 1]
    actions.post(data, repo.manifest, repo.root, first[0][0], "tiktok", url=None)
    second = cut.cut(data, repo.root, source, "pov-01", hook="b", runner=fake_ffmpeg(b"two"))
    assert [s["version"] for _, s, _ in second] == [2, 2]

    current = os.path.join(cuts_dir(repo), "pov-01-vertical.mp4")
    assert open(current, "rb").read().startswith(b"two")
    old = os.path.join(cuts_dir(repo), ".history", "pov-01", "v1", "pov-01-vertical.mp4")
    assert open(old, "rb").read().startswith(b"one")
    assert media.read_sidecar(old)["hook"] == "a"

    # The record posted from v1 still points at a file that exists and matches.
    record = ledger.load(manifest.path(data, "ledger", repo.root))[0]
    assert record["cut"]["version"] == 1 and record["cut"]["sha256"] == media.sha256(old)

    found = versions.versions(cuts_dir(repo), "pov-01")
    assert [(v["version"], v["current"]) for v in found] == [(1, False), (2, True)]
    assert [e["version"] for e in events(repo, "cut")] == [1, 2]
    assert not [f for f in os.listdir(cuts_dir(repo)) if f.endswith(".partial.mp4")]


@needs_ffmpeg
def test_a_failed_recut_leaves_the_current_version_alone(repo, source):
    data = manifest.load(repo.manifest)
    cut.cut(data, repo.root, source, "pov-01", hook="a", runner=fake_ffmpeg(b"one"))
    current = os.path.join(cuts_dir(repo), "pov-01-horizontal.mp4")
    before = media.sha256(current)
    with pytest.raises(cut.CutError):
        cut.cut(data, repo.root, source, "pov-01", hook="b", runner=failing_ffmpeg)
    assert media.sha256(current) == before
    assert media.read_sidecar(current)["version"] == 1
    assert not os.path.exists(os.path.join(cuts_dir(repo), ".history"))
    assert not [f for f in os.listdir(cuts_dir(repo)) if f.startswith(".")]
    assert len(events(repo, "cut")) == 1


@needs_ffmpeg
def test_a_cancelled_recut_after_one_shape_leaves_both_current_shapes(repo, source):
    data = manifest.load(repo.manifest)
    cut.cut(data, repo.root, source, "pov-01", hook="a", runner=fake_ffmpeg(b"one"))
    made = fake_ffmpeg(b"two")

    def cancel_on_second(argv, **kwargs):
        if made.calls:
            raise jobs.Cancelled()
        return made(argv, **kwargs)

    with pytest.raises(jobs.Cancelled):
        cut.cut(data, repo.root, source, "pov-01", hook="b", runner=cancel_on_second)
    for shape in ("vertical", "horizontal"):
        path = os.path.join(cuts_dir(repo), "pov-01-%s.mp4" % shape)
        assert open(path, "rb").read().startswith(b"one")
    assert sorted(os.listdir(cuts_dir(repo))) == [
        "pov-01-horizontal.json", "pov-01-horizontal.mp4", "pov-01-vertical.json",
        "pov-01-vertical.mp4"]


@needs_ffmpeg
def test_a_cut_from_before_versions_counts_as_version_1(repo, source):
    data = manifest.load(repo.manifest)
    cut.cut(data, repo.root, source, "old", hook="a", shapes=("vertical",),
            runner=fake_ffmpeg(b"one"))
    path = os.path.join(cuts_dir(repo), "old-vertical.mp4")
    side = media.read_sidecar(path)
    del side["version"]
    media.write_sidecar(path, side)
    made = cut.cut(data, repo.root, source, "old", hook="a", shapes=("vertical",),
                   runner=fake_ffmpeg(b"two"))
    assert made[0][1]["version"] == 2
    assert os.path.isfile(os.path.join(cuts_dir(repo), ".history", "old", "v1", "old-vertical.mp4"))


@needs_ffmpeg
def test_a_cut_records_what_made_it(repo, source):
    repo.write("caps.txt", "0 1.5 first\n1 2 second\n")
    data = manifest.load(repo.manifest)
    side = cut.cut(data, repo.root, source, "pov-01", hook="a", shapes=("vertical",),
                   caption_file=repo.path("caps.txt"), focus=0.3,
                   runner=fake_ffmpeg())[0][1]
    assert side["cues"] == [[0.0, 1.5, "first"], [1.0, 2.0, "second"]]
    assert side["made"] and side["madreel"] and side["by"] == "cli"
    assert side["focus"] == 0.3 and side["sound_start"] == 0.0
    event = events(repo, "cut")[0]
    assert event["files"][0]["sha256"] == side["sha256"]
    assert event["source"]["file"] == "marketing/captures/c.avi"


@needs_ffmpeg
def test_posts_and_numbers_are_journaled(repo, source):
    data = manifest.load(repo.manifest)
    out = cut.cut(data, repo.root, source, "pov-01", hook="a", runner=fake_ffmpeg())[0][0]
    actions.post(data, repo.manifest, repo.root, out, "tiktok")
    actions.manual(data, repo.manifest, repo.root, "pov-01-tiktok", views=10)
    post = events(repo, "post")[0]
    assert post["record"] == "pov-01-tiktok" and post["cut"]["version"] == 1
    numbers = events(repo, "numbers")[0]
    assert numbers["source"] == "manual" and numbers["videos"] == ["pov-01-tiktok"]


def test_an_unreadable_journal_line_is_kept_and_shown(repo):
    data = manifest.load(repo.manifest)
    journal.append(data, repo.root, "job", label="x", state="failed")
    with open(journal.location(data, repo.root), "a", encoding="utf-8") as handle:
        handle.write("{not json\n")
    rows = history.build(data, repo.root)
    assert {r["kind"] for r in rows} == {"job", "unreadable"}


def test_history_finds_what_came_before_the_journal(repo):
    data = manifest.load(repo.manifest)
    caps = repo.path("marketing", "captures")
    os.makedirs(caps)
    open(os.path.join(caps, "showcase-1.avi"), "wb").write(b"x")
    media.write_sidecar(os.path.join(caps, "showcase-1.avi"), {
        "kind": "capture", "run": "showcase", "captured": "2026-12-01T10:00:00",
        "sha256": "f" * 64, "build": {"commit": "c" * 40}})
    cuts = cuts_dir(repo)
    os.makedirs(cuts)
    open(os.path.join(cuts, "pov-01-vertical.mp4"), "wb").write(b"x")
    media.write_sidecar(os.path.join(cuts, "pov-01-vertical.mp4"), {
        "kind": "cut", "name": "pov-01", "shape": "vertical", "hook": "h",
        "source": {"run": "showcase", "build": {"commit": "c" * 40}}})
    # A cut from before versions has no time of its own; its file's time stands in.
    stamp = time.mktime((2026, 12, 2, 12, 0, 0, 0, 0, -1))
    os.utime(os.path.join(cuts, "pov-01-vertical.mp4"), (stamp, stamp))
    ledger.add(manifest.path(data, "ledger", repo.root), {
        "id": "pov-01-tiktok", "posted": "2026-12-03", "platform": "tiktok",
        "shape": "vertical", "hook": "h", "utm_content": "pov-01-tiktok",
        "cut": {"name": "pov-01"}})
    metrics.append(manifest.path(data, "metrics", repo.root), [
        metrics.snapshot("manual", video="pov-01-tiktok", views=5,
                         fetched="2026-12-04T09:00:00+00:00")])

    rows = history.build(data, repo.root)
    assert [r["kind"] for r in rows] == ["numbers", "post", "cut", "capture"]
    assert all(r["found"] for r in rows)
    assert rows[2]["title"] == "cut pov-01 v1 (vertical)"
    assert rows[0]["facets"]["cut"] == ["pov-01"] and rows[0]["facets"]["platform"] == ["tiktok"]
    assert rows[3]["facets"] == {"run": "showcase", "build": "c" * 12}

    # Once the journal starts, a new read is its line, not a second found row.
    actions.manual(data, repo.manifest, repo.root, "pov-01-tiktok", views=9)
    rows = history.build(data, repo.root)
    numbers = [r for r in rows if r["kind"] == "numbers"]
    assert [r["found"] for r in numbers] == [False, True]


@needs_ffmpeg
def test_the_desk_lists_history_and_versions_and_serves_old_ones(repo, source, running):
    data = manifest.load(repo.manifest)
    cut.cut(data, repo.root, source, "pov-01", hook="a", runner=fake_ffmpeg(b"one"))
    cut.cut(data, repo.root, source, "pov-01", hook="b", focus=0.2, runner=fake_ffmpeg(b"two"))
    r = running()
    status, rows = r.json("GET", "/api/history")
    assert status == 200
    assert [x["title"] for x in rows if x["kind"] == "cut"] == [
        "cut pov-01 v2 (vertical, horizontal)", "cut pov-01 v1 (vertical, horizontal)"]
    status, found = r.json("GET", "/api/versions?name=pov-01")
    assert status == 200
    assert [(v["version"], v["current"]) for v in found] == [(2, True), (1, False)]
    assert found[0]["settings"]["focus"] == 0.2 and found[1]["settings"]["hook"] == "a"
    url = found[1]["shapes"]["vertical"]["url"]
    assert url == "/media/history/pov-01/v1/pov-01-vertical.mp4"
    res, raw = r.request("GET", url)
    assert res.status == 200 and raw.startswith(b"one")
    assert found[0]["shapes"]["vertical"]["url"] == "/media/pov-01-vertical.mp4"
    for bad in ("pov-01/v1/other-vertical.mp4", "pov-01/v1/../../videos.jsonl",
                "..%2F..%2Fvideos.jsonl", "pov-01/v1/pov-01-vertical.json"):
        res, _ = r.request("GET", "/media/history/" + bad)
        assert res.status == 404, bad
    status, cuts = r.json("GET", "/api/cuts")
    assert cuts[0]["versions"] == 2 and cuts[0]["shapes"]["vertical"]["version"] == 2
    status, body = r.json("GET", "/api/versions?name=nope")
    assert status == 400


def test_a_cancelled_desk_job_is_journaled(repo, running, tmp_path, monkeypatch):
    from test_jobs import FAKE_GODOT, godot_program
    import sys
    from madreel import config
    script = tmp_path / "fake_godot.py"
    script.write_text(FAKE_GODOT)
    config.set_tool("godot", godot_program(tmp_path, [sys.executable, str(script)]))
    monkeypatch.setenv("FAKE_GODOT_DELAY", "0.05")
    repo.write("project.godot", "config_version=5\n")
    r = running()
    r.json("POST", "/api/capture", {"run": "showcase"})
    assert wait_for(lambda: (r.json("GET", "/api/work")[1]["progress"] or 0) > 0, 30)
    r.json("POST", "/api/work/cancel")
    assert wait_for(lambda: events(repo, "job"), 30)
    job = events(repo, "job")[0]
    assert job["state"] == "cancelled" and job["by"] == "desk" and job["label"] == "capture showcase"
    assert not events(repo, "capture")
