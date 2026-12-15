"""YouTube: views from the Data API, watch time and retention from Analytics.

madreel uses your own Google Cloud project. Create an OAuth client of type
Desktop app, enable the YouTube Data API v3 and the YouTube Analytics API, and
store the client with

    madreel secret set youtube-client-id
    madreel secret set youtube-client-secret
    madreel track youtube --auth

`--auth` opens Google's consent page, listens once on 127.0.0.1 for the answer
(the loopback flow, with PKCE), and keeps only the refresh token, in the
credential store. Scopes are read-only: `youtube.readonly` and
`yt-analytics.readonly`.

Per video, a run makes three calls:
    videos.list                   views, likes, comments (live counts)
    reports.query, no dimension   views, engagedViews, averageViewDuration,
                                  averageViewPercentage since the posting date
    reports.query, retention      audienceWatchRatio and relativeRetentionPerformance
                                  over elapsedVideoTimeRatio; the API takes one
                                  video per retention query
Analytics lags by 48 to 72 hours, so a video posted yesterday shows live views
and empty watch figures.
"""

import base64
import datetime
import hashlib
import http.server
import json
import secrets as random
import threading
import urllib.parse
import webbrowser

from .. import metrics, secrets
from . import TrackError, http

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DATA_URL = "https://www.googleapis.com/youtube/v3/videos"
ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPES = (
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)
PLATFORMS = ("youtube", "youtube-shorts")


def _secret_values():
    values = []
    for name in ("youtube-client-secret", "youtube-refresh-token"):
        try:
            values.append(secrets.lookup(name)[1])
        except secrets.SecretError:
            pass
    return values


def _fail(what, status, body, extra=()):
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        detail = error.get("message") or json.dumps(error)
    else:
        detail = body.get("error_description") or error or json.dumps(body)[:300]
    text = "%s failed (HTTP %s): %s" % (what, status, detail)
    raise TrackError(secrets.scrub(text, list(extra) + _secret_values()))


# --- consent -----------------------------------------------------------------

def _pkce():
    verifier = base64.urlsafe_b64encode(random.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    return verifier, challenge


def consent_url(client_id, redirect, challenge, state):
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })


def _wait_for_code(state, opened):
    """Serve one request on 127.0.0.1 and return the authorisation code."""
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if (query.get("state") or [None])[0] != state:
                got["error"] = "the answer did not carry this run's state"
            elif "error" in query:
                got["error"] = query["error"][0]
            else:
                got["code"] = (query.get("code") or [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"madreel has the answer. You can close this tab.\n")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 300
    redirect = "http://127.0.0.1:%d" % server.server_address[1]
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    opened(redirect)
    thread.join(310)
    server.server_close()
    if got.get("error") or not got.get("code"):
        raise TrackError("consent did not finish: %s" % got.get("error", "no answer in five minutes"))
    return got["code"], redirect


def authorise(say, transport=http, open_browser=webbrowser.open):
    """Run the consent flow once and keep the refresh token."""
    client_id = secrets.resolve("youtube-client-id")
    client_secret = secrets.resolve("youtube-client-secret")
    verifier, challenge = _pkce()
    state = random.token_urlsafe(16)

    def opened(redirect):
        url = consent_url(client_id, redirect, challenge, state)
        say("Opening Google's consent page. If no browser opens, visit:\n%s" % url)
        open_browser(url)

    code, redirect = _wait_for_code(state, opened)
    status, body = transport("POST", TOKEN_URL, {
        "Content-Type": "application/x-www-form-urlencoded",
    }, urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect,
    }).encode())
    if status != 200 or "refresh_token" not in body:
        _fail("exchanging the consent code", status, body, [code])
    secrets.store_secret("youtube-refresh-token", body["refresh_token"])
    return True


def access_token(transport=http):
    status, body = transport("POST", TOKEN_URL, {
        "Content-Type": "application/x-www-form-urlencoded",
    }, urllib.parse.urlencode({
        "client_id": secrets.resolve("youtube-client-id"),
        "client_secret": secrets.resolve("youtube-client-secret"),
        "refresh_token": secrets.resolve("youtube-refresh-token"),
        "grant_type": "refresh_token",
    }).encode())
    if status != 200 or "access_token" not in body:
        hint = ""
        if isinstance(body, dict) and body.get("error") == "invalid_grant":
            hint = (" The refresh token was refused. A project whose consent "
                    "screen is in Testing gets tokens that expire after 7 days; "
                    "run `madreel track youtube --auth` again.")
        try:
            _fail("refreshing the YouTube token", status, body)
        except TrackError as exc:
            raise TrackError(str(exc) + hint)
    return body["access_token"]


# --- reading -----------------------------------------------------------------

def _get(transport, url, params, token, what):
    full = url + "?" + urllib.parse.urlencode(params)
    status, body = transport("GET", full, {"Authorization": "Bearer %s" % token}, None)
    if status != 200:
        _fail(what, status, body, [token])
    return body


def _rows(body):
    names = [h["name"] for h in body.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in body.get("rows") or []]


def _int(value):
    return int(value) if value not in (None, "") else None


def fetch(records, transport=http, today=None, token=None):
    """One snapshot per YouTube record that has a video id."""
    today = today or datetime.date.today()
    wanted = [r for r in records if r.get("platform") in PLATFORMS and r.get("platform_id")]
    if not wanted:
        return []
    token = token or access_token(transport)

    live = {}
    for start in range(0, len(wanted), 50):
        batch = wanted[start:start + 50]
        body = _get(transport, DATA_URL, {
            "part": "statistics,contentDetails",
            "id": ",".join(r["platform_id"] for r in batch),
            "maxResults": 50,
        }, token, "videos.list")
        for item in body.get("items", []):
            live[item["id"]] = item.get("statistics", {})

    fetched = metrics.now()
    snaps = []
    for record in wanted:
        vid = record["platform_id"]
        common = {
            "ids": "channel==MINE",
            "startDate": record.get("posted") or today.isoformat(),
            "endDate": today.isoformat(),
            "filters": "video==%s" % vid,
        }
        if common["startDate"] > common["endDate"]:
            common["startDate"] = common["endDate"]
        summary = _rows(_get(transport, ANALYTICS_URL, dict(common, metrics=(
            "views,engagedViews,averageViewDuration,averageViewPercentage"
        )), token, "the Analytics summary for %s" % vid))
        curve = _rows(_get(transport, ANALYTICS_URL, dict(
            common,
            dimensions="elapsedVideoTimeRatio",
            metrics="audienceWatchRatio,relativeRetentionPerformance",
        ), token, "the retention report for %s" % vid))
        stats = live.get(vid)
        row = summary[0] if summary else {}
        note = None
        if stats is None:
            note = "videos.list did not return this video; it may be private, deleted, or on another channel"
        elif not summary:
            note = "no Analytics rows yet; YouTube's analytics lag by 48 to 72 hours"
        snaps.append(metrics.snapshot(
            "youtube",
            video=record["id"],
            fetched=fetched,
            platform_id=vid,
            views=_int((stats or {}).get("viewCount")) if stats else _int(row.get("views")),
            engaged_views=_int(row.get("engagedViews")),
            average_view_duration=row.get("averageViewDuration"),
            average_view_percentage=row.get("averageViewPercentage"),
            likes=_int((stats or {}).get("likeCount")),
            comments=_int((stats or {}).get("commentCount")),
            retention=[[c["elapsedVideoTimeRatio"], c["audienceWatchRatio"]] for c in curve] or None,
            relative_retention=[[c["elapsedVideoTimeRatio"], c.get("relativeRetentionPerformance")]
                                for c in curve] or None,
            note=note,
        ))
    return snaps
