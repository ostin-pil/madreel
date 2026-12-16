"""The desk: a local web page over one game repository's videos and numbers.

    madreel desk [--port 8766] [--theme theme.css] [--open]

It serves one page, `desk.html`, and a small JSON API. Five screens: the cuts
waiting to be posted, a form that records one as posted, the ledger with each
video's newest numbers, one video's history and retention, and the report.

Reading is free once the manifest allows `report`. Every write goes through
`madreel.actions`, the same functions the command line calls, and each checks
its own verb in the manifest's `allow` list. The desk starts no capture and no
cut: those run Godot and ffmpeg for minutes, and the command line shows their
output.

The server binds to 127.0.0.1 only. A write must carry the per-run token the
page was served with and a `Host` of this machine, so another site open in the
same browser cannot post to it.

`--theme` names a CSS file served after the desk's own. The look is a set of
`--desk-*` custom properties, which a game's theme sets, so the desk can wear a
game's design system without madreel knowing the game.
"""

import json
import os
import re
import secrets
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from .. import actions, captions, ledger, manifest, media, metrics, report
from ..track import TrackError

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "desk.html")
MAX_UPLOAD = 20 * 1024 * 1024
CHUNK = 1 << 16
RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")

ERRORS = (manifest.ManifestError, ledger.LedgerError, TrackError, captions.CaptionError,
          media.ToolError, ValueError)


class Desk(object):
    """What the handler needs: the repository, its manifest, the token, the theme."""

    def __init__(self, data, path, repo, theme=None, fetch=None):
        manifest.require(data, "report", path)
        self.data = data
        self.path = path
        self.repo = repo
        self.theme = theme
        self.token = secrets.token_urlsafe(24)
        self.fetch = fetch
        self.job = {"state": "idle"}
        self.lock = threading.Lock()

    # --- reading ---------------------------------------------------------

    def _ledger(self):
        return ledger.load(manifest.path(self.data, "ledger", self.repo))

    def _snapshots(self):
        return metrics.load(manifest.path(self.data, "metrics", self.repo))

    def cuts(self):
        """Every cut under paths.cuts, both shapes of one name together."""
        folder = manifest.path(self.data, "cuts", self.repo)
        posted = {}
        for record in self._ledger():
            name = (record.get("cut") or {}).get("name")
            if name:
                posted.setdefault(name, []).append(
                    {"id": record["id"], "platform": record.get("platform"),
                     "shape": record.get("shape"), "posted": record.get("posted")})
        grouped = {}
        if os.path.isdir(folder):
            for entry in sorted(os.listdir(folder)):
                if not entry.endswith(".json"):
                    continue
                video = os.path.join(folder, entry[:-5] + ".mp4")
                if not os.path.isfile(video):
                    continue
                side = media.read_sidecar(video) or {}
                if side.get("kind") != "cut":
                    continue
                name = side.get("name")
                item = grouped.setdefault(name, {
                    "name": name, "hook": side.get("hook"), "format": side.get("format"),
                    "sound": side.get("sound"), "captions": side.get("captions") or [],
                    "end_card": side.get("end_card"),
                    "build": (side.get("source") or {}).get("build"),
                    "run": (side.get("source") or {}).get("run"),
                    "shapes": {}, "posted": posted.get(name, []),
                    "made": os.path.getmtime(video),
                })
                item["shapes"][side.get("shape")] = {
                    "file": entry[:-5] + ".mp4", "seconds": side.get("seconds"),
                    "loop": side.get("loop"), "width": side.get("width"),
                    "height": side.get("height"),
                }
                item["made"] = max(item["made"], os.path.getmtime(video))
        return sorted(grouped.values(), key=lambda c: -c["made"])

    def ledger(self):
        records = self._ledger()
        rows, shared, _ = report.rows(records, self._snapshots())
        numbers = {r["id"]: r for r in rows}
        out = []
        for record in records:
            row = numbers[record["id"]]
            out.append(dict(record, views=row["views"], wishlists=row["wishlists"],
                            average_view_percentage=row["average_view_percentage"],
                            shared_link=row["shared_link"],
                            steam_link=actions.steam_link(self.data, record)))
        out.sort(key=lambda r: (r.get("posted") or "", r["id"]), reverse=True)
        return out

    def video(self, record_id):
        record = ledger.find(self._ledger(), record_id)
        utm = record.get("utm_content") or record["id"]
        history = [s for s in self._snapshots()
                   if s.get("video") == record_id or s.get("utm_content") == utm]
        history.sort(key=lambda s: s["fetched"])
        return {"record": dict(record, steam_link=actions.steam_link(self.data, record)),
                "snapshots": history}

    def report(self, by):
        rows, shared, unmatched = report.rows(self._ledger(), self._snapshots())
        return {"by": by, "groups": report.rank(rows, by=by), "shared_links": shared,
                "unmatched": unmatched, "thin": report.THIN}

    def media_file(self, name):
        """A cut's video by file name, and only a cut's video."""
        name = unquote(name)
        if not re.match(r"^[a-z0-9][a-z0-9_-]*-(vertical|horizontal)\.mp4$", name):
            return None
        path = os.path.join(manifest.path(self.data, "cuts", self.repo), name)
        return path if os.path.isfile(path) else None

    def page(self):
        html = open(PAGE, encoding="utf-8").read()
        boot = {
            "token": self.token,
            "product": self.data.get("product_name") or "",
            "allow": self.data.get("allow") or [],
            "platforms": list(ledger.PLATFORMS),  # most used first, as ledger orders them
            "shapes": {k: list(v) for k, v in ledger.PLATFORMS.items()},
            "groups": list(report.GROUPS),
            "steam": bool((self.data.get("steam") or {}).get("app_id")),
            "theme": bool(self.theme),
        }
        return html.replace("/*BOOT*/{}", json.dumps(boot).replace("</", "<\\/"))

    # --- writing -----------------------------------------------------------

    def post(self, body):
        name, shape = body.get("cut"), body.get("shape")
        if shape not in ("vertical", "horizontal"):
            raise ValueError("shape must be vertical or horizontal")
        video = self.media_file("%s-%s.mp4" % (name, shape))
        if video is None:
            raise ValueError("there is no %s cut named %r" % (shape, name))
        fields = {}
        for key, field in (("posted", "posted"), ("url", "url"), ("hook", "hook"),
                           ("format", "fmt"), ("sound", "sound"), ("id", "record_id"),
                           ("utm_content", "utm_content"), ("notes", "notes")):
            value = (body.get(key) or "").strip() if isinstance(body.get(key), str) else body.get(key)
            if value:
                fields[field] = value
        record, link = actions.post(self.data, self.path, self.repo, video,
                                    body.get("platform"), **fields)
        return {"record": record, "steam_link": link}

    def manual(self, body):
        values = {}
        for key in ("views", "likes", "comments", "shares", "wishlists"):
            if body.get(key) not in (None, ""):
                values[key] = int(body[key])
        for key, field in (("average_view_percentage", "average_view_percentage"),
                           ("average_view_duration", "average_view_duration")):
            if body.get(key) not in (None, ""):
                values[field] = float(body[key])
        if not values:
            raise ValueError("type at least one number")
        if body.get("note"):
            values["note"] = str(body["note"])
        return actions.manual(self.data, self.path, self.repo, body.get("id"), **values)

    def steam(self, raw, period):
        handle, temp = tempfile.mkstemp(suffix=".csv", prefix="madreel-utm-")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(raw)
            snaps, kept = actions.steam_import(self.data, self.path, self.repo, temp,
                                               period=period, keep_copy=True)
        finally:
            os.remove(temp)
        return {"snapshots": snaps,
                "kept": os.path.relpath(kept, self.repo).replace(os.sep, "/")}

    def refresh_youtube(self):
        """Start a YouTube read in the background; one at a time."""
        manifest.require(self.data, "track", self.path)
        with self.lock:
            if self.job.get("state") == "running":
                return dict(self.job)
            self.job = {"state": "running"}

        def work():
            try:
                kwargs = {"fetch": self.fetch} if self.fetch else {}
                snaps = actions.youtube_refresh(self.data, self.path, self.repo, **kwargs)
                result = {"state": "done", "snapshots": len(snaps)}
            except Exception as exc:  # the page shows it; the thread must not die silently
                result = {"state": "failed", "error": str(exc)}
            with self.lock:
                self.job = result

        threading.Thread(target=work, daemon=True).start()
        return {"state": "running"}


def make_handler(desk):
    class Handler(BaseHTTPRequestHandler):
        server_version = "madreel-desk"

        def log_message(self, fmt, *args):  # the terminal belongs to its owner
            pass

        def _send(self, code, body, kind="application/json"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            text = kind.startswith(("text/", "application/json"))
            self.send_header("Content-Type", kind + ("; charset=utf-8" if text else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            if kind == "text/html":
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; script-src 'unsafe-inline'; "
                                 "style-src 'self' 'unsafe-inline'; media-src 'self'; "
                                 "img-src 'self' data:; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _local(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return host in ("127.0.0.1", "localhost", "::1")

        def _media(self, path):
            size = os.path.getsize(path)
            start, end = 0, size - 1
            ranged = self.headers.get("Range")
            if ranged:
                match = RANGE.match(ranged.strip())
                if not match or (not match.group(1) and not match.group(2)):
                    return self._send(416, {"error": "bad range"})
                if match.group(1):
                    start = int(match.group(1))
                    end = int(match.group(2)) if match.group(2) else size - 1
                else:
                    start = max(0, size - int(match.group(2)))
                end = min(end, size - 1)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.end_headers()
                    return None
            self.send_response(206 if ranged else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "no-store")
            if ranged:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.end_headers()
            with open(path, "rb") as handle:
                handle.seek(start)
                left = end - start + 1
                while left > 0:
                    block = handle.read(min(CHUNK, left))
                    if not block:
                        break
                    try:
                        self.wfile.write(block)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        return None  # the player moved on; normal for seeking
                    left -= len(block)
            return None

        def do_GET(self):
            if not self._local():
                return self._send(403, {"error": "the desk answers this machine only"})
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path == "/":
                    return self._send(200, desk.page(), "text/html")
                if url.path == "/theme.css":
                    css = open(desk.theme, encoding="utf-8").read() if desk.theme else ""
                    return self._send(200, css, "text/css")
                if url.path == "/api/cuts":
                    return self._send(200, desk.cuts())
                if url.path == "/api/ledger":
                    return self._send(200, desk.ledger())
                if url.path == "/api/video":
                    return self._send(200, desk.video(query.get("id", "")))
                if url.path == "/api/report":
                    return self._send(200, desk.report(query.get("by", "hook")))
                if url.path == "/api/job":
                    with desk.lock:
                        return self._send(200, dict(desk.job))
                if url.path.startswith("/media/"):
                    path = desk.media_file(url.path[len("/media/"):])
                    if path is None:
                        return self._send(404, {"error": "no such cut"})
                    return self._media(path)
            except ERRORS as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(404, {"error": "no such page"})

        def do_POST(self):
            if not self._local():
                return self._send(403, {"error": "the desk answers this machine only"})
            if not secrets.compare_digest(self.headers.get("X-Madreel-Token", ""), desk.token):
                return self._send(403, {"error": "this page is not the desk's; reload it"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._send(400, {"error": "bad length"})
            if length > MAX_UPLOAD:
                return self._send(413, {"error": "larger than %d MB" % (MAX_UPLOAD >> 20)})
            raw = self.rfile.read(length) if length else b""
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path == "/api/steam":
                    period = None
                    if query.get("from") or query.get("to"):
                        period = {"from": query.get("from") or None, "to": query.get("to") or None}
                    return self._send(200, desk.steam(raw, period))
                if url.path == "/api/youtube":
                    return self._send(200, desk.refresh_youtube())
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._send(400, {"error": "the body is not JSON"})
                if not isinstance(body, dict):
                    return self._send(400, {"error": "the body is not a JSON object"})
                if url.path == "/api/post":
                    return self._send(200, desk.post(body))
                if url.path == "/api/manual":
                    return self._send(200, desk.manual(body))
            except ERRORS as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(404, {"error": "no such action"})

    return Handler


def serve(desk, port=8766, open_browser=False, ready=None):
    """Serve until interrupted. `ready`, if given, is called with (server, url)."""
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(desk))
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    if ready:
        ready(server, url)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return url
