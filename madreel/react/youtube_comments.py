"""YouTube comments, read with an API key.

    madreel secret set youtube-api-key

The consent `madreel track youtube --auth` asks for cannot read comments: the
only OAuth scope that can is `youtube.force-ssl`, which also lets its holder
post and delete. Public comments need no account at all, so this source uses a
plain API key from the same Google Cloud project, and madreel still holds
nothing that can write to the channel.

Comments held for review, and those on private or members-only videos, are not
public and are not read.

Each call costs 1 unit of the project's 10,000 a day: one per 100 threads, and
one or more for a thread with more replies than YouTube sends along (5).

YouTube lets a tool keep what it read without consent for 30 days at most,
unless it reads it again, hence `keep_days`. The author's name and channel are
dropped here, before anything is written.

A digest of these comments (`madreel.digest`) is a derived metric, which YouTube
allows only to a project it has accepted for that use (Developer Policies
III.E.4.h and III.L). The manifest says so with `accepted_for_derived_metrics:
true`. Such a digest may be kept 36 months: 1,095 days here, which is never
longer than 36 months.
"""

import urllib.parse

from .. import secrets
from ..track import TrackError, http
from ..reactions import Gone

URL = "https://www.googleapis.com/youtube/v3/"
KEY = "youtube-api-key"
PLATFORMS = ("youtube", "youtube-shorts")
MAX_THREADS = 500
GONE = {
    "commentsDisabled": "comments are turned off on this video",
    "videoNotFound": "YouTube has no public video with this id",
}


def _get(transport, method, params):
    key = secrets.resolve(KEY)
    status, body = transport("GET", URL + method + "?" + urllib.parse.urlencode(params),
                             {"X-Goog-Api-Key": key}, None)
    if status == 200:
        return body
    error = body.get("error") if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    reasons = [e.get("reason") for e in error.get("errors") or [] if isinstance(e, dict)]
    for reason in reasons:
        if reason in GONE:
            raise Gone(GONE[reason])
    text = "%s.list failed (HTTP %s): %s" % (method, status, error.get("message") or "no reason given")
    raise TrackError(secrets.scrub(text, [key]))


def _reaction(comment, video, parent=None, replies=None):
    snippet = comment["snippet"]
    author = (snippet.get("authorChannelId") or {}).get("value")
    return {
        "id": comment["id"],
        "at": snippet["publishedAt"],
        "text": snippet.get("textDisplay") or "",
        "likes": snippet.get("likeCount"),
        "replies": replies,
        "parent": parent,
        "own": True if author and author == snippet.get("channelId") else None,
        "url": "https://www.youtube.com/watch?" + urllib.parse.urlencode(
            {"v": video, "lc": comment["id"]}),
    }


class YouTubeComments(object):
    keep_days = 30
    digest_keep_days = 1095

    def may_digest(self, settings):
        return settings.get("accepted_for_derived_metrics") is True

    def __init__(self, transport=None):
        self.transport = transport

    def wants(self, record):
        return record.get("platform") in PLATFORMS and bool(record.get("platform_id"))

    def read(self, record, settings):
        transport = self.transport or http
        video = record["platform_id"]
        limit = int(settings.get("max_threads", MAX_THREADS))
        out, threads, page = [], 0, None
        while threads < limit:
            params = {"part": "snippet,replies", "videoId": video, "order": "time",
                      "textFormat": "plainText", "maxResults": min(100, limit - threads)}
            if page:
                params["pageToken"] = page
            body = _get(transport, "commentThreads", params)
            for thread in body.get("items") or []:
                threads += 1
                top = thread["snippet"]["topLevelComment"]
                total = thread["snippet"].get("totalReplyCount") or 0
                out.append(_reaction(top, video, replies=total or None))
                answers = (thread.get("replies") or {}).get("comments") or []
                if total > len(answers):
                    answers = self._answers(transport, top["id"])
                out += [_reaction(a, video, parent=top["id"]) for a in answers]
            page = body.get("nextPageToken")
            if not page:
                break
        return out

    def _answers(self, transport, parent):
        out, page = [], None
        while True:
            params = {"part": "snippet", "parentId": parent, "textFormat": "plainText",
                      "maxResults": 100}
            if page:
                params["pageToken"] = page
            body = _get(transport, "comments", params)
            out += body.get("items") or []
            page = body.get("nextPageToken")
            if not page:
                return out


source = YouTubeComments()
