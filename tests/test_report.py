from madreel import metrics, report


def rec(rid, hook, platform="tiktok", utm=None, fmt="pov", sound="game"):
    return {"id": rid, "hook": hook, "format": fmt, "sound": sound, "platform": platform,
            "shape": "vertical", "utm_content": utm or rid}


def snap(source, fetched="2026-12-15T00:00:00+00:00", **kw):
    return metrics.snapshot(source, fetched=fetched, **kw)


RECORDS = [
    rec("v1", "strangest-frame"),
    rec("v2", "strangest-frame", platform="youtube-shorts"),
    rec("v3", "pov-repossess"),
    rec("v4", "unexplained-mechanic", utm="bio"),
    rec("v5", "unexplained-mechanic", utm="bio"),
    rec("v6", "before-after"),
]

SNAPS = [
    snap("manual", video="v1", views=40000, average_view_percentage=80,
         fetched="2026-12-10T00:00:00+00:00"),
    snap("manual", video="v1", views=50000, average_view_percentage=90),
    snap("youtube", video="v2", views=10000, average_view_percentage=60),
    snap("manual", video="v3", views=20000, average_view_percentage=70),
    snap("manual", video="v4", views=5000),
    snap("manual", video="v5", views=5000),
    snap("steam-utm", utm_content="v1", wishlists=30),
    snap("steam-utm", utm_content="v2", wishlists=12),
    snap("steam-utm", utm_content="v3", wishlists=60),
    snap("steam-utm", utm_content="bio", wishlists=25),
    snap("steam-utm", utm_content="reddit-post", wishlists=7),
]


def test_hooks_rank_by_wishlists_per_view():
    rows, shared, unmatched = report.rows(RECORDS, SNAPS)
    ranked = report.rank(rows, by="hook")
    assert [g["hook"] for g in ranked] == [
        "pov-repossess",          # 60 / 20,000 = 3.0 per 1k
        "strangest-frame",        # 42 / 60,000 = 0.7 per 1k
        "unexplained-mechanic",   # its wishlists came through a shared link
        "before-after",           # no views at all
    ]
    top, second, third, last = ranked
    assert top["wishlists_per_1k_views"] == 3.0
    assert second["views"] == 60000 and second["wishlists"] == 42
    # Weighted by views: (90 * 50,000 + 60 * 10,000) / 60,000.
    assert second["average_view_percentage"] == 85.0
    assert third["wishlists"] == 0 and third["measured"] == 0
    assert third["wishlists_per_1k_views"] is None
    assert last["views"] == 0 and last["wishlists_per_1k_views"] is None and last["thin"]


def test_shared_links_are_never_split_among_videos():
    rows, shared, unmatched = report.rows(RECORDS, SNAPS)
    assert shared == {"bio": {"videos": ["v4", "v5"], "wishlists": 25}}
    assert all(r["wishlists"] is None for r in rows if r["shared_link"])
    assert unmatched == {"reddit-post": 7}


def test_the_newest_snapshot_counts():
    rows, _, _ = report.rows(RECORDS, SNAPS)
    assert {r["id"]: r["views"] for r in rows}["v1"] == 50000


def test_group_by_platform():
    rows, _, _ = report.rows(RECORDS, SNAPS)
    ranked = report.rank(rows, by="platform")
    # 12 wishlists from 10,000 views beat 90 from 80,000.
    assert [g["platform"] for g in ranked] == ["youtube-shorts", "tiktok"]
    assert ranked[1]["videos"] == 5 and ranked[1]["wishlists_per_1k_views"] == 1.12


def test_render_marks_thin_groups_and_shared_links():
    rows, shared, unmatched = report.rows(RECORDS, SNAPS)
    text = report.render(report.rank(rows), "hook", shared, unmatched)
    assert text.splitlines()[0].split()[:2] == ["#", "hook"]
    assert "pov-repossess" in text.splitlines()[2]
    assert "thin: under 1000 views" in text
    assert "bio: 25 wishlists, from v4, v5" in text
    assert "reddit-post: 7 wishlists" in text
