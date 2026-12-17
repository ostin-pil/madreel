"""The madreel command line.

    madreel check
    madreel capture <run>
    madreel cut <capture> --name N --hook H [--captions F] [--start S] [--length S]
                [--shape vertical|horizontal|both] [--sound F] [--fit crop|blur] ...
    madreel ledger add --cut <cut.mp4> --platform P --url U [--posted DATE] ...
    madreel ledger list
    madreel link <record id>
    madreel track youtube [--auth]
    madreel track steam <export.csv> [--from DATE] [--to DATE]
    madreel track manual <record id> --views N [--avg-percent P] [--wishlists N] ...
    madreel track reactions [--source youtube-comments]
    madreel trail <record id or cut name> [--as cut|video] [--json]
    madreel digest brief <record id> | add <record id> <file.json> | show <record id>
    madreel report [--by hook|format|sound|platform|shape] [--json]
    madreel desk [--port 8766] [--theme theme.css] [--open]
    madreel secret set <name> | get <name> | list | rm <name> | doctor

Every verb that writes to the repository or reaches a platform first checks the
manifest's `allow` list. `check`, `link` and `secret` change nothing there.
"""

import argparse
import getpass
import json
import os
import sys

from . import __version__, actions, captions, capture, cut, desk, ledger, manifest, media
from . import digest, metrics, reactions, report, secrets, trail
from .track import TrackError
from .track import youtube as youtube_track

ERRORS = (
    manifest.ManifestError, media.ToolError, capture.CaptureError, cut.CutError,
    captions.CaptionError, ledger.LedgerError, secrets.SecretError, TrackError,
    reactions.ReactionError, trail.TrailError, digest.DigestError,
)


def _say(stream, text=""):
    stream.write(text + "\n")


def _manifest(args):
    path = args.manifest or os.path.join(args.repo, manifest.DEFAULT_MANIFEST)
    return manifest.load(path), path


def _allowed(args, verb):
    data, path = _manifest(args)
    manifest.require(data, verb, path)
    return data


def _rel(args, path):
    try:
        return os.path.relpath(path, args.repo).replace(os.sep, "/")
    except ValueError:
        return path


# --- check -------------------------------------------------------------------

def cmd_check(args, stream):
    data, path = _manifest(args)
    _say(stream, "manifest  %s" % _rel(args, path))
    _say(stream, "product   %s" % data.get("product_name", "(unnamed)"))
    _say(stream, "allows    %s" % ", ".join(data.get("allow") or []))
    for key in manifest.DEFAULT_PATHS:
        _say(stream, "%-9s %s" % (key, _rel(args, manifest.path(data, key, args.repo))))
    for name, run in sorted((data.get("runs") or {}).items()):
        _say(stream, "run       %s: %s, up to %s s" % (name, run["scene"], run["seconds"]))
    missing = 0
    for tool in ("ffmpeg", "ffprobe", "godot"):
        try:
            _say(stream, "%-9s %s" % (tool, media.find(tool)))
        except media.ToolError as exc:
            missing += 1
            _say(stream, "%-9s missing: %s" % (tool, exc))
    return 1 if missing else 0


# --- capture and cut ---------------------------------------------------------

def cmd_capture(args, stream):
    data = _allowed(args, "capture")
    out, warnings = capture.capture(data, args.repo, args.run)
    _say(stream, "captured %s" % _rel(args, out))
    for warning in warnings:
        _say(stream, "  warning: %s" % warning)
    _say(stream, "next: madreel cut %s --name <name> --hook <hook> --captions <file>"
         % _rel(args, out))
    return 0


def cmd_cut(args, stream):
    data = _allowed(args, "cut")
    shapes = ("vertical", "horizontal") if args.shape == "both" else (args.shape,)
    made = cut.cut(
        data, args.repo, args.capture, args.name, shapes=shapes,
        caption_file=args.captions, start=args.start, length=args.length,
        hook=args.hook, fmt=args.format, sound=args.sound, sound_name=args.sound_name,
        sound_start=args.sound_start, fit=args.fit, focus=args.focus,
        loop=args.loop, card=not args.no_card,
    )
    for out, side, warnings in made:
        _say(stream, "%-10s %s  %dx%d, %.2f s%s" % (
            side["shape"], _rel(args, out), side["width"], side["height"],
            side["seconds"], ", loops" if side["loop"] else ""))
        for warning in warnings:
            _say(stream, "  warning: %s" % warning)
    return 0


# --- ledger ------------------------------------------------------------------

def cmd_ledger_add(args, stream):
    data, path = _manifest(args)
    record, link = actions.post(
        data, path, args.repo, args.cut, args.platform, posted=args.posted, url=args.url,
        hook=args.hook, fmt=args.format, sound=args.sound, record_id=args.id,
        utm_content=args.utm_content, notes=args.notes, replace=args.replace,
    )
    _say(stream, "recorded %s in %s" % (
        record["id"], _rel(args, manifest.path(data, "ledger", args.repo))))
    if link:
        _say(stream, "Steam link for this video:\n  %s" % link)
    return 0


def cmd_ledger_list(args, stream):
    data = _allowed(args, "ledger")
    records = ledger.load(manifest.path(data, "ledger", args.repo))
    if args.json:
        _say(stream, json.dumps(records, indent=2, sort_keys=True))
        return 0
    if not records:
        _say(stream, "the ledger is empty")
        return 0
    for r in sorted(records, key=lambda r: (r.get("posted") or "", r["id"])):
        _say(stream, "%s  %-30s %-15s %-10s %s" % (
            r.get("posted"), r["id"], r.get("platform"), r.get("shape"), r.get("hook")))
    return 0


def cmd_link(args, stream):
    data, _ = _manifest(args)
    steam = data.get("steam") or {}
    if not steam.get("app_id"):
        raise manifest.ManifestError("the manifest has no steam.app_id")
    record = ledger.find(ledger.load(manifest.path(data, "ledger", args.repo)), args.id)
    _say(stream, ledger.steam_link(steam["app_id"], record, steam.get("campaign")))
    return 0


# --- track -------------------------------------------------------------------

def cmd_track_youtube(args, stream):
    data, path = _manifest(args)
    if args.auth:
        manifest.require(data, "track", path)
        youtube_track.authorise(lambda text: _say(stream, text))
        _say(stream, "stored youtube-refresh-token in the credential store")
        return 0
    snaps = actions.youtube_refresh(data, path, args.repo)
    for snap in snaps:
        _say(stream, "%-30s views %-8s avg %s%%%s" % (
            snap["video"], snap.get("views", "-"),
            snap.get("average_view_percentage", "-"),
            "  (%s)" % snap["note"] if snap.get("note") else ""))
    _say(stream, "%d snapshot(s) appended to %s" % (
        len(snaps), _rel(args, manifest.path(data, "metrics", args.repo))))
    return 0


def cmd_track_steam(args, stream):
    data, path = _manifest(args)
    period = None
    if args.date_from or args.date_to:
        period = {"from": args.date_from, "to": args.date_to}
    snaps, _ = actions.steam_import(data, path, args.repo, args.export, period=period)
    known = {r.get("utm_content") or r["id"]
             for r in ledger.load(manifest.path(data, "ledger", args.repo))}
    for snap in snaps:
        _say(stream, "%-30s wishlists %-6s visits %s%s" % (
            snap["utm_content"], snap["wishlists"], snap.get("visits", "-"),
            "" if snap["utm_content"] in known else "  (in no ledger record)"))
    _say(stream, "%d snapshot(s) appended to %s" % (
        len(snaps), _rel(args, manifest.path(data, "metrics", args.repo))))
    return 0


def cmd_track_manual(args, stream):
    data, path = _manifest(args)
    actions.manual(
        data, path, args.repo, args.id, views=args.views,
        average_view_percentage=args.avg_percent,
        average_view_duration=args.avg_duration, likes=args.likes,
        comments=args.comments, shares=args.shares, wishlists=args.wishlists,
        note=args.note,
    )
    _say(stream, "appended a manual snapshot for %s to %s" % (
        args.id, _rel(args, manifest.path(data, "metrics", args.repo))))
    return 0


def cmd_track_reactions(args, stream):
    data, path = _manifest(args)
    failed = False
    for result in actions.read_reactions(data, path, args.repo, only=args.source):
        _say(stream, "%s: %d reaction(s) on %d video(s), %d new" % (
            result["source"], result["reactions"], len(result["videos"]), result["new"]))
        for vid, note in sorted(result["notes"].items()):
            _say(stream, "  %s: %s" % (vid, note))
        for vid, error in sorted(result["errors"].items()):
            _say(stream, "  %s could not be read: %s" % (vid, error))
        if result["error"]:
            _say(stream, "  it did not run: %s" % result["error"])
        failed = failed or bool(result["errors"] or result["error"])
    return 1 if failed else 0


def cmd_trail(args, stream):
    data = _allowed(args, "report")
    made = trail.build(data, args.repo, args.id, kind=args.kind)
    _say(stream, json.dumps(made, indent=2, sort_keys=True) if args.json else trail.render(made))
    return 0


def cmd_digest_brief(args, stream):
    data = _allowed(args, "report")
    _say(stream, digest.brief(data, args.repo, args.id).rstrip("\n"))
    return 0


def cmd_digest_add(args, stream):
    data, path = _manifest(args)
    try:
        raw = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8-sig").read()
        made = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise digest.DigestError("could not read %s as JSON: %s" % (args.file, exc))
    kept = digest.add(data, path, args.repo, args.id, made)
    _say(stream, "kept the digest of %s, from %d comment(s), until %s" % (
        args.id, kept["rests_on"]["comments"], (kept.get("keep_until") or "no set day")[:10]))
    return 0


def cmd_digest_show(args, stream):
    data = _allowed(args, "report")
    made = digest.latest(data, args.repo, args.id)
    _say(stream, digest.render(made) if made else "no digest of %s is kept" % args.id)
    return 0


# --- report ------------------------------------------------------------------

def cmd_report(args, stream):
    data = _allowed(args, "report")
    records = ledger.load(manifest.path(data, "ledger", args.repo))
    snaps = metrics.load(manifest.path(data, "metrics", args.repo))
    video_rows, shared, unmatched = report.rows(records, snaps)
    ranked = report.rank(video_rows, by=args.by)
    if args.json:
        _say(stream, json.dumps({"by": args.by, "groups": ranked, "videos": video_rows,
                                 "shared_links": shared, "unmatched": unmatched},
                                indent=2, sort_keys=True))
        return 0
    if not records:
        _say(stream, "the ledger is empty; nothing to rank")
        return 0
    _say(stream, report.render(ranked, args.by, shared, unmatched))
    return 0


# --- desk --------------------------------------------------------------------

def cmd_desk(args, stream):
    data, path = _manifest(args)
    if args.theme and not os.path.isfile(args.theme):
        raise manifest.ManifestError("the theme %s does not exist" % args.theme)
    made = desk.Desk(data, path, args.repo, theme=args.theme)

    def ready(server, url):
        _say(stream, "madreel desk for %s at %s (Ctrl+C stops it)" % (
            data.get("product_name") or _rel(args, args.repo), url))
        stream.flush()

    desk.serve(made, port=args.port, open_browser=args.open, ready=ready)
    return 0


# --- secret ------------------------------------------------------------------

def cmd_secret_set(args, stream):
    name = secrets.normalise(args.name)
    if sys.stdin is not None and not sys.stdin.isatty():
        value = sys.stdin.readline().rstrip("\r\n")
    else:
        value = getpass.getpass("value for %s (not shown): " % name)
    secrets.store_secret(name, value)
    _say(stream, "stored %s in the credential store" % name)
    return 0


def cmd_secret_get(args, stream):
    _say(stream, secrets.resolve(args.name))
    return 0


def cmd_secret_list(args, stream):
    names = set(secrets.KNOWN)
    if secrets.use_store():
        try:
            names.update(secrets.stored_names())
        except secrets.SecretError:
            pass
    for name in sorted(names):
        st = secrets.status(name)
        _say(stream, "%-24s %-6s %s" % (name, st["source"], secrets.KNOWN.get(name, "")))
    return 0


def cmd_secret_rm(args, stream):
    existed = secrets.delete_secret(args.name)
    _say(stream, ("removed %s" if existed else "%s was not stored") % secrets.normalise(args.name))
    return 0


def cmd_secret_doctor(args, stream):
    rep = secrets.backend_report()
    _say(stream, "backend      %s" % rep["backend"])
    _say(stream, "recommended  %s" % ("yes" if rep["recommended"] else "no"))
    if rep["note"]:
        _say(stream, "note         %s" % rep["note"])
    return 0 if rep["recommended"] else 1


# --- parser ------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="madreel",
        description="Cut marketing video from game builds and track which videos bring wishlists.",
    )
    parser.add_argument("--version", action="version", version="madreel %s" % __version__)
    parser.add_argument("--repo", default=os.getcwd(), help="the game repository (default: here)")
    parser.add_argument("--manifest", help="the manifest (default: <repo>/%s)" % manifest.DEFAULT_MANIFEST)
    verbs = parser.add_subparsers(dest="verb", metavar="verb")
    verbs.required = True

    verbs.add_parser("check", help="check the manifest and find ffmpeg and Godot").set_defaults(func=cmd_check)

    cap = verbs.add_parser("capture", help="record a scripted run with Godot's movie maker")
    cap.add_argument("run", help="a run named in the manifest")
    cap.set_defaults(func=cmd_capture)

    c = verbs.add_parser("cut", help="cut a capture to vertical and horizontal video")
    c.add_argument("capture")
    c.add_argument("--name", required=True, help="the cut's name, used in its file names")
    c.add_argument("--hook", required=True, help="the opening idea the video tests")
    c.add_argument("--format", help="the template it follows, such as pov or before-after")
    c.add_argument("--captions", help="captions, as .srt or madreel's plain text format")
    c.add_argument("--start", type=float, default=0.0, help="seconds into the capture")
    c.add_argument("--length", type=float, help="seconds of capture to use")
    c.add_argument("--shape", choices=("vertical", "horizontal", "both"), default="both")
    c.add_argument("--sound", help="a sound file to use in place of the game's sound")
    c.add_argument("--sound-name", help="what the ledger calls that sound")
    c.add_argument("--sound-start", type=float, default=0.0)
    c.add_argument("--fit", choices=("crop", "blur"), default="crop")
    c.add_argument("--focus", type=float, default=0.5,
                   help="where a crop is taken from, 0 left or top to 1 right or bottom")
    loop = c.add_mutually_exclusive_group()
    loop.add_argument("--loop", dest="loop", action="store_true", default=None,
                      help="loop the horizontal cut too")
    loop.add_argument("--no-loop", dest="loop", action="store_false",
                      help="do not loop the vertical cut")
    c.add_argument("--no-card", action="store_true", help="leave the end card off")
    c.set_defaults(func=cmd_cut)

    led = verbs.add_parser("ledger", help="the record of every video posted")
    led_actions = led.add_subparsers(dest="action", metavar="action")
    led_actions.required = True
    add = led_actions.add_parser("add", help="record a posted video")
    add.add_argument("--cut", required=True, help="the cut that was posted")
    add.add_argument("--platform", required=True, choices=sorted(ledger.PLATFORMS))
    add.add_argument("--url", help="where it is")
    add.add_argument("--posted", help="the date it went up (default: today)")
    add.add_argument("--hook")
    add.add_argument("--format")
    add.add_argument("--sound")
    add.add_argument("--id", help="the record id (default: <cut name>-<platform>)")
    add.add_argument("--utm-content", help="the utm_content its Steam link carries (default: the id)")
    add.add_argument("--notes")
    add.add_argument("--replace", action="store_true")
    add.set_defaults(func=cmd_ledger_add)
    lst = led_actions.add_parser("list", help="every record")
    lst.add_argument("--json", action="store_true")
    lst.set_defaults(func=cmd_ledger_list)

    link = verbs.add_parser("link", help="the tracked Steam link for one record")
    link.add_argument("id")
    link.set_defaults(func=cmd_link)

    tr = verbs.add_parser("track", help="read back views, watch time and wishlists")
    sources = tr.add_subparsers(dest="source", metavar="source")
    sources.required = True
    yt = sources.add_parser("youtube", help="the YouTube Data and Analytics APIs")
    yt.add_argument("--auth", action="store_true", help="run Google's consent flow once")
    yt.set_defaults(func=cmd_track_youtube)
    st = sources.add_parser("steam", help="read a Steamworks UTM export (.csv)")
    st.add_argument("export")
    st.add_argument("--from", dest="date_from")
    st.add_argument("--to", dest="date_to")
    st.set_defaults(func=cmd_track_steam)
    man = sources.add_parser("manual", help="type in numbers from a platform's own analytics")
    man.add_argument("id")
    man.add_argument("--views", type=int)
    man.add_argument("--avg-percent", type=float, help="average percentage viewed, 0-100")
    man.add_argument("--avg-duration", type=float, help="average view duration in seconds")
    man.add_argument("--likes", type=int)
    man.add_argument("--comments", type=int)
    man.add_argument("--shares", type=int)
    man.add_argument("--wishlists", type=int)
    man.add_argument("--note")
    man.set_defaults(func=cmd_track_manual)

    rea = sources.add_parser("reactions", help="what people said, from the manifest's sources")
    rea.add_argument("--source", help="read only this one")
    rea.set_defaults(func=cmd_track_reactions)

    tra = verbs.add_parser("trail", help="one cut or video from its build to its reactions")
    tra.add_argument("id", help="a ledger record's id, or a cut's name")
    tra.add_argument("--as", dest="kind", choices=trail.KINDS,
                     help="which it is, when a cut and a record share the name")
    tra.add_argument("--json", action="store_true")
    tra.set_defaults(func=cmd_trail)

    dig = verbs.add_parser("digest", help="what people said about a video, kept when the comments go")
    dig_actions = dig.add_subparsers(dest="action", metavar="action")
    dig_actions.required = True
    db = dig_actions.add_parser("brief", help="the rules, the shape and the comments, for a reader")
    db.add_argument("id")
    db.set_defaults(func=cmd_digest_brief)
    da = dig_actions.add_parser("add", help="check a digest and keep it")
    da.add_argument("id")
    da.add_argument("file", help="the digest as JSON, or - for stdin")
    da.set_defaults(func=cmd_digest_add)
    ds = dig_actions.add_parser("show", help="the newest digest of a video")
    ds.add_argument("id")
    ds.set_defaults(func=cmd_digest_show)

    rep = verbs.add_parser("report", help="rank hooks by wishlists per view")
    rep.add_argument("--by", choices=report.GROUPS, default="hook")
    rep.add_argument("--json", action="store_true")
    rep.set_defaults(func=cmd_report)

    dk = verbs.add_parser("desk", help="a local page to review cuts, record posts and read the numbers")
    dk.add_argument("--port", type=int, default=8766)
    dk.add_argument("--theme", help="a CSS file setting --desk-* properties")
    dk.add_argument("--open", action="store_true", help="open it in the browser")
    dk.set_defaults(func=cmd_desk)

    sec = verbs.add_parser("secret", help="credentials, kept in the OS credential store")
    kinds = sec.add_subparsers(dest="kind", metavar="action")
    kinds.required = True
    s = kinds.add_parser("set", help="store a value, read from stdin or a hidden prompt")
    s.add_argument("name")
    s.set_defaults(func=cmd_secret_set)
    g = kinds.add_parser("get", help="print a value")
    g.add_argument("name")
    g.set_defaults(func=cmd_secret_get)
    kinds.add_parser("list", help="names and where each resolves from").set_defaults(func=cmd_secret_list)
    r = kinds.add_parser("rm", help="delete a stored value")
    r.add_argument("name")
    r.set_defaults(func=cmd_secret_rm)
    kinds.add_parser("doctor", help="what holds the credentials").set_defaults(func=cmd_secret_doctor)
    return parser


def main(argv=None, stream=None):
    if stream is None:
        stream = sys.stdout
        # A comment can hold any character, and a Windows console or pipe may
        # not; print a stand-in rather than stop.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    args.repo = os.path.abspath(args.repo)
    try:
        return args.func(args, stream)
    except ERRORS as exc:
        _say(stream, "madreel: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
