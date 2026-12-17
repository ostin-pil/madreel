"""Every write madreel makes to a game repository after a cut, in one place.

The command line and the desk both call these, so the desk can never do what
the command line cannot, and a rule added here (a check, a refusal) holds for
both. Each function checks the manifest's `allow` list itself.
"""

import datetime
import os
import shutil

from . import journal, ledger, manifest, media, metrics, reactions, secrets
from .track import steam as steam_track
from .track import youtube as youtube_track


def post(data, path, repo, cut_file, platform, **fields):
    """Record a posted video from its cut. Returns (record, steam link or None).

    `fields` are ledger.from_cut's keywords (posted, url, hook, fmt, sound,
    record_id, utm_content, notes) plus `replace`.
    """
    manifest.require(data, "ledger", path)
    side = media.read_sidecar(cut_file)
    if not side or side.get("kind") != "cut":
        raise ledger.LedgerError(
            "%s has no cut sidecar beside it; record videos made by `madreel cut`" % cut_file)
    if side.get("sha256") and os.path.isfile(cut_file) and media.sha256(cut_file) != side["sha256"]:
        raise ledger.LedgerError("%s has changed since madreel cut it; cut it again" % cut_file)
    replace = fields.pop("replace", False)
    record = ledger.from_cut(side, platform, **fields)
    ledger.add(manifest.path(data, "ledger", repo), record, replace=replace)
    journal.append(data, repo, "post", record=record["id"], platform=platform,
                   shape=record["shape"], url=record.get("url"), posted=record["posted"],
                   hook=record.get("hook"), cut=record["cut"], replaced=replace or None)
    return record, steam_link(data, record)


def steam_link(data, record):
    steam = data.get("steam") or {}
    if not steam.get("app_id"):
        return None
    return ledger.steam_link(steam["app_id"], record, steam.get("campaign"))


def manual(data, path, repo, record_id, **values):
    """Append numbers typed in from a platform's own analytics."""
    manifest.require(data, "track", path)
    ledger.find(ledger.load(manifest.path(data, "ledger", repo)), record_id)
    snap = metrics.snapshot("manual", video=record_id, **values)
    metrics.append(manifest.path(data, "metrics", repo), [snap])
    _numbers(data, repo, "manual", [snap])
    return snap


def steam_import(data, path, repo, export, period=None, keep_copy=False, now=None):
    """Read a Steamworks UTM export and append its snapshots.

    With `keep_copy` the export is first copied beside the metrics file, under
    `steam/`, so the numbers can be traced to the file they came from. The desk
    does this, because the file it received lives only in a temporary folder.
    """
    manifest.require(data, "track", path)
    snaps = steam_track.read(export, period=period)
    kept = None
    if keep_copy:
        folder = os.path.join(os.path.dirname(manifest.path(data, "metrics", repo)), "steam")
        os.makedirs(folder, exist_ok=True)
        stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
        kept = os.path.join(folder, "utm-%s.csv" % stamp)
        shutil.copyfile(export, kept)
        for snap in snaps:
            snap["export"] = os.path.relpath(kept, repo).replace(os.sep, "/")
    metrics.append(manifest.path(data, "metrics", repo), snaps)
    _numbers(data, repo, "steam", snaps,
             export=os.path.relpath(kept, repo).replace(os.sep, "/") if kept else None)
    return snaps, kept


def youtube_refresh(data, path, repo, fetch=youtube_track.fetch):
    """Read YouTube for every YouTube record and append the snapshots."""
    manifest.require(data, "track", path)
    records = ledger.load(manifest.path(data, "ledger", repo))
    snaps = fetch(records)
    metrics.append(manifest.path(data, "metrics", repo), snaps)
    _numbers(data, repo, "youtube", snaps)
    return snaps


def read_reactions(data, path, repo, only=None):
    """Read every reaction source the manifest turns on, or the one named.

    Returns one result per source (see `reactions.refresh`), each with an
    `error` when the source itself could not run.
    """
    manifest.require(data, "track", path)
    names = list(reactions.configured(data))
    if not names:
        raise reactions.ReactionError(
            "%s turns on no reaction source; add a block like\n"
            "  reactions:\n    youtube-comments:" % path)
    if only and only not in names:
        raise reactions.ReactionError("%s does not turn on %r (it has: %s)"
                                      % (path, only, ", ".join(names)))
    records = ledger.load(manifest.path(data, "ledger", repo))
    out = []
    for name in [only] if only else names:
        try:
            result = reactions.refresh(data, repo, name, records)
            result["error"] = None
        except (reactions.ReactionError, secrets.SecretError) as exc:
            result = {"source": name, "videos": [], "reactions": 0, "new": 0, "notes": {},
                      "errors": {}, "error": str(exc)}
        # What was said stays out of the journal: it is committed, and a
        # reaction has a last day.
        if result["videos"]:
            journal.append(data, repo, "reactions", source=name, videos=sorted(result["videos"]),
                           failed=sorted(result["errors"]) or None)
        out.append(result)
    return out


def _numbers(data, repo, source, snaps, **extra):
    """One journal line for one read of numbers, naming the videos it covered."""
    videos = sorted({s.get("video") or s.get("utm_content") for s in snaps} - {None})
    journal.append(data, repo, "numbers", source=source, snapshots=len(snaps),
                   videos=videos, **extra)
