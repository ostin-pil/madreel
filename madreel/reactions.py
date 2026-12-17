"""Reactions: what people said about a posted video, read by plugins.

A source is a plugin, found through the Python entry point `madreel.reactions`,
so it can live in a package of its own. A game's manifest turns each one on by
name, with its settings:

    reactions:
      youtube-comments: {max_threads: 500}

Installing a plugin runs nothing, and a name in a manifest runs nothing that is
not installed. madreel registers one source itself, `youtube-comments`.

What an entry point names is an object with:

    keep_days          how long a reaction may be kept without being read again,
                       or None for no limit
    wants(record)      whether this source can read this ledger record
    read(record, settings)
                       a list of reactions, newest first or in any order. Raise
                       `Gone` when there is nothing to read any more (comments
                       turned off, the video deleted).

and a reaction is a dict of the fields in `FIELDS`. `id`, `at` and `text` are
required. A name is not a field, on purpose: a reaction says what was said and
links to where, and madreel keeps no list of who said it.

**A read replaces, it does not append.** madreel keeps one file per source,
`<paths.reactions>/<source>.jsonl`, holding what the platform held when it was
last read. So a comment its author deleted goes from here at the next read, and
an edited one changes. `first_seen` survives, so a new reaction can be told
from an old one.

**A reaction has a last day.** Each carries `keep_until`, from its source's
`keep_days`, and one that is past it is deleted from the file the next time
madreel opens it. The folder gets a `.gitignore`, because git would keep every
version for ever, whatever this file deletes.
"""

import datetime
import json
import os
import re
import threading
from importlib import metadata

from . import manifest, secrets

GROUP = "madreel.reactions"
REQUIRED = ("id", "at", "text")
FIELDS = REQUIRED + (
    "url",      # where it is, so the person can be answered there
    "likes",
    "replies",  # how many answers it has
    "parent",   # the id of the reaction it answers
    "own",      # true when the video's own channel wrote it
)
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
IGNORE = ("# Written by madreel. What people said about a video is kept only as long as its\n"
          "# platform allows, and git would keep it for ever.\n"
          "/*.jsonl\n")

_LOCK = threading.RLock()


class ReactionError(Exception):
    pass


class Gone(Exception):
    """Raised by a source when a video has nothing to read any more."""


def installed():
    """{name: entry point} for every source on this machine, not yet loaded."""
    return {e.name: e for e in metadata.entry_points(group=GROUP)}


def source(name):
    found = installed()
    if name not in found:
        raise ReactionError(
            "the manifest turns on the reaction source %r, which is not installed here "
            "(installed: %s)" % (name, ", ".join(sorted(found)) or "none"))
    try:
        made = found[name].load()
    except Exception as exc:
        raise ReactionError("the reaction source %r did not load: %s: %s"
                            % (name, type(exc).__name__, exc))
    for wanted in ("wants", "read"):
        if not callable(getattr(made, wanted, None)):
            raise ReactionError("the reaction source %r has no %s()" % (name, wanted))
    return made


def configured(data):
    """{name: settings} for the sources this manifest turns on."""
    return {name: dict(settings or {}) for name, settings in (data.get("reactions") or {}).items()}


# --- what is kept ----------------------------------------------------------------

def folder(data, repo):
    return manifest.path(data, "reactions", repo)


def _now(now=None):
    return now or datetime.datetime.now(datetime.timezone.utc)


def _expired(item, now):
    until = item.get("keep_until")
    return bool(until) and datetime.datetime.fromisoformat(until) <= now


def load(data, repo, name, now=None):
    """One source's reactions. Any past its last day is deleted from the file."""
    path = os.path.join(folder(data, repo), name + ".jsonl")
    with _LOCK:
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as handle:
            items = [json.loads(line) for line in handle if line.strip()]
        kept = [i for i in items if not _expired(i, _now(now))]
        if len(kept) != len(items):
            _save(data, repo, name, kept)
        return kept


def load_all(data, repo, now=None):
    """Every kept reaction, whether or not its source is still turned on."""
    where = folder(data, repo)
    out = []
    if os.path.isdir(where):
        for entry in sorted(os.listdir(where)):
            stem, ext = os.path.splitext(entry)
            if ext == ".jsonl" and NAME.match(stem):
                out += load(data, repo, stem, now=now)
    return out


def _save(data, repo, name, items):
    where = folder(data, repo)
    os.makedirs(where, exist_ok=True)
    ignore = os.path.join(where, ".gitignore")
    if not os.path.exists(ignore):
        with open(ignore, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(IGNORE)
    path = os.path.join(where, name + ".jsonl")
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        for item in sorted(items, key=lambda i: (i["video"], i["at"], i["id"])):
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temp, path)


# --- reading ---------------------------------------------------------------------

def _checked(name, record, items, fetched, until, seen):
    out = {}
    for item in items:
        unknown = set(item) - set(FIELDS)
        if unknown:
            raise ReactionError("%s returned unknown field(s): %s" % (name, ", ".join(sorted(unknown))))
        missing = [f for f in REQUIRED if not isinstance(item.get(f), str)]
        if missing or not item["id"]:
            raise ReactionError("%s returned a reaction without %s"
                                % (name, " or ".join(missing or ["id"])))
        try:
            at = datetime.datetime.fromisoformat(item["at"].replace("Z", "+00:00"))
        except ValueError:
            raise ReactionError("%s returned a reaction at %r, which is not a time" % (name, item["at"]))
        if at.tzinfo is None:
            raise ReactionError("%s returned a time without its offset: %r" % (name, item["at"]))
        made = {k: v for k, v in item.items() if v is not None}
        made.update(source=name, video=record["id"], fetched=fetched,
                    first_seen=seen.get(item["id"], fetched))
        if until:
            made["keep_until"] = until
        out[item["id"]] = made
    return list(out.values())


def refresh(data, repo, name, records, now=None, made=None):
    """Read one source for every record it wants, and keep what it returned.

    Returns {"source", "videos", "reactions", "new", "notes", "errors"}. One
    video that fails keeps what was known about it and is named in `errors`;
    the others are still read.
    """
    made = made or source(name)
    settings = configured(data).get(name, {})
    moment = _now(now)
    fetched = moment.isoformat(timespec="seconds")
    days = getattr(made, "keep_days", None)
    until = ((moment + datetime.timedelta(days=days)).isoformat(timespec="seconds")
             if days is not None else None)
    result = {"source": name, "videos": [], "reactions": 0, "new": 0, "notes": {}, "errors": {}}
    for record in records:
        if not made.wants(record):
            continue
        vid = record["id"]
        try:
            items, note = made.read(record, settings), None
        except Gone as exc:
            items, note = [], str(exc)
        except secrets.SecretError:  # it would fail the same way for every video
            raise
        except Exception as exc:  # a plugin's failure is named, and stops nothing else
            result["errors"][vid] = str(exc) or type(exc).__name__
            continue
        with _LOCK:
            known = load(data, repo, name, now=moment)
            seen = {i["id"]: i["first_seen"] for i in known if i["video"] == vid}
            try:
                fresh = _checked(name, record, items, fetched, until, seen)
            except ReactionError as exc:
                result["errors"][vid] = str(exc)
                continue
            _save(data, repo, name, [i for i in known if i["video"] != vid] + fresh)
        result["videos"].append(vid)
        result["reactions"] += len(fresh)
        result["new"] += sum(1 for i in fresh if i["id"] not in seen)
        if note:
            result["notes"][vid] = note
    return result
