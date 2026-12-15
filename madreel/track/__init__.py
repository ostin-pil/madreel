"""Track: read back how each posted video is doing.

    youtube   the YouTube Data API v3 and Analytics API v2, with your own OAuth client
    steam     a UTM export downloaded from Steamworks, read from disk
    manual    numbers typed in, for TikTok and anything else without a usable API

Everything lands in the metrics file as appended snapshots (see `metrics`).
"""

import json
import urllib.error
import urllib.request


class TrackError(Exception):
    pass


def http(method, url, headers=None, body=None, timeout=30):
    """One HTTP request with the standard library. Returns (status, parsed JSON).

    The only function in madreel that reaches the network, so a test replaces
    it and nothing else.
    """
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    request.add_header("User-Agent", "madreel")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
    except urllib.error.URLError as exc:
        raise TrackError("could not reach %s: %s" % (url.split("?")[0], exc.reason))
    try:
        return status, json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        return status, {"raw": raw[:500].decode("utf-8", "replace")}
