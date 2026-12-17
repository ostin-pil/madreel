"""Digests: what stays when the comments go."""

import datetime
import json

import pytest

from madreel import digest, journal, ledger, manifest, reactions, trail
from madreel.react import youtube_comments
from test_cli import run
from test_desk import running  # noqa: F401  (the fixture)
from test_reactions import FakeEntry, FakeSource, record, said

NOW = datetime.datetime(2026, 12, 17, 12, 0, tzinfo=datetime.timezone.utc)
LONG = "this looks exactly like the old lighthouse game my brother played every summer"


@pytest.fixture
def kept(repo, monkeypatch):
    """A video with four comments read: one is the channel's own answer."""
    repo.edit_manifest("  youtube-comments:\n    max_threads: 500", "  fake:")
    made = FakeSource({"a": [said("1", LONG), said("2", "when is it out on switch?"),
                             said("3", "wishlisted"), said("4", "soon!", parent="2", own=True)]})
    monkeypatch.setattr(reactions, "installed", lambda: {
        "fake": FakeEntry(made), "youtube-comments": FakeEntry(youtube_comments.source)})
    data = manifest.load(repo.manifest)
    ledger.save(manifest.path(data, "ledger", repo.root), [record("a"), record("b")])
    reactions.refresh(data, repo.root, "fake", ledger.load(manifest.path(data, "ledger", repo.root)))
    return data


def good(**more):
    made = {
        "made_by": "Claude Code session, a test",
        "summary": "Warm, with one comparison to an older game and a question about consoles.",
        "languages": ["en"],
        "sentiment": {"game": {"positive": 2, "mixed": 0, "negative": 0}},
        "references": [{"name": "an old lighthouse game", "kind": "actual", "what": "game",
                        "tone": "praise", "count": 1}],
        "intent": {"wishlisted": 1, "will_buy": 0, "will_not": 0, "reasons_not": []},
        "questions": [{"theme": "a console release", "count": 1}],
        "moments": [{"second": None, "theme": "the opening", "count": 1}],
        "hook": {"repeated": 0, "answered": 1, "argued": 0},
    }
    made.update(more)
    return made


def test_a_brief_holds_the_rules_the_shape_and_the_comments(repo, kept):
    text = digest.brief(kept, repo.root, "a")
    assert "madreel digest add a <file.json>" in text and '"references"' in text
    assert LONG in text and "[own] soon!" in text and "    - " in text
    assert "no age" in text


def test_a_digest_is_kept_out_of_git_and_counted_without_the_channel(repo, kept):
    made = digest.add(kept, repo.manifest, repo.root, "a", good(), now=NOW)
    assert made["rests_on"] == {"sources": ["fake"], "comments": 3,
                                "from": "2026-12-16T10:00:00Z", "to": "2026-12-16T10:00:00Z"}
    assert made["label"] == digest.LABEL and "keep_until" not in made
    assert digest.latest(kept, repo.root, "a")["summary"].startswith("Warm")
    ignore = open(repo.path("marketing", "reactions", "digests", ".gitignore"), encoding="utf-8").read()
    assert "/*.jsonl" in ignore
    assert [e["kind"] for e in journal.load(journal.location(kept, repo.root))][-1] == "digest"


@pytest.mark.parametrize("change, wrong", [
    ({"summary": "someone said " + LONG}, "quotes 1 comment"),
    ({"intent": {"wishlisted": 4}}, "more than the 3 comment(s) read"),
    ({"age_group": "teens"}, "no place for"),
    ({"references": [{"name": "x", "kind": "imagined", "what": "game", "tone": "praise", "count": 1}]},
     "kind must be one of"),
    ({"sentiment": {"music": {"positive": 1}}}, "no place for"),
    ({"languages": ["English"]}, "codes such as en"),
    ({"moments": [{"second": "early", "theme": "x", "count": 1}]}, "number of seconds"),
    ({"questions": "lots"}, "must be a list"),
    ({"made_by": ""}, "made_by must be text"),
])
def test_a_digest_that_quotes_or_overstates_is_refused(repo, kept, change, wrong):
    with pytest.raises(digest.DigestError, match=wrong.replace("(", r"\(").replace(")", r"\)")):
        digest.add(kept, repo.manifest, repo.root, "a", good(**change))
    assert digest.load(kept, repo.root) == []


def test_youtube_comments_wait_for_youtubes_yes(repo, kept):
    data = dict(kept, reactions={"youtube-comments": {}})
    reactions._save(data, repo.root, "youtube-comments", [
        {"id": "y1", "video": "b", "at": "2026-12-16T10:00:00+00:00", "text": "nice",
         "source": "youtube-comments", "fetched": "2026-12-16T10:00:00+00:00",
         "first_seen": "2026-12-16T10:00:00+00:00"}])
    with pytest.raises(digest.DigestError, match="accepted_for_derived_metrics"):
        digest.brief(data, repo.root, "b")
    with pytest.raises(digest.DigestError, match="accepted_for_derived_metrics"):
        digest.add(data, repo.manifest, repo.root, "b", good())
    data["reactions"] = {"youtube-comments": {"accepted_for_derived_metrics": True}}
    assert "nice" in digest.brief(data, repo.root, "b")
    made = digest.add(data, repo.manifest, repo.root, "b", good(
        sentiment={}, references=[], intent={}, questions=[], moments=[], hook={}), now=NOW)
    assert made["keep_until"].startswith("2029-12-16")
    assert digest.load(data, repo.root, now=NOW + datetime.timedelta(days=1096)) == []


def test_nothing_read_means_nothing_to_digest(repo, kept):
    with pytest.raises(digest.DigestError, match="read its reactions first"):
        digest.brief(kept, repo.root, "b")
    with pytest.raises(ledger.LedgerError):
        digest.brief(kept, repo.root, "nobody")


def test_the_trail_shows_a_labelled_digest(repo, kept):
    digest.add(kept, repo.manifest, repo.root, "a", good())
    made = trail.build(kept, repo.root, "a")
    step = made["steps"][-1]
    assert step["kind"] == "digest" and step["digest"]["references"][0]["tone"] == "praise"
    text = trail.render(made)
    assert digest.LABEL in text and "an old lighthouse game (actual game), praise, 1" in text


def test_the_command_line_round_trip(repo, kept, tmp_path):
    code, text = run(repo, "digest", "brief", "a")
    assert code == 0 and "Write a digest" in text
    path = tmp_path / "d.json"
    path.write_text(json.dumps(good()), encoding="utf-8")
    code, text = run(repo, "digest", "add", "a", str(path))
    assert code == 0 and "from 3 comment(s), until no set day" in text, text
    code, text = run(repo, "digest", "show", "a")
    assert "This is madreel's own reading" in text and "question     a console release, 1" in text
    path.write_text("{not json", encoding="utf-8")
    code, text = run(repo, "digest", "add", "a", str(path))
    assert code == 2 and "as JSON" in text


def test_the_report_names_its_own_figure(repo, running):
    from madreel import report
    assert report.LABEL in report.render([], "hook", {}, {})
    r = running()
    _, rep = r.json("GET", "/api/report")
    assert "madreel's own figure" in rep["label"]


def test_the_manifest_checks_the_acceptance_flag():
    base = {"allow": ["track"]}
    assert manifest.check(dict(base, reactions={"youtube-comments": {"accepted_for_derived_metrics": True}})) == []
    assert manifest.check(dict(base, reactions={"youtube-comments": {"accepted_for_derived_metrics": "yes"}}))
