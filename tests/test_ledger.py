import json
from urllib.parse import parse_qs, urlsplit

import pytest

from madreel import ledger

SIDE = {
    "kind": "cut", "name": "pov-01", "shape": "vertical", "hook": "strangest-frame",
    "format": "pov", "sound": "game", "seconds": 24.5, "loop": True,
    "captions": ["POV: five minutes"], "end_card": "Wishlist on Steam",
    "sha256": "ab" * 32,
    "source": {"file": "marketing/captures/x.avi", "sha256": "cd" * 32, "run": "showcase",
               "build": {"commit": "f" * 40, "describe": "v0.3-2-gfff", "dirty": False}},
}


@pytest.mark.parametrize("platform,url,expected", [
    ("youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3", "dQw4w9WgXcQ"),
    ("youtube-shorts", "https://youtube.com/shorts/dQw4w9WgXcQ?feature=share", "dQw4w9WgXcQ"),
    ("youtube", "https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("youtube", "https://www.youtube.com/watch?v=short", None),
    ("tiktok", "https://www.tiktok.com/@someone/video/7412345678901234567", "7412345678901234567"),
    ("instagram", "https://www.instagram.com/reel/abc/", None),
])
def test_platform_ids_come_from_urls(platform, url, expected):
    assert ledger.platform_id(platform, url) == expected


def test_a_record_copies_the_cut_and_leaves_machine_paths_out():
    record = ledger.from_cut(SIDE, "tiktok", posted="2026-12-15",
                             url="https://www.tiktok.com/@a/video/123")
    assert record["id"] == "pov-01-tiktok" and record["utm_content"] == "pov-01-tiktok"
    assert record["hook"] == "strangest-frame" and record["shape"] == "vertical"
    assert record["build"]["commit"] == "f" * 40
    assert record["cut"]["run"] == "showcase" and record["platform_id"] == "123"
    assert "marketing/captures" not in json.dumps(record)


def test_given_values_win_over_the_cut():
    record = ledger.from_cut(SIDE, "tiktok", hook="other", fmt="before-after",
                             sound="jingle", record_id="x1", utm_content="bio")
    assert (record["hook"], record["format"], record["sound"]) == ("other", "before-after", "jingle")
    assert record["id"] == "x1" and record["utm_content"] == "bio"


def test_the_shape_must_suit_the_platform():
    side = dict(SIDE, shape="horizontal")
    problems = ledger.check(ledger.from_cut(side, "tiktok", posted="2026-12-15"))
    assert any("takes vertical" in p for p in problems)
    assert ledger.check(ledger.from_cut(side, "steam", posted="2026-12-15")) == []
    assert ledger.check(ledger.from_cut(SIDE, "steam", posted="2026-12-15"))


def test_a_youtube_url_without_an_id_is_refused():
    record = ledger.from_cut(SIDE, "youtube-shorts", posted="2026-12-15",
                             url="https://www.youtube.com/@channel")
    assert any("video id" in p for p in ledger.check(record))


def test_dates_and_hooks_are_required():
    record = ledger.from_cut(dict(SIDE, hook=None), "tiktok", posted="15/12/2026")
    problems = ledger.check(record)
    assert any("date" in p for p in problems) and any("hook" in p for p in problems)


def test_add_refuses_a_duplicate_unless_replacing(tmp_path):
    path = str(tmp_path / "videos.jsonl")
    first = ledger.from_cut(SIDE, "tiktok", posted="2026-12-15")
    ledger.add(path, first)
    with pytest.raises(ledger.LedgerError, match="--replace"):
        ledger.add(path, first)
    ledger.add(path, dict(first, notes="again"), replace=True)
    assert [r["notes"] for r in ledger.load(path)] == ["again"]


def test_the_file_is_sorted_by_id(tmp_path):
    path = str(tmp_path / "videos.jsonl")
    for platform in ("youtube-shorts", "instagram", "tiktok"):
        ledger.add(path, ledger.from_cut(SIDE, platform, posted="2026-12-15"))
    ids = [json.loads(line)["id"] for line in open(path, encoding="utf-8")]
    assert ids == sorted(ids)


def test_the_steam_link_carries_the_utm_content():
    record = ledger.from_cut(SIDE, "youtube-shorts", posted="2026-12-15")
    link = ledger.steam_link(480, record, campaign="clips")
    split = urlsplit(link)
    assert split.netloc == "store.steampowered.com" and split.path == "/app/480/"
    assert parse_qs(split.query) == {
        "utm_source": ["youtube-shorts"], "utm_medium": ["video"],
        "utm_campaign": ["clips"], "utm_content": ["pov-01-youtube-shorts"],
    }
