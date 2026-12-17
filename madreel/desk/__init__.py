"""The desk: a local web page over one game repository's videos and numbers.

    madreel desk [--port 8766] [--theme theme.css] [--open]

It serves one page, `desk.html`, and a small JSON API. Its screens: Setup
(the programs, the allow list, the credentials), Capture (the manifest's runs
and the captures they made), Cut (a capture scrubbed in a player, in and out
points, captions in a table, a framing preview), the cuts waiting to be
posted, the ledger with each video's newest numbers, one video's history and
retention, the report, the history, and the trail of one cut or video from its
build to what people said about it.

Reading is free once the manifest allows `report`. Every write checks its own
verb in the manifest's `allow` list and goes through the functions the command
line calls: `madreel.actions` after a cut, `capture.capture` and `cut.cut`
before. Captures and cuts run as one background job at a time
(`madreel.jobs`), with progress and Cancel. The page can name only what the
manifest names: a run by its name, a capture by its file in `paths.captures`,
a sound inside the repository. It passes no free-form arguments.

The server binds to 127.0.0.1 only. A write must carry the per-run token the
page was served with and a `Host` of this machine, so another site open in the
same browser cannot post to it.

`--theme` names a CSS file served after the desk's own. The look is a set of
`--desk-*` custom properties, which a game's theme sets, so the desk can wear a
game's design system without madreel knowing the game.
"""

import datetime
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from .. import (actions, capture, captions, config, cut, history, jobs, journal, ledger,
                manifest, media, metrics, reactions, report, trail, versions)
from .. import secrets as vault
from ..track import TrackError
from ..track import youtube as youtube_track

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "desk.html")
MAX_UPLOAD = 20 * 1024 * 1024
CHUNK = 1 << 16
RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
CAPTURE_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\.(avi|ogv|mp4|mov|mkv|webm)$")
SOUND_TYPES = (".wav", ".ogg", ".mp3", ".flac", ".m4a", ".opus")
SOUND_SKIP = {".git", ".godot", ".import", "node_modules", ".venv", "__pycache__"}
MAX_SOUNDS = 400
# The credentials typed on the Setup screen. The refresh token is never typed:
# Connect writes it.
CLIENT_SECRETS = ("youtube-client-id", "youtube-client-secret")  # what Connect needs
TYPED_SECRETS = CLIENT_SECRETS + ("youtube-api-key",)

ERRORS = (manifest.ManifestError, ledger.LedgerError, TrackError, captions.CaptionError,
          media.ToolError, capture.CaptureError, cut.CutError, jobs.Busy,
          vault.SecretError, reactions.ReactionError, trail.TrailError, ValueError)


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
        self.reading = {"state": "idle"}
        self.lock = threading.Lock()
        self.work = jobs.Jobs(on_end=self._job_ended)
        journal.set_actor("desk")
        self.connect = {"state": "idle"}
        self.lengths = {}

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
                    "version": side.get("version") or 1,
                    "loop": side.get("loop"), "width": side.get("width"),
                    "height": side.get("height"),
                }
                item["made"] = max(item["made"], os.path.getmtime(video))
        for item in grouped.values():
            item["versions"] = len(versions.versions(folder, item["name"]))
        return sorted(grouped.values(), key=lambda c: -c["made"])

    def history(self):
        return history.build(self.data, self.repo)

    def trail(self, ident, kind=None):
        return trail.build(self.data, self.repo, ident, kind=kind or None)

    def versions(self, name):
        """Every version of one cut, newest first, with what made each."""
        if not manifest.RUN_NAME.match(name or ""):
            raise ValueError("%r is not a cut's name" % name)
        folder = manifest.path(self.data, "cuts", self.repo)
        out = []
        for v in versions.versions(folder, name):
            shapes, first, made = {}, None, None
            loops = {}
            for shape in versions.SHAPES:  # vertical first: its settings lead
                item = v["shapes"].get(shape)
                if item is None:
                    continue
                side = item["side"]
                first = first or side
                loops[shape] = side.get("loop")
                made = made or side.get("made") or (
                    datetime.datetime.fromtimestamp(os.path.getmtime(item["path"]))
                    .astimezone().isoformat(timespec="seconds"))
                rel = os.path.relpath(item["path"], folder).replace(os.sep, "/")
                prefix = versions.HISTORY + "/"
                url = ("/media/history/" + rel[len(prefix):] if rel.startswith(prefix)
                       else "/media/" + rel)
                shapes[shape] = {"url": url,
                                 "seconds": side.get("seconds"), "sha256": side.get("sha256"),
                                 "width": side.get("width"), "height": side.get("height")}
            source = first.get("source") or {}
            out.append({
                "version": v["version"], "current": v["current"],
                "made": made, "made_from_file": not first.get("made"),
                "by": first.get("by"), "madreel": first.get("madreel"),
                "shapes": shapes,
                "settings": {
                    "hook": first.get("hook"), "format": first.get("format"),
                    "sound": first.get("sound"), "sound_start": first.get("sound_start"),
                    "window": first.get("window"), "fit": first.get("fit"),
                    "focus": first.get("focus"), "loop": loops,
                    "loop_seconds": first.get("loop_seconds"), "end_card": first.get("end_card"),
                    "cues": first.get("cues") or [[None, None, t] for t in first.get("captions") or []],
                    "capture": source.get("file"), "run": source.get("run"),
                    "build": source.get("build"),
                },
            })
        if not out:
            raise ValueError("there is no cut named %r" % name)
        posted = {}
        for record in self._ledger():
            cut = record.get("cut") or {}
            if cut.get("name") == name:
                posted.setdefault(cut.get("version") or 1, []).append(
                    {"id": record["id"], "platform": record.get("platform"),
                     "shape": record.get("shape"), "posted": record.get("posted")})
        for item in out:
            item["posted"] = posted.get(item["version"], [])
        return list(reversed(out))

    def history_file(self, rest):
        """An older version's video: <name>/v<n>/<name>-<shape>.mp4, nothing else."""
        rest = unquote(rest)
        match = re.match(r"^([a-z0-9][a-z0-9_-]*)/v(\d+)/([a-z0-9][a-z0-9_-]*)-(vertical|horizontal)\.mp4$", rest)
        if not match or match.group(1) != match.group(3):
            return None
        path = os.path.join(manifest.path(self.data, "cuts", self.repo), versions.HISTORY,
                            match.group(1), "v" + match.group(2),
                            "%s-%s.mp4" % (match.group(3), match.group(4)))
        return path if os.path.isfile(path) else None

    def _job_ended(self, job):
        """Failed and cancelled jobs go in the journal; a finished one wrote its own line."""
        if job.state in ("failed", "cancelled"):
            journal.append(self.data, self.repo, "job", job=job.kind, label=job.label,
                           state=job.state, error=job.error,
                           seconds=round((job.finished or job.started) - job.started, 1))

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
                "unmatched": unmatched, "thin": report.THIN, "label": report.LABEL}

    def media_file(self, name):
        """A cut's video by file name, and only a cut's video."""
        name = unquote(name)
        if not re.match(r"^[a-z0-9][a-z0-9_-]*-(vertical|horizontal)\.mp4$", name):
            return None
        path = os.path.join(manifest.path(self.data, "cuts", self.repo), name)
        return path if os.path.isfile(path) else None

    # --- setup, runs and captures -------------------------------------------

    def _rel(self, path):
        return os.path.relpath(path, self.repo).replace(os.sep, "/")

    def setup(self):
        settings = self.data.get("godot") or {}
        tools = {}
        for name in ("ffmpeg", "ffprobe", "godot"):
            try:
                found, source = media.locate(name)
                tools[name] = {"found": True, "path": found, "source": source}
            except media.ToolError as exc:
                tools[name] = {"found": False, "error": str(exc)}
            tools[name]["env"] = media.TOOLS[name][0]
            tools[name]["saved"] = config.tool(name)
        project = os.path.normpath(os.path.join(self.repo, settings.get("project", ".")))
        try:
            backend = vault.backend_report()
        except Exception as exc:  # a broken keyring must not take the screen down
            backend = {"backend": "unavailable", "recommended": False, "note": str(exc)}
        return {
            "tools": tools,
            "config": config.location(),
            "allow": self.data.get("allow") or [],
            "verbs": list(manifest.VERBS),
            "export": settings.get("export"),
            "project": self._rel(project),
            "project_found": os.path.isfile(os.path.join(project, "project.godot")),
            "runs": len(self.data.get("runs") or {}),
            "secrets": [dict(vault.status(n), about=vault.KNOWN.get(n, ""),
                             typed=n in TYPED_SECRETS) for n in sorted(vault.KNOWN)],
            "vault": backend,
            "reactions": self._sources(),
            "connect": dict(self.connect),
        }

    def _sources(self):
        """Every reaction source installed here or turned on in the manifest."""
        on = reactions.configured(self.data)
        here = reactions.installed()
        return [{"name": n, "on": n in on, "installed": n in here}
                for n in sorted(set(on) | set(here))]

    def _length(self, path, side):
        if side.get("seconds"):
            return side["seconds"]
        stamp = (os.path.getmtime(path), os.path.getsize(path))
        cached = self.lengths.get(path)
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            seconds = round(media.probe(path)["duration"], 3)
        except media.ToolError:
            seconds = None
        self.lengths[path] = (stamp, seconds)
        return seconds

    def preview_path(self, name):
        stem = os.path.splitext(name)[0]
        return os.path.join(manifest.path(self.data, "captures", self.repo), ".previews",
                            stem + ".mp4")

    def runs(self):
        runs = []
        for name, run in sorted((self.data.get("runs") or {}).items()):
            runs.append({"name": name, "scene": run.get("scene"),
                         "seconds": run.get("seconds"),
                         "resolution": run.get("resolution", "1920x1080"),
                         "format": run.get("format", "avi")})
        folder = manifest.path(self.data, "captures", self.repo)
        found = []
        if os.path.isdir(folder):
            for entry in os.listdir(folder):
                path = os.path.join(folder, entry)
                if not CAPTURE_FILE.match(entry) or not os.path.isfile(path):
                    continue
                side = media.read_sidecar(path) or {}
                found.append({
                    "file": entry, "run": side.get("run"),
                    "build": side.get("build"), "captured": side.get("captured"),
                    "resolution": side.get("written") or side.get("resolution"),
                    "bytes": os.path.getsize(path), "seconds": self._length(path, side),
                    "preview": os.path.isfile(self.preview_path(entry)),
                    "made": os.path.getmtime(path),
                })
        found.sort(key=lambda c: -c["made"])
        return {"runs": runs, "captures": found,
                "folder": self._rel(folder),
                "allow": {v: manifest.allowed(self.data, v) for v in ("capture", "cut")}}

    def capture_file(self, name):
        """A capture by its file name in paths.captures, and nothing else."""
        name = unquote(name or "")
        if not CAPTURE_FILE.match(name):
            raise ValueError("%r is not a capture's file name" % name)
        path = os.path.join(manifest.path(self.data, "captures", self.repo), name)
        if not os.path.isfile(path):
            raise ValueError("there is no capture %r" % name)
        return path

    def preview_file(self, name):
        name = unquote(name)
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\.mp4$", name):
            return None
        path = self.preview_path(name)
        return path if os.path.isfile(path) else None

    def sounds(self):
        """Sound files inside the repository, as repository-relative paths."""
        out = []
        for folder, dirs, files in os.walk(self.repo):
            dirs[:] = sorted(d for d in dirs if d not in SOUND_SKIP and not d.startswith("."))
            for entry in sorted(files):
                if entry.lower().endswith(SOUND_TYPES):
                    out.append(self._rel(os.path.join(folder, entry)))
                    if len(out) >= MAX_SOUNDS:
                        return out
        return out

    def _inside(self, rel, what):
        """A repository-relative path that stays inside the repository."""
        if not isinstance(rel, str) or not rel.strip():
            raise ValueError("name the %s" % what)
        root = os.path.realpath(self.repo)
        path = os.path.realpath(os.path.join(root, rel.strip()))
        if os.path.commonpath([root, path]) != root:
            raise ValueError("the %s must be inside the repository" % what)
        if not os.path.isfile(path):
            raise ValueError("there is no %s %r" % (what, rel))
        return path

    def captions_path(self, name):
        if not manifest.RUN_NAME.match(name or ""):
            raise ValueError("cut name %r: use lower-case letters, digits, dash and "
                             "underscore" % name)
        return os.path.join(manifest.path(self.data, "cuts", self.repo), name + ".txt")

    def captions(self, name):
        path = self.captions_path(name)
        if not os.path.isfile(path):
            return {"name": name, "cues": [], "file": None}
        return {"name": name, "file": self._rel(path),
                "cues": [{"start": a, "end": b, "text": t} for a, b, t in captions.load(path)]}

    def frame(self, body):
        """One frame of the framing, before a cut runs. PNG bytes."""
        source = self.capture_file(body.get("capture"))
        return cut.frame(source, float(body.get("at") or 0),
                         body.get("shape") or "vertical", body.get("fit") or "crop",
                         float(body.get("focus", 0.5)))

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
            "reactions": list(reactions.configured(self.data)),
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

    def read_reactions(self):
        """Start a read of the manifest's reaction sources; one at a time."""
        manifest.require(self.data, "track", self.path)
        with self.lock:
            if self.reading.get("state") == "running":
                return dict(self.reading)
            self.reading = {"state": "running"}

        def work():
            try:
                result = {"state": "done", "sources": actions.read_reactions(
                    self.data, self.path, self.repo)}
            except Exception as exc:  # the page shows it; the thread must not die silently
                result = {"state": "failed", "error": str(exc)}
            with self.lock:
                self.reading = result

        threading.Thread(target=work, daemon=True).start()
        return {"state": "running"}

    # --- setup ---------------------------------------------------------------

    def save_godot(self, body):
        """Save where Godot is on this machine, after asking it its version."""
        value = (body.get("path") or "").strip().strip('"')
        if not value:
            config.set_tool("godot", None)
            return self.setup()
        if not os.path.isfile(value):
            raise ValueError("%s is not a file" % value)
        try:
            done = subprocess.run([value, "--version"], capture_output=True, text=True,
                                  timeout=30, stdin=subprocess.DEVNULL,
                                  creationflags=jobs.NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("%s did not run: %s" % (value, exc))
        version = (done.stdout or "").strip().splitlines()[-1:] or [""]
        if done.returncode != 0 or not re.match(r"^\d+\.\d+", version[0]):
            raise ValueError("%s did not answer --version like Godot does" % value)
        config.set_tool("godot", value)
        return dict(self.setup(), version=version[0])

    def set_secret(self, body):
        name = body.get("name")
        if name not in TYPED_SECRETS:
            raise ValueError("the desk sets only %s" % ", ".join(TYPED_SECRETS))
        value = (body.get("value") or "").strip()
        if not value:
            raise ValueError("type a value for %s" % name)
        vault.store_secret(name, value)
        return vault.status(name)

    def connect_youtube(self, open_browser=webbrowser.open):
        """Run Google's consent flow in the background, as `--auth` does."""
        manifest.require(self.data, "track", self.path)
        for name in CLIENT_SECRETS:
            if vault.status(name)["source"] == "unset":
                raise ValueError("set %s first" % name)
        with self.lock:
            if self.connect.get("state") == "waiting":
                return dict(self.connect)
            self.connect = {"state": "waiting", "url": None}

        def opened(text):
            url = text.rsplit("\n", 1)[-1].strip()
            with self.lock:
                self.connect["url"] = url if url.startswith("https://") else None

        def work():
            try:
                youtube_track.authorise(opened, open_browser=open_browser)
                result = {"state": "done"}
            except Exception as exc:  # the page shows it
                result = {"state": "failed", "error": str(exc)}
            with self.lock:
                self.connect = result

        threading.Thread(target=work, daemon=True).start()
        return {"state": "waiting"}

    # --- captures and cuts ---------------------------------------------------

    def start_capture(self, body):
        manifest.require(self.data, "capture", self.path)
        name = body.get("run")
        manifest.run(self.data, name)  # refuses a run the manifest does not name

        def work(job):
            out, warnings = capture.capture(self.data, self.repo, name, runner=job.runner)
            entry = os.path.basename(out)
            try:
                cut.preview(out, self.preview_path(entry), runner=job.runner)
            except (cut.CutError, media.ToolError) as exc:
                warnings.append("no preview for the Cut screen: %s" % exc)
            return {"capture": entry, "warnings": warnings}

        return self.work.start("capture", "capture %s" % name, work, steps=2).view()

    def start_preview(self, body):
        manifest.require(self.data, "cut", self.path)
        source = self.capture_file(body.get("capture"))
        entry = os.path.basename(source)

        def work(job):
            cut.preview(source, self.preview_path(entry), runner=job.runner)
            return {"capture": entry, "preview": True}

        return self.work.start("preview", "preview %s" % entry, work).view()

    def start_cut(self, body):
        manifest.require(self.data, "cut", self.path)
        source = self.capture_file(body.get("capture"))
        name = (body.get("name") or "").strip()
        hook = (body.get("hook") or "").strip()
        if not hook:
            raise ValueError("a cut needs its hook: the opening idea the video tests")
        caption_file = self.captions_path(name)  # also checks the name
        shape = body.get("shape") or "both"
        if shape not in ("both", "vertical", "horizontal"):
            raise ValueError("shape must be both, vertical or horizontal")
        shapes = ("vertical", "horizontal") if shape == "both" else (shape,)
        fit = body.get("fit") or "crop"
        if fit not in ("crop", "blur"):
            raise ValueError("fit must be crop or blur")

        def number(key, default=None):
            value = body.get(key)
            return default if value in (None, "") else float(value)

        sound = body.get("sound")
        sound = self._inside(sound, "sound") if sound else None
        loop = body.get("loop")
        loop = None if loop in (None, "", "auto") else bool(loop)
        cues = []
        for row in body.get("captions") or []:
            text = (row.get("text") or "").strip()
            if text:
                cues.append((float(row["start"]), float(row["end"]), text))
        if cues:
            captions.plain(cues)  # refuses a caption that ends before it starts
        kwargs = dict(
            shapes=shapes, caption_file=caption_file if cues else None,
            start=number("start", 0.0), length=number("length"), hook=hook,
            fmt=(body.get("format") or "").strip() or None, sound=sound,
            sound_name=(body.get("sound_name") or "").strip() or None,
            sound_start=number("sound_start", 0.0), fit=fit,
            focus=number("focus", 0.5), loop=loop, card=body.get("card", True) is not False)
        # Check every number before the job starts, so a bad form fails here.
        info = media.probe(source)
        cut.plan(info["duration"], shapes[0], start=kwargs["start"], length=kwargs["length"],
                 loop=loop, loop_seconds=manifest.cut_settings(self.data)["loop_seconds"])
        if not 0.0 <= kwargs["focus"] <= 1.0:
            raise ValueError("focus must be between 0 and 1")
        if cues:
            os.makedirs(os.path.dirname(caption_file), exist_ok=True)
            captions.write(caption_file, cues)
        elif os.path.isfile(caption_file):
            os.remove(caption_file)  # the table was emptied, so the cut has none

        def work(job):
            made = cut.cut(self.data, self.repo, source, name, runner=job.runner, **kwargs)
            return {"name": name, "files": [os.path.basename(p) for p, _, _ in made],
                    "warnings": [w for _, _, ws in made for w in ws]}

        return self.work.start("cut", "cut %s" % name, work, steps=len(shapes)).view()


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
                                 "img-src 'self' data: blob:; connect-src 'self'")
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
                if url.path == "/api/reactions":
                    with desk.lock:
                        return self._send(200, dict(desk.reading))
                if url.path == "/api/trail":
                    return self._send(200, desk.trail(query.get("id", ""), query.get("as")))
                if url.path == "/api/setup":
                    return self._send(200, desk.setup())
                if url.path == "/api/runs":
                    return self._send(200, desk.runs())
                if url.path == "/api/work":
                    return self._send(200, desk.work.view())
                if url.path == "/api/sounds":
                    return self._send(200, desk.sounds())
                if url.path == "/api/captions":
                    return self._send(200, desk.captions(query.get("name", "")))
                if url.path == "/api/history":
                    return self._send(200, desk.history())
                if url.path == "/api/versions":
                    return self._send(200, desk.versions(query.get("name", "")))
                if url.path.startswith("/media/history/"):
                    path = desk.history_file(url.path[len("/media/history/"):])
                    if path is None:
                        return self._send(404, {"error": "no such version"})
                    return self._media(path)
                if url.path.startswith("/media/preview/"):
                    path = desk.preview_file(url.path[len("/media/preview/"):])
                    if path is None:
                        return self._send(404, {"error": "no preview of that capture"})
                    return self._media(path)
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
                if url.path == "/api/reactions":
                    return self._send(200, desk.read_reactions())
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
                if url.path == "/api/setup/godot":
                    return self._send(200, desk.save_godot(body))
                if url.path == "/api/secret":
                    return self._send(200, desk.set_secret(body))
                if url.path == "/api/youtube/connect":
                    return self._send(200, desk.connect_youtube())
                if url.path == "/api/capture":
                    return self._send(200, desk.start_capture(body))
                if url.path == "/api/preview":
                    return self._send(200, desk.start_preview(body))
                if url.path == "/api/cut":
                    return self._send(200, desk.start_cut(body))
                if url.path == "/api/work/cancel":
                    return self._send(200, {"cancelled": desk.work.cancel()})
                if url.path == "/api/frame":
                    return self._send(200, desk.frame(body), "image/png")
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
