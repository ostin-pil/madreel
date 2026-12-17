"""Reaction sources: the plugin contract, what is kept and for how long, and
YouTube's comments."""

import datetime
import json
import os
import subprocess
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from madreel import actions, journal, ledger, manifest, reactions, secrets
from madreel.react import youtube_comments
from test_cli import run
from test_desk import running  # noqa: F401  (the fixture)

DAY = datetime.timedelta(days=1)
NOW = datetime.datetime(2026, 12, 17, 12, 0, tzinfo=datetime.timezone.utc)


class FakeSource(object):
    keep_days = 30

    def __init__(self, said=None):
        self.said = said or {}
        self.settings = None

    def wants(self, record):
        return record["platform"] == "tiktok"

    def read(self, record, settings):
        self.settings = settings
        found = self.said[record["id"]]
        if isinstance(found, Exception):
            raise found
        return found


class FakeEntry(object):
    def __init__(self, made):
        self.made = made

    def load(self):
        if isinstance(self.made, Exception):
            raise self.made
        return self.made


def said(ident, text="hm", at="2026-12-16T10:00:00Z", **more):
    return dict({"id": ident, "text": text, "at": at}, **more)


def record(ident, platform="tiktok", **more):
    return dict({"id": ident, "platform": platform, "posted": "2026-12-15", "shape": "vertical",
                 "hook": "h", "utm_content": ident, "cut": {"name": "pov-01", "version": 1}}, **more)


@pytest.fixture
def fake(repo, monkeypatch):
    """A repository whose manifest turns on one fake source, with two records."""
    repo.edit_manifest("  youtube-comments:\n    max_threads: 500", "  fake:\n    deep: 2")
    made = FakeSource()
    monkeypatch.setattr(reactions, "installed", lambda: {"fake": FakeEntry(made)})
    data = manifest.load(repo.manifest)
    ledger.save(manifest.path(data, "ledger", repo.root),
                [record("a"), record("b"), record("c", platform="instagram")])
    return made


def kept(repo, now=None):
    return reactions.load_all(manifest.load(repo.manifest), repo.root, now=now)


def test_madreels_own_source_is_registered_as_a_plugin():
    assert "youtube-comments" in reactions.installed()
    assert reactions.source("youtube-comments") is youtube_comments.source


def test_a_read_links_reactions_to_records_and_journals_no_words(repo, fake):
    fake.said = {"a": [said("1", "first"), said("2", "a secret opinion", likes=3)], "b": []}
    data = manifest.load(repo.manifest)
    out = actions.read_reactions(data, repo.manifest, repo.root)
    assert out == [{"source": "fake", "videos": ["a", "b"], "reactions": 2, "new": 2,
                    "notes": {}, "errors": {}, "error": None}]
    assert fake.settings == {"deep": 2}
    items = kept(repo)
    assert [(i["video"], i["source"], i["id"]) for i in items] == [("a", "fake", "1"), ("a", "fake", "2")]
    with open(journal.location(data, repo.root), encoding="utf-8") as handle:
        text = handle.read()
    assert '"kind": "reactions"' in text and "opinion" not in text


def test_a_read_replaces_so_a_deleted_comment_goes(repo, fake):
    data = manifest.load(repo.manifest)
    fake.said = {"a": [said("1"), said("2")], "b": [said("9")]}
    records = ledger.load(manifest.path(data, "ledger", repo.root))
    reactions.refresh(data, repo.root, "fake", records, now=NOW - DAY)
    fake.said = {"a": [said("2", "edited"), said("3")], "b": RuntimeError("down")}
    out = reactions.refresh(data, repo.root, "fake", records, now=NOW)
    assert out["new"] == 1 and out["errors"] == {"b": "down"} and out["videos"] == ["a"]
    items = {i["id"]: i for i in kept(repo, now=NOW)}
    assert set(items) == {"2", "3", "9"}  # b failed, so what was known of it stays
    assert items["2"]["text"] == "edited"
    assert items["2"]["first_seen"] < items["2"]["fetched"] == items["3"]["first_seen"]


def test_gone_drops_what_was_kept_and_says_why(repo, fake):
    data = manifest.load(repo.manifest)
    records = ledger.load(manifest.path(data, "ledger", repo.root))
    fake.said = {"a": [said("1")], "b": []}
    reactions.refresh(data, repo.root, "fake", records)
    fake.said = {"a": reactions.Gone("comments are off"), "b": []}
    out = reactions.refresh(data, repo.root, "fake", records)
    assert out["notes"] == {"a": "comments are off"} and kept(repo) == []


def test_a_reaction_past_its_last_day_is_deleted_from_the_file(repo, fake):
    data = manifest.load(repo.manifest)
    records = ledger.load(manifest.path(data, "ledger", repo.root))
    fake.said = {"a": [said("1", "old words")], "b": []}
    reactions.refresh(data, repo.root, "fake", records, now=NOW)
    path = repo.path("marketing", "reactions", "fake.jsonl")
    assert len(kept(repo, now=NOW + 29 * DAY)) == 1
    assert kept(repo, now=NOW + 30 * DAY) == []
    assert "old words" not in open(path, encoding="utf-8").read()


def test_git_never_sees_what_people_said(repo, fake):
    subprocess.run(["git", "init", "-q", repo.root], check=True)
    fake.said = {"a": [said("1")], "b": []}
    actions.read_reactions(manifest.load(repo.manifest), repo.manifest, repo.root)
    done = subprocess.run(["git", "-C", repo.root, "status", "--porcelain", "-uall"],
                          capture_output=True, text=True, check=True)
    assert "reactions/.gitignore" in done.stdout and "fake.jsonl" not in done.stdout


@pytest.mark.parametrize("item, wrong", [
    (said("1", author="someone"), "unknown field"),
    ({"id": "1", "at": "2026-12-16T10:00:00Z"}, "without text"),
    (said("1", at="yesterday"), "not a time"),
    (said("1", at="2026-12-16T10:00:00"), "without its offset"),
])
def test_a_source_that_breaks_the_contract_is_named(repo, fake, item, wrong):
    fake.said = {"a": [item], "b": []}
    out = actions.read_reactions(manifest.load(repo.manifest), repo.manifest, repo.root)[0]
    assert wrong in out["errors"]["a"] and out["videos"] == ["b"] and kept(repo) == []


def test_a_source_that_is_missing_or_broken_stops_only_itself(repo, fake, monkeypatch):
    fake.said = {"a": [said("1")], "b": []}
    repo.edit_manifest("  fake:\n", "  nowhere:\n  broken:\n  empty:\n  fake:\n")
    monkeypatch.setattr(reactions, "installed", lambda: {
        "fake": FakeEntry(fake), "broken": FakeEntry(ImportError("no module")),
        "empty": FakeEntry(object())})
    out = {r["source"]: r for r in actions.read_reactions(
        manifest.load(repo.manifest), repo.manifest, repo.root)}
    assert "not installed" in out["nowhere"]["error"] and "no module" in out["broken"]["error"]
    assert "has no wants()" in out["empty"]["error"]
    assert out["fake"]["reactions"] == 1
    code, text = run(repo, "track", "reactions")
    assert code == 1 and "fake: 1 reaction(s) on 2 video(s), 0 new" in text


def test_reading_needs_track_and_a_source(repo):
    data = manifest.load(repo.manifest)
    with pytest.raises(reactions.ReactionError, match="does not turn on 'other'"):
        actions.read_reactions(data, repo.manifest, repo.root, only="other")
    data.pop("reactions")
    with pytest.raises(reactions.ReactionError, match="turns on no reaction source"):
        actions.read_reactions(data, repo.manifest, repo.root)
    data["allow"] = ["report"]
    with pytest.raises(manifest.ManifestError, match="does not allow 'track'"):
        actions.read_reactions(data, repo.manifest, repo.root)


@pytest.mark.parametrize("where", ["marketing", ".", "marketing/cuts", "marketing/videos.jsonl"])
def test_the_reactions_folder_holds_nothing_else(where):
    problems = manifest.check({"allow": ["track"], "paths": {"reactions": where}})
    assert any("a folder of its own" in p for p in problems)


def test_the_manifests_reactions_block_is_checked():
    assert manifest.check({"allow": ["track"], "reactions": {"youtube-comments": None}}) == []
    assert manifest.check({"allow": ["track"], "reactions": ["youtube-comments"]})
    assert manifest.check({"allow": ["track"], "reactions": {"../x": {}}})
    assert manifest.check({"allow": ["track"], "reactions": {"x": 3}})


# --- YouTube ---------------------------------------------------------------------
# Built from the documented shape of commentThreads.list and comments.list; no
# real answer has been recorded, because that needs the owner's key.

VIDEO = "AAAAAAAAAAA"


def comment(ident, text, author="viewer", **more):
    return {"id": ident, "snippet": dict({
        "channelId": "the-channel", "videoId": VIDEO, "textDisplay": text, "likeCount": 2,
        "authorDisplayName": "@" + author, "authorChannelId": {"value": author},
        "authorProfileImageUrl": "https://example.com/face.jpg",
        "publishedAt": "2026-12-16T10:00:00Z"}, **more)}


def thread(top, replies=(), total=None):
    out = {"id": top["id"], "snippet": {"topLevelComment": top,
                                        "totalReplyCount": len(replies) if total is None else total}}
    if replies:
        out["replies"] = {"comments": list(replies)}
    return out


class FakeYouTube(object):
    def __init__(self, pages, answers=()):
        self.pages, self.answers, self.calls = list(pages), list(answers), []

    def __call__(self, method, url, headers=None, body=None):
        split = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(split.query).items()}
        name = split.path.rsplit("/", 1)[-1]
        self.calls.append((name, query, headers))
        items = self.pages if name == "commentThreads" else self.answers
        at = int(query.get("pageToken", 0))
        out = {"items": items[at]}
        if at + 1 < len(items):
            out["nextPageToken"] = str(at + 1)
        return 200, out


@pytest.fixture
def key(store):
    store.values["youtube-api-key"] = "a-key-nobody-should-see"
    return store


SHORT = {"id": "a-shorts", "platform": "youtube-shorts", "platform_id": VIDEO}


def test_youtube_reads_every_page_and_every_reply_and_drops_names(key):
    google = FakeYouTube(
        [[thread(comment("t1", "which version?"), [comment("t1.1", "B", author="the-channel")])],
         [thread(comment("t2", "big one"), [comment("t2.1", "x")], total=3)]],
        answers=[[comment("t2.1", "x"), comment("t2.2", "y")], [comment("t2.3", "z")]])
    source = youtube_comments.YouTubeComments(transport=google)
    got = source.read(SHORT, {})
    assert [(i["id"], i["parent"]) for i in got] == [
        ("t1", None), ("t1.1", "t1"), ("t2", None), ("t2.1", "t2"), ("t2.2", "t2"), ("t2.3", "t2")]
    assert got[1]["own"] is True and got[0]["own"] is None and got[2]["replies"] == 3
    assert got[0]["url"] == "https://www.youtube.com/watch?v=AAAAAAAAAAA&lc=t1"
    assert "viewer" not in json.dumps(got) and "face" not in json.dumps(got)
    assert [c[0] for c in google.calls] == ["commentThreads", "commentThreads", "comments", "comments"]
    assert all(c[2]["X-Goog-Api-Key"] == "a-key-nobody-should-see" for c in google.calls)
    assert not any("key" in c[1] for c in google.calls)  # it never travels in an address
    assert google.calls[0][1]["textFormat"] == "plainText"
    for item in got:
        assert set(item) <= set(reactions.FIELDS)


def test_youtube_stops_at_max_threads(key):
    google = FakeYouTube([[thread(comment("t%d" % i, "x"))] for i in range(5)])
    got = youtube_comments.YouTubeComments(transport=google).read(SHORT, {"max_threads": 2})
    assert len(got) == 2 and [c[1]["maxResults"] for c in google.calls] == ["2", "1"]


def test_youtube_wants_only_its_own_videos_with_an_id():
    source = youtube_comments.source
    assert source.wants(SHORT) and not source.wants(dict(SHORT, platform="tiktok"))
    assert not source.wants(dict(SHORT, platform_id=None))


def refusal(status, reason, message="no"):
    return lambda *a: (status, {"error": {"message": message, "errors": [{"reason": reason}]}})


def test_youtube_errors(key):
    source = youtube_comments.YouTubeComments(refusal(403, "commentsDisabled"))
    with pytest.raises(reactions.Gone, match="turned off"):
        source.read(SHORT, {})
    source = youtube_comments.YouTubeComments(refusal(404, "videoNotFound"))
    with pytest.raises(reactions.Gone, match="no public video"):
        source.read(SHORT, {})
    source = youtube_comments.YouTubeComments(
        refusal(403, "quotaExceeded", "quota for a-key-nobody-should-see is gone"))
    with pytest.raises(Exception) as caught:
        source.read(SHORT, {})
    assert "HTTP 403" in str(caught.value) and "nobody" not in str(caught.value)


def test_without_a_key_the_source_says_how_to_set_one(repo, store):
    data = manifest.load(repo.manifest)
    ledger.save(manifest.path(data, "ledger", repo.root),
                [record("a", platform="youtube-shorts", platform_id=VIDEO)])
    out = actions.read_reactions(data, repo.manifest, repo.root)[0]
    assert "madreel secret set youtube-api-key" in out["error"]
    assert journal.load(journal.location(data, repo.root)) == []


# --- the desk --------------------------------------------------------------------

def test_the_desk_reads_reactions_in_the_background(repo, fake, running):
    fake.said = {"a": [said("1")], "b": reactions.Gone("comments are off")}
    r = running()
    status, job = r.json("POST", "/api/reactions")
    assert status == 200 and job["state"] == "running"
    for _ in range(50):
        _, job = r.json("GET", "/api/reactions")
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job["state"] == "done" and job["sources"][0]["notes"] == {"b": "comments are off"}
    _, rows = r.json("GET", "/api/history")
    assert rows[0]["title"] == "read fake for 2 video(s)" and rows[0]["by"] == "desk"
    _, setup = r.json("GET", "/api/setup")
    assert {"name": "fake", "on": True, "installed": True} in setup["reactions"]
    res, _ = r.request("POST", "/api/reactions", token=False)
    assert res.status == 403
