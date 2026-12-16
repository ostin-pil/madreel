import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from madreel import metrics, secrets
from madreel.track import TrackError
from madreel.track import steam, youtube

RECORDS = [
    {"id": "a-shorts", "platform": "youtube-shorts", "platform_id": "AAAAAAAAAAA",
     "posted": "2026-12-01"},
    {"id": "b-youtube", "platform": "youtube", "platform_id": "BBBBBBBBBBB",
     "posted": "2026-12-10"},
    {"id": "c-tiktok", "platform": "tiktok", "platform_id": "123", "posted": "2026-12-01"},
    {"id": "d-unposted", "platform": "youtube", "platform_id": None, "posted": "2026-12-01"},
]


class FakeGoogle(object):
    """Answers the three calls a YouTube run makes, and remembers them."""

    def __init__(self, token_status=200):
        self.calls = []
        self.token_status = token_status

    def __call__(self, method, url, headers=None, body=None):
        split = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(split.query).items()}
        self.calls.append((method, split.netloc + split.path, query, headers, body))
        if url == youtube.TOKEN_URL:
            if self.token_status != 200:
                return self.token_status, {"error": "invalid_grant",
                                           "error_description": "Token has been expired or revoked."}
            return 200, {"access_token": "ya29.access-token-value", "expires_in": 3599}
        assert headers["Authorization"] == "Bearer ya29.access-token-value"
        if url.startswith(youtube.DATA_URL):
            return 200, {"items": [
                {"id": "AAAAAAAAAAA", "statistics": {"viewCount": "12000", "likeCount": "800",
                                                     "commentCount": "40"}},
            ]}
        if url.startswith(youtube.ANALYTICS_URL):
            video = query["filters"].split("==")[1]
            if video == "BBBBBBBBBBB":
                return 200, {"columnHeaders": [], "rows": []}
            if query.get("dimensions") == "elapsedVideoTimeRatio":
                return 200, {
                    "columnHeaders": [{"name": "elapsedVideoTimeRatio"},
                                      {"name": "audienceWatchRatio"},
                                      {"name": "relativeRetentionPerformance"}],
                    "rows": [[0.01, 1.2, 0.6], [0.5, 0.7, 0.55], [1.0, 0.4, 0.5]],
                }
            return 200, {
                "columnHeaders": [{"name": n} for n in (
                    "views", "engagedViews", "averageViewDuration", "averageViewPercentage")],
                "rows": [[11800, 9000, 21, 87.5]],
            }
        raise AssertionError(url)


@pytest.fixture
def creds(store):
    store.values.update({
        "youtube-client-id": "client-id.apps.googleusercontent.com",
        "youtube-client-secret": "GOCSPX-client-secret-value",
        "youtube-refresh-token": "1//refresh-token-value",
    })
    return store


def test_youtube_reads_live_counts_watch_time_and_retention(creds):
    google = FakeGoogle()
    snaps = youtube.fetch(RECORDS, transport=google, today=datetime.date(2026, 12, 15))
    assert [s["video"] for s in snaps] == ["a-shorts", "b-youtube"]
    a, b = snaps
    assert a["views"] == 12000 and a["likes"] == 800 and a["engaged_views"] == 9000
    assert a["average_view_duration"] == 21 and a["average_view_percentage"] == 87.5
    assert a["retention"] == [[0.01, 1.2], [0.5, 0.7], [1.0, 0.4]]
    assert a["relative_retention"][1] == [0.5, 0.55]
    assert "videos.list did not return" in b["note"]

    token, data_call = google.calls[0], google.calls[1]
    assert parse_qs(token[4].decode())["grant_type"] == ["refresh_token"]
    assert data_call[2]["id"] == "AAAAAAAAAAA,BBBBBBBBBBB"
    retention = [c for c in google.calls if c[2].get("dimensions") == "elapsedVideoTimeRatio"]
    # The retention report takes one video per query.
    assert [c[2]["filters"] for c in retention] == ["video==AAAAAAAAAAA", "video==BBBBBBBBBBB"]
    assert all(c[2]["ids"] == "channel==MINE" for c in retention)
    assert retention[0][2]["startDate"] == "2026-12-01" and retention[0][2]["endDate"] == "2026-12-15"


def test_no_youtube_records_means_no_calls(creds):
    google = FakeGoogle()
    assert youtube.fetch([RECORDS[2]], transport=google) == []
    assert google.calls == []


def test_an_expired_token_says_what_to_do_and_leaks_no_secret(creds):
    with pytest.raises(TrackError) as caught:
        youtube.access_token(transport=FakeGoogle(token_status=400))
    text = str(caught.value)
    assert "--auth" in text and "7 days" in text
    assert "GOCSPX" not in text and "refresh-token-value" not in text


def test_a_google_error_is_scrubbed(creds):
    def transport(method, url, headers=None, body=None):
        if url == youtube.TOKEN_URL:
            return 200, {"access_token": "ya29.access-token-value"}
        return 403, {"error": {"message": "quota for ya29.access-token-value exceeded"}}
    with pytest.raises(TrackError) as caught:
        youtube.fetch(RECORDS[:1], transport=transport)
    assert "ya29.access-token-value" not in str(caught.value)
    assert "HTTP 403" in str(caught.value)


def test_missing_client_credentials_name_the_command(store):
    with pytest.raises(secrets.SecretError, match="madreel secret set youtube-client-id"):
        youtube.access_token(transport=FakeGoogle())


def test_the_consent_url_asks_for_read_only_scopes_with_pkce():
    url = youtube.consent_url("cid", "http://127.0.0.1:5000", "challenge", "state")
    query = parse_qs(urlsplit(url).query)
    assert query["scope"] == [" ".join(youtube.SCOPES)]
    assert all(s.endswith(".readonly") for s in youtube.SCOPES)
    assert query["code_challenge_method"] == ["S256"] and query["access_type"] == ["offline"]


def test_pkce_challenge_matches_its_verifier():
    import base64, hashlib
    verifier, challenge = youtube._pkce()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert challenge == expected.decode() and 43 <= len(verifier) <= 128


# --- steam ---------------------------------------------------------------------

def test_steam_export_sums_rows_per_utm_content(tmp_path):
    path = tmp_path / "utm.csv"
    path.write_text(
        "﻿UTM Source,UTM Campaign,UTM Content,Total Visits,Trusted Visits,Wishlists,Purchases\n"
        "tiktok,clips,pov-01-tiktok,\"1,200\",1100,30,0\n"
        "youtube-shorts,clips,pov-01-tiktok,100,90,2,0\n"
        "youtube,clips,b-youtube,50,45,4,1\n"
        "reddit,launch,,10,10,1,0\n",
        encoding="utf-8",
    )
    snaps = steam.read(str(path), period={"from": "2026-12-01", "to": "2026-12-15"})
    by = {s["utm_content"]: s for s in snaps}
    assert set(by) == {"pov-01-tiktok", "b-youtube"}
    assert by["pov-01-tiktok"]["wishlists"] == 32 and by["pov-01-tiktok"]["visits"] == 1190
    assert by["b-youtube"]["source"] == "steam-utm"
    assert by["b-youtube"]["period"] == {"from": "2026-12-01", "to": "2026-12-15"}


def test_steam_export_without_the_columns_lists_its_headers(tmp_path):
    path = tmp_path / "utm.csv"
    path.write_text("Date,Visits\n2026-12-01,3\n", encoding="utf-8")
    with pytest.raises(TrackError, match="headers are: Date, Visits"):
        steam.read(str(path))


def test_steam_column_names_are_matched_loosely():
    content, wishlists, visits = steam.columns(["utm_content", "Wishlist Adds", "Visits"])
    assert (content, wishlists, visits) == ("utm_content", "Wishlist Adds", "Visits")


# --- metrics ---------------------------------------------------------------------

def test_metrics_append_and_latest_wins(tmp_path):
    path = str(tmp_path / "m.jsonl")
    metrics.append(path, [metrics.snapshot("manual", video="a", views=10, fetched="2026-12-01T00:00:00+00:00")])
    metrics.append(path, [metrics.snapshot("manual", video="a", views=99, fetched="2026-12-02T00:00:00+00:00")])
    snaps = metrics.load(path)
    assert len(snaps) == 2
    assert metrics.latest(snaps)[("manual", "a")]["views"] == 99


def test_a_partial_entry_keeps_the_older_numbers():
    snaps = [
        metrics.snapshot("manual", video="a", views=10, wishlists=4, average_view_percentage=64.5,
                         note="first", fetched="2026-12-01T00:00:00+00:00"),
        metrics.snapshot("manual", video="a", views=99, fetched="2026-12-02T00:00:00+00:00"),
    ]
    got = metrics.latest(list(reversed(snaps)))[("manual", "a")]
    assert (got["views"], got["wishlists"], got["average_view_percentage"]) == (99, 4, 64.5)
    assert got["fetched"] == "2026-12-02T00:00:00+00:00" and "note" not in got


def test_unknown_metrics_are_refused():
    with pytest.raises(ValueError, match="completion"):
        metrics.snapshot("manual", video="a", completion=3)
