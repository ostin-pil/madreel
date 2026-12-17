"""History: everything madreel did in a game repository, newest first.

Built from the journal, and from what the journal does not cover: a capture,
a cut version, a posted record or a read of numbers made before the journal
existed is found from its sidecar, its ledger record or its snapshot, and
marked `found`. So an older repository has a history from its first day, and
a deleted journal loses who and how, never what.

Each row carries `facets` (cut, hook, platform, run, build, version) for the
desk's filters, a `title` in words, and a `link` to the desk screen that
shows the item.
"""

import datetime
import os

from . import journal, ledger, manifest, media, metrics, versions


def _when(text, fallback=None):
    """An aware datetime from an ISO date or time; naive means local time."""
    if not text:
        return fallback
    try:
        value = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        try:
            value = datetime.datetime.strptime(str(text)[:10], "%Y-%m-%d")
        except ValueError:
            return fallback
    if value.tzinfo is None:
        value = value.astimezone()
    return value


def _mtime(path):
    return datetime.datetime.fromtimestamp(os.path.getmtime(path)).astimezone()


def _commit(build):
    return ((build or {}).get("commit") or "")[:12] or None


def _row(at, kind, title, link=None, found=False, event=None, **facets):
    return {
        "at": at.isoformat(timespec="seconds") if at else None,
        "kind": kind, "title": title, "link": link, "found": found,
        "by": (event or {}).get("by"), "madreel": (event or {}).get("madreel"),
        "facets": {k: v for k, v in facets.items() if v not in (None, "", [])},
        "event": event,
    }


def build(data, repo):
    events = journal.load(journal.location(data, repo))
    records = ledger.load(manifest.path(data, "ledger", repo))
    cut_of = {r["id"]: r for r in records}
    rows = []

    seen_captures, seen_cuts, seen_posts = set(), set(), set()
    first = None
    for e in events:
        at = _when(e.get("at"))
        if at and (first is None or at < first):
            first = at
        kind = e.get("kind")
        if kind == "capture":
            seen_captures.add(e.get("sha256"))
            rows.append(_row(at, kind, "captured %s" % e.get("file"), "#capture", event=e,
                             run=e.get("run"), build=_commit(e.get("build"))))
        elif kind == "cut":
            seen_cuts.add((e.get("name"), e.get("version")))
            shapes = ", ".join(f.get("shape") for f in e.get("files") or [])
            source = e.get("source") or {}
            rows.append(_row(at, kind, "cut %s v%s (%s)" % (e.get("name"), e.get("version"), shapes),
                             "#versions/%s" % e.get("name"), event=e, cut=e.get("name"),
                             version=e.get("version"), hook=e.get("hook"),
                             run=source.get("run"), build=_commit(source.get("build"))))
        elif kind == "post":
            seen_posts.add(e.get("record"))
            cut = e.get("cut") or {}
            rows.append(_row(at, kind, "posted %s to %s" % (e.get("record"), e.get("platform")),
                             "#video/%s" % e.get("record"), event=e, cut=cut.get("name"),
                             version=cut.get("version"), hook=e.get("hook"),
                             platform=e.get("platform"), run=cut.get("run")))
        elif kind == "numbers":
            vids = e.get("videos") or []
            rows.append(_row(at, kind, "read %s numbers for %d video(s)" % (e.get("source"), len(vids)),
                             "#ledger", event=e, platform=_platforms(vids, cut_of),
                             cut=_cuts(vids, cut_of), source=e.get("source")))
        elif kind == "reactions":
            vids = e.get("videos") or []
            rows.append(_row(at, kind, "read %s for %d video(s)" % (e.get("source"), len(vids)),
                             "#trail/video/%s" % vids[0] if len(vids) == 1 else "#trail", event=e,
                             platform=_platforms(vids, cut_of), cut=_cuts(vids, cut_of),
                             source=e.get("source")))
        elif kind == "digest":
            vids = [e.get("record")]
            rows.append(_row(at, kind, "digest of %s, from %s comment(s)" % (
                e.get("record"), e.get("comments")), "#trail/video/%s" % e.get("record"),
                event=e, platform=_platforms(vids, cut_of), cut=_cuts(vids, cut_of)))
        elif kind == "job":
            rows.append(_row(at, kind, "%s: %s" % (e.get("label"), e.get("state")), None, event=e))
        else:
            rows.append(_row(at, kind or "unreadable", "a journal line madreel could not read",
                             None, event=e))

    # What happened before the journal, or without it.
    folder = manifest.path(data, "captures", repo)
    if os.path.isdir(folder):
        for entry in sorted(os.listdir(folder)):
            path = os.path.join(folder, entry)
            side = media.read_sidecar(path) if os.path.isfile(path) else None
            if not side or side.get("kind") != "capture" or entry.endswith(".json"):
                continue
            if side.get("sha256") in seen_captures:
                continue
            rows.append(_row(_when(side.get("captured"), _mtime(path)), "capture",
                             "captured %s" % entry, "#capture", found=True, event=side,
                             run=side.get("run"), build=_commit(side.get("build"))))

    cuts = manifest.path(data, "cuts", repo)
    for name in _cut_names(cuts):
        for v in versions.versions(cuts, name):
            if (name, v["version"]) in seen_cuts:
                continue
            sides = [s["side"] for s in v["shapes"].values()]
            paths = [s["path"] for s in v["shapes"].values()]
            side = sides[0]
            source = side.get("source") or {}
            rows.append(_row(_when(side.get("made"), _mtime(paths[0])), "cut",
                             "cut %s v%d (%s)" % (name, v["version"],
                                                   ", ".join(s for s in versions.SHAPES if s in v["shapes"])),
                             "#versions/%s" % name, found=True, event=side, cut=name,
                             version=v["version"], hook=side.get("hook"), run=source.get("run"),
                             build=_commit(source.get("build"))))

    for r in records:
        if r["id"] in seen_posts:
            continue
        cut = r.get("cut") or {}
        rows.append(_row(_when(r.get("posted")), "post",
                         "posted %s to %s" % (r["id"], r.get("platform")),
                         "#video/%s" % r["id"], found=True, event=r, cut=cut.get("name"),
                         version=cut.get("version"), hook=r.get("hook"),
                         platform=r.get("platform"), run=cut.get("run")))

    # Numbers have no key to match a journal line by, so a read counts as found
    # when it came before the journal's first line.
    groups = {}
    for snap in metrics.load(manifest.path(data, "metrics", repo)):
        at = _when(snap.get("fetched"))
        if first is not None and (at is None or at >= first):
            continue
        groups.setdefault((snap.get("source"), snap.get("fetched")), []).append(snap)
    for (source, fetched), snaps in groups.items():
        vids = sorted({s.get("video") or s.get("utm_content") for s in snaps} - {None})
        rows.append(_row(_when(fetched), "numbers",
                         "read %s numbers for %d video(s)" % (source, len(vids)), "#ledger",
                         found=True, event={"source": source, "videos": vids},
                         platform=_platforms(vids, cut_of), cut=_cuts(vids, cut_of),
                         source=source))

    # Times are to the second, so ties are common: the journal's own order
    # breaks them, later lines first, and found rows sit below journal rows.
    far = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    order = {id(r): i for i, r in enumerate(rows)}
    rows.sort(key=lambda r: (_when(r["at"], far), not r["found"], order[id(r)]), reverse=True)
    return rows


def _cut_names(cuts):
    names = set()
    if os.path.isdir(cuts):
        for entry in os.listdir(cuts):
            if entry.endswith(".mp4") and not entry.startswith("."):
                side = media.read_sidecar(os.path.join(cuts, entry))
                if side and side.get("kind") == "cut" and side.get("name"):
                    names.add(side["name"])
        hist = os.path.join(cuts, versions.HISTORY)
        if os.path.isdir(hist):
            names.update(n for n in os.listdir(hist) if os.path.isdir(os.path.join(hist, n)))
    return sorted(names)


def _platforms(videos, records):
    return sorted({records[v]["platform"] for v in videos if v in records})


def _cuts(videos, records):
    return sorted({(records[v].get("cut") or {}).get("name") for v in videos if v in records} - {None})
