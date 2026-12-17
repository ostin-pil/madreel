"""The trail of one cut or video, from its build to its reactions."""

import json
import os
import subprocess

import pytest

from madreel import journal, ledger, manifest, media, metrics, reactions, trail
from test_cli import run
from test_desk import running  # noqa: F401  (the fixture)


def git(repo, *args, when="2026-12-10T09:00:00+00:00"):
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    return subprocess.run(["git", "-C", repo.root, "-c", "user.name=t", "-c", "user.email=t@example.com"]
                          + list(args), capture_output=True, text=True, check=True, env=env).stdout.strip()


@pytest.fixture
def story(repo):
    """One capture, two versions of its cut, two posts, numbers and reactions."""
    git(repo, "init", "-q")
    git(repo, "commit", "-q", "--allow-empty", "-m", "the lamp flickers")
    commit = git(repo, "rev-parse", "HEAD")
    take = repo.path("marketing", "captures", "showcase-1.avi")
    cuts = repo.path("marketing", "cuts")
    old = os.path.join(cuts, ".history", "pov-01", "v1")
    for folder in (os.path.dirname(take), old):
        os.makedirs(folder)
    build = {"commit": commit, "dirty": True}
    open(take, "wb").write(b"x")
    media.write_sidecar(take, {"kind": "capture", "run": "showcase", "sha256": "f" * 64,
                               "captured": "2026-12-11T10:00:00", "build": build})
    for folder, version, made in ((old, 1, "2026-12-12T10:00:00+00:00"),
                                  (cuts, 2, "2026-12-14T10:00:00+00:00")):
        path = os.path.join(folder, "pov-01-vertical.mp4")
        open(path, "wb").write(b"x")
        media.write_sidecar(path, {
            "kind": "cut", "name": "pov-01", "version": version, "shape": "vertical",
            "hook": "h%d" % version, "made": made, "by": "cli",
            "source": {"file": "marketing/captures/showcase-1.avi", "sha256": "f" * 64,
                       "run": "showcase", "build": build}})
    data = manifest.load(repo.manifest)
    ledger.save(manifest.path(data, "ledger", repo.root), [
        {"id": "pov-01-tiktok", "posted": "2026-12-13", "platform": "tiktok", "shape": "vertical",
         "hook": "h1", "utm_content": "bio", "cut": {"name": "pov-01", "version": 1}},
        {"id": "pov-01-youtube-shorts", "posted": "2026-12-14", "platform": "youtube-shorts",
         "shape": "vertical", "hook": "h2", "utm_content": "pov-01-youtube-shorts",
         "cut": {"name": "pov-01", "version": 2}},
        {"id": "other", "posted": "2026-12-13", "platform": "tiktok", "shape": "vertical",
         "hook": "x", "utm_content": "bio", "cut": {"name": "other-02", "version": 1}}])
    metrics.append(manifest.path(data, "metrics", repo.root), [
        metrics.snapshot("manual", video="pov-01-tiktok", views=1000, fetched="2026-12-15T09:00:00+00:00"),
        metrics.snapshot("manual", video="pov-01-tiktok", views=1800, likes=4,
                         retention=[[0, 1]], fetched="2026-12-17T09:00:00+00:00"),
        metrics.snapshot("manual", video="other", views=7, fetched="2026-12-17T09:30:00+00:00"),
        metrics.snapshot("steam-utm", utm_content="bio", wishlists=9, fetched="2026-12-17T10:00:00+00:00")])
    words = [("1", "pov-01-tiktok", "2026-12-16T12:00:00+00:00", "which\x1b[31m version?"),
             ("2", "pov-01-tiktok", "2026-12-16T12:05:00+00:00", "B \U0001f4fa"),
             ("3", "other", "2026-12-16T12:00:00+00:00", "not this one")]
    reactions._save(data, repo.root, "fake", [
        {"id": i, "video": v, "at": at, "text": t, "source": "fake", "fetched": at, "first_seen": at}
        for i, v, at, t in words])
    return data


def kinds(made):
    return [s["kind"] for s in made["steps"]]


def test_a_cuts_trail_runs_from_its_build_to_what_people_said(repo, story):
    made = trail.build(story, repo.root, "pov-01")
    assert made["kind"] == "cut" and made["hook"] == "h2" and len(made["videos"]) == 2
    assert kinds(made) == ["build", "capture", "cut", "post", "cut", "post", "numbers",
                           "reactions", "numbers", "numbers"]
    build, capture, v1 = made["steps"][:3]
    assert build["subject"] == "the lamp flickers" and "not committed" in build["note"]
    assert capture["title"] == "captured showcase-1.avi" and "missing" not in capture
    assert v1["title"] == "cut pov-01 v1 (vertical)" and v1["hook"] == "h1"
    # Posted the day v2 was cut, with a date and no time: it still comes after it.
    assert made["steps"][5]["title"] == "posted pov-01-youtube-shorts to youtube-shorts"
    assert made["steps"][5]["day_only"] is True
    second = made["steps"][8]
    assert second["values"] == {"views": 1800, "likes": 4} and second["change"] == {"views": 800}
    shared = made["steps"][9]
    assert "shared by other, pov-01-tiktok" in shared["title"] and "video" not in shared
    assert [i["id"] for i in made["steps"][7]["items"]] == ["1", "2"]


def test_a_videos_trail_holds_only_the_version_it_posted(repo, story):
    made = trail.build(story, repo.root, "pov-01-tiktok")
    assert made["kind"] == "video" and made["cut"] == "pov-01"
    assert [s["version"] for s in made["steps"] if s["kind"] == "cut"] == [1]
    assert [s["video"] for s in made["steps"] if s["kind"] == "post"] == ["pov-01-tiktok"]


def test_a_post_whose_files_are_elsewhere_still_has_a_trail(repo):
    data = manifest.load(repo.manifest)
    ledger.save(manifest.path(data, "ledger", repo.root), [
        {"id": "x-tiktok", "posted": "2026-12-13", "platform": "tiktok", "shape": "vertical",
         "hook": "h", "utm_content": "x-tiktok", "build": {"commit": "c" * 40},
         "cut": {"name": "x", "run": "showcase"}}])
    made = trail.build(data, repo.root, "x-tiktok")
    assert kinds(made) == ["build", "capture", "cut", "post"]
    assert made["steps"][1]["missing"] and made["steps"][2]["missing"]
    assert made["steps"][0]["at"] is None and "subject" not in made["steps"][0]
    assert "no time" in trail.render(made)
    assert trail.build(data, repo.root, "x")["kind"] == "cut"


def test_the_minute_comes_from_the_journal_when_recorded_that_day(repo, story):
    now = journal.now()
    records = ledger.load(manifest.path(story, "ledger", repo.root))
    records[0]["posted"] = now[:10]
    ledger.save(manifest.path(story, "ledger", repo.root), records)
    journal.append(story, repo.root, "post", record=records[0]["id"], posted=now[:10])
    post = [s for s in trail.build(story, repo.root, records[0]["id"])["steps"] if s["kind"] == "post"][0]
    assert post["at"][:16] >= now[:16] and "day_only" not in post


def test_a_cut_and_a_record_of_the_same_name_are_told_apart(repo, story):
    path = manifest.path(story, "ledger", repo.root)
    records = ledger.load(path)
    records.append(dict(records[0], id="pov-01", cut={"name": "elsewhere", "version": 1}))
    ledger.save(path, records)
    assert trail.build(story, repo.root, "pov-01")["kind"] == "cut"
    assert trail.build(story, repo.root, "pov-01", kind="video")["cut"] == "elsewhere"


def test_the_command_prints_the_trail_and_nothing_that_steers_the_terminal(repo, story):
    code, text = run(repo, "trail", "pov-01")
    assert code == 0, text
    assert "views 1,800 (+800)" in text and "the lamp flickers" in text
    assert "which [31m version?" in text and "\x1b" not in text
    code, text = run(repo, "trail", "pov-01-tiktok", "--json")
    assert json.loads(text)["kind"] == "video"
    code, text = run(repo, "trail", "nobody")
    assert code == 2 and "is called 'nobody'" in text
    code, text = run(repo, "trail", "../../x", "--as", "cut")
    assert code == 2
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [track]")
    code, text = run(repo, "trail", "pov-01")
    assert code == 2 and "does not allow 'report'" in text


def test_a_commit_that_is_not_one_never_reaches_git(repo, monkeypatch):
    def never(*args, **kwargs):
        raise AssertionError(args)
    monkeypatch.setattr(subprocess, "run", never)
    assert trail._commit(repo.root, "--output=somewhere") == (None, None)


def test_the_desk_serves_the_trail(repo, story, running):
    r = running()
    status, made = r.json("GET", "/api/trail?id=pov-01&as=cut")
    assert status == 200 and kinds(made)[0] == "build"
    status, out = r.json("GET", "/api/trail?id=nobody")
    assert status == 400 and "nobody" in out["error"]
    status, _ = r.json("GET", "/api/trail?id=pov-01&as=other")
    assert status == 400
