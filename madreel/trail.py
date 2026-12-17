"""The trail of one cut or one posted video, from its build to its reactions.

    madreel trail pov-01            a cut: all its versions, everywhere it went
    madreel trail pov-01-tiktok     one posted video, and the version it posted

Oldest first: the game's commit, the capture, the cut versions, the posts, each
read of its numbers with what changed since the one before, and what people
said, a day at a time. The desk's Trail screen shows the same steps.

Nothing is stored for it. Each step is put together from what already exists:
the cut's sidecar, the journal, the ledger, the metrics and the reactions. A
step whose file is not on this machine is still shown, from the ledger record,
and marked `missing`.

What made something always stands above it. A post carries a date and no time,
a commit may be amended after a capture, and a clock can be wrong, so where a
time would put a step before what it was made from, the order wins.
"""

import os
import re
import subprocess
import unicodedata

from . import digest, history, journal, ledger, manifest, media, metrics, reactions, versions

KINDS = ("cut", "video")
COMMIT = re.compile(r"^[0-9a-fA-F]{7,64}$")
RANK = {"build": 0, "capture": 1, "cut": 2, "post": 3, "numbers": 4, "reactions": 5,
        "digest": 6}
# A retention curve is a chart, and a trail is a list.
NUMBERS = tuple(f for f in metrics.FIELDS if f not in ("retention", "relative_retention"))
WORDS = {"average_view_duration": "average duration (s)", "average_view_percentage": "average viewed %",
         "engaged_views": "engaged views"}


class TrailError(Exception):
    pass


def _local(text):
    at = history._when(text)
    return at.astimezone() if at else None


def _commit(repo, commit):
    """(time, subject) of a commit in the game's repository, if it has it."""
    if not COMMIT.match(str(commit or "")):
        return None, None
    try:
        done = subprocess.run(["git", "-C", repo, "show", "-s", "--format=%cI%n%s", commit, "--"],
                              capture_output=True, encoding="utf-8", errors="replace")
    except OSError:
        return None, None
    lines = (done.stdout or "").splitlines()
    if done.returncode != 0 or not lines:
        return None, None
    return _local(lines[0]), lines[1] if len(lines) > 1 else None


def _step(kind, at, order, title, **fields):
    out = {"kind": kind, "at": at.isoformat(timespec="seconds") if at else None, "title": title,
           "_order": (order or at, RANK[kind])}
    out.update({k: v for k, v in fields.items() if v not in (None, [], {})})
    return out


def build(data, repo, ident, kind=None):
    """{"id", "kind", "hook", "videos", "steps"} for a cut's name or a record's id."""
    records = ledger.load(manifest.path(data, "ledger", repo))
    cuts = manifest.path(data, "cuts", repo)
    events = journal.load(journal.location(data, repo))
    known = (versions.versions(cuts, ident) if manifest.RUN_NAME.match(ident or "") else [])
    from_cut = [r for r in records if (r.get("cut") or {}).get("name") == ident]
    the_record = [r for r in records if r["id"] == ident]
    if kind not in KINDS + (None,):
        raise TrailError("a trail is of a cut or a video, not %r" % kind)
    if kind is None:
        kind = "cut" if known or from_cut else "video"
    if kind == "cut":
        if not known and not from_cut:
            raise TrailError("there is no cut named %r" % ident)
        name, mine, wanted = ident, from_cut, None
    else:
        if not the_record:
            raise TrailError("no cut and no ledger record is called %r" % ident)
        mine = the_record
        cut = mine[0].get("cut") or {}
        name, wanted = cut.get("name"), cut.get("version") or 1
        known = [v for v in versions.versions(cuts, name) if v["version"] == wanted] if name else []

    steps = []
    made_at = _cut_steps(repo, events, name, known, mine, steps)
    _post_steps(events, mine, made_at, steps)
    _number_steps(data, repo, records, mine, steps)
    _reaction_steps(data, repo, mine, steps)
    _digest_steps(data, repo, mine, steps)

    far = max((s["_order"][0] for s in steps if s["_order"][0]), default=None)
    steps.sort(key=lambda s: (s["_order"][0] or far, s["_order"][1]) if far else s["_order"][1])
    for step in steps:
        del step["_order"]
    hooks = [v["shapes"][s]["side"].get("hook") for v in known for s in v["shapes"]]
    hooks += [r.get("hook") for r in mine]
    return {
        "id": ident, "kind": kind, "cut": name,
        "hook": next((h for h in reversed(hooks) if h), None),
        "videos": [{"id": r["id"], "platform": r.get("platform"), "url": r.get("url")}
                   for r in mine],
        "steps": steps,
    }


def _cut_steps(repo, events, name, known, mine, steps):
    """The builds, captures and cut versions. Returns {version: when it was cut}."""
    captured = {e.get("sha256"): e for e in events if e.get("kind") == "capture"}
    cuts = {}
    for v in known:
        shapes = [s for s in versions.SHAPES if s in v["shapes"]]
        first = v["shapes"][shapes[0]]
        cuts[v["version"]] = {
            "at": _local(first["side"].get("made")) or history._mtime(first["path"]),
            "hook": first["side"].get("hook"), "by": first["side"].get("by"),
            "source": first["side"].get("source") or {}, "shapes": shapes, "missing": None}
    # Posted from a version whose file is not here: the journal or the record knows it.
    for r in mine:
        cut = r.get("cut") or {}
        number = cut.get("version") or 1
        if not cut.get("name") or number in cuts:
            continue
        told = next((e for e in events if e.get("kind") == "cut" and e.get("name") == name
                     and e.get("version") == number), {})
        cuts[number] = {
            "at": _local(told.get("at")), "hook": told.get("hook") or r.get("hook"),
            "by": told.get("by"), "missing": True,
            "source": told.get("source") or {"run": cut.get("run"), "build": r.get("build")},
            "shapes": [f.get("shape") for f in told.get("files") or []] or [r.get("shape")]}

    takes, commits = {}, {}
    posted = [p for p in (_local(r.get("posted")) for r in mine) if p]
    for number, c in sorted(cuts.items()):
        # A cut nobody timed stands just above the first post.
        order = c["at"] or (min(posted) if posted else None)
        c["order"] = order
        steps.append(_step("cut", c["at"], order, "cut %s v%d (%s)" % (name, number, ", ".join(c["shapes"])),
                           version=number, hook=c["hook"], by=c["by"], missing=c["missing"],
                           link="#versions/%s" % name))
        source = c["source"]
        if not source:
            continue
        key = source.get("sha256") or source.get("file") or source.get("run")
        take = takes.setdefault(key, {"source": source, "cuts": []})
        take["cuts"].append(order)

    for key, take in takes.items():
        source = take["source"]
        event = captured.get(source.get("sha256")) or {}
        path = os.path.join(repo, source["file"]) if source.get("file") else None
        here = bool(path and os.path.isfile(path))
        side = (media.read_sidecar(path) if path else None) or {}
        at = _local(side.get("captured") or event.get("at"))
        before = [c for c in take["cuts"] if c]
        order = min([t for t in [at] + before if t], default=None)
        made_from = source.get("build") or {}
        what = os.path.basename(source["file"]) if source.get("file") else "a take not on this machine"
        steps.append(_step("capture", at, order, "captured %s" % what, run=source.get("run"),
                           missing=None if here else True, link="#capture",
                           note=None if made_from.get("commit") else "its build was not recorded"))
        if made_from.get("commit"):
            entry = commits.setdefault(made_from["commit"], {"dirty": False, "before": []})
            entry["dirty"] = entry["dirty"] or bool(made_from.get("dirty"))
            entry["before"].append(order)
    for commit, entry in commits.items():
        at, subject = _commit(repo, commit)
        order = min([t for t in [at] + entry["before"] if t], default=None)
        steps.append(_step("build", at, order, "build %s" % commit[:12], subject=subject,
                           note="with changes not committed" if entry["dirty"] else None))
    return {n: c["order"] for n, c in cuts.items()}


def _post_steps(events, mine, made_at, steps):
    for r in mine:
        day = _local(r.get("posted"))
        cut = r.get("cut") or {}
        # The journal knows the minute, when the post was recorded the day it went up.
        told = [_local(e.get("at")) for e in events
                if e.get("kind") == "post" and e.get("record") == r["id"]
                and e.get("posted") == r.get("posted")]
        told = [t for t in told if t and day and t.date() == day.date()]
        made = made_at.get(cut.get("version") or 1)
        order = told[-1] if told else day
        if made and (order is None or order < made):
            order = made
        steps.append(_step("post", told[-1] if told else day, order,
                           "posted %s to %s" % (r["id"], r.get("platform")), video=r["id"],
                           version=cut.get("version") or 1, url=r.get("url"),
                           day_only=None if told else True, link="#video/%s" % r["id"],
                           note=r.get("notes")))


def _number_steps(data, repo, records, mine, steps):
    sharing = {}
    for r in records:
        sharing.setdefault(r.get("utm_content") or r["id"], []).append(r["id"])
    ids = {r["id"] for r in mine}
    links = {r.get("utm_content") or r["id"] for r in mine}
    last = {}
    snaps = metrics.load(manifest.path(data, "metrics", repo))
    for snap in sorted(snaps, key=lambda s: s["fetched"]):
        utm = snap.get("utm_content")
        if snap.get("video") not in ids and utm not in links:
            continue
        shared = sharing.get(utm, []) if utm else []
        video = snap.get("video") or (shared[0] if len(shared) == 1 else None)
        values = {k: snap[k] for k in NUMBERS if snap.get(k) is not None}
        before = last.setdefault((snap["source"], snap.get("video") or utm), {})
        change = {k: round(v - before[k], 2) for k, v in values.items() if k in before}
        before.update(values)
        at = _local(snap["fetched"])
        title = ("numbers for %s from %s" % (video, snap["source"]) if video else
                 "numbers for the link %s, shared by %s" % (utm, ", ".join(shared)))
        steps.append(_step("numbers", at, at, title, video=video, source=snap["source"],
                           values=values, change=change, note=snap.get("note")))


def _reaction_steps(data, repo, mine, steps):
    """One step for each day somebody said something about a video."""
    ids = {r["id"] for r in mine}
    days = {}
    for item in reactions.load_all(data, repo):
        if item["video"] in ids:
            at = _local(item["at"])
            days.setdefault((at.date(), item["video"], item["source"]), []).append((at, item))
    for (_, video, source), found in days.items():
        found.sort(key=lambda pair: (pair[0], pair[1]["id"]))
        items = [dict({k: i[k] for k in reactions.FIELDS if k in i},
                      at=at.isoformat(timespec="seconds")) for at, i in found]
        steps.append(_step("reactions", found[0][0], found[0][0],
                           "%d reaction%s on %s from %s" % (len(items), "" if len(items) == 1 else "s", video, source),
                           video=video, source=source, items=items))


def _digest_steps(data, repo, mine, steps):
    """A digest stays when the comments it was made from have gone."""
    ids = {r["id"] for r in mine}
    for made in digest.load(data, repo):
        if made["video"] in ids:
            at = _local(made["at"])
            steps.append(_step("digest", at, at, "digest of %s, from %d comment(s)" % (
                made["video"], made["rests_on"]["comments"]), video=made["video"],
                digest={k: v for k, v in made.items() if k not in ("video", "keep_until")}))


# --- the terminal ----------------------------------------------------------------

def plain(text):
    """One line with nothing in it that can steer a terminal.

    The text is a stranger's. Control characters (an escape sequence starts
    with one) and the marks that reverse reading order become spaces.
    """
    out = "".join(" " if unicodedata.category(c) == "Cc" or c in "\u2028\u2029"
                  or "\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069" else c
                  for c in str(text))
    return " ".join(out.split())


def _number(value):
    return "{:,}".format(value) if isinstance(value, int) else "%g" % value


def _values(step):
    parts = []
    for key, value in step.get("values", {}).items():
        text = "%s %s" % (WORDS.get(key, key), _number(value))
        change = step.get("change", {}).get(key)
        if change:
            text += " (%s%s)" % ("+" if change > 0 else "", _number(change))
        parts.append(text)
    return ", ".join(parts)


def render(made):
    lines = ["%s, a %s%s" % (made["id"], made["kind"],
                             ", hook %s" % plain(made["hook"]) if made["hook"] else "")]
    for step in made["steps"]:
        at = step["at"]
        when = "no time" if not at else at[:10] if step.get("day_only") else at[:16].replace("T", " ")
        lines.append("%-16s  %s%s" % (
            when, plain(step["title"]),
            "  (its file is not on this machine)" if step.get("missing") else ""))
        under = [step.get("subject"), step.get("url"), _values(step), step.get("note")]
        lines += [" " * 20 + plain(text) for text in under if text]
        if step.get("digest"):
            lines += [" " * 20 + line for line in digest.render(
                dict(step["digest"], video=step["video"])).splitlines()[1:]]
        for item in step.get("items", []):
            extra = ["you" if item.get("own") else None, "a reply" if item.get("parent") else None,
                     "%s like%s" % (item["likes"], "" if item["likes"] == 1 else "s")
                     if item.get("likes") else None]
            extra = ", ".join(e for e in extra if e)
            lines.append(" " * 20 + "%s  %s%s" % (item["at"][11:16], plain(item["text"]),
                                                  "  [%s]" % extra if extra else ""))
    if not any(s["kind"] == "post" for s in made["steps"]):
        lines.append("Not posted yet.")
    return "\n".join(lines)
