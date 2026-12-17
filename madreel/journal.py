"""The journal: one line for everything madreel did in a game repository.

    marketing/journal.jsonl   (paths.journal)

Append-only JSON lines. A capture made, a cut version made, a post recorded,
numbers read, reactions read (which videos, never what was said), and a desk job that failed or was cancelled each add one event.
Every event carries when (`at`, local time with its offset), which madreel
(`madreel`, the version), and from where (`by`: `cli` or `desk`), and the
hashes that tie it to what it was made from. The desk's History screen reads
it, and so can anyone with `jq`.

The journal records; it never decides. A capture, a cut or a post that
happened without a journal line (made before the journal existed, or with the
file deleted) is still found by `history`, from its sidecar or its record.
"""

import datetime
import json
import os

from . import __version__, manifest

KINDS = ("capture", "cut", "post", "numbers", "reactions", "digest", "job")

_actor = {"by": "cli"}


def set_actor(by):
    """Who writes the events of this process: `cli` or `desk`."""
    _actor["by"] = by


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def event(kind, **fields):
    if kind not in KINDS:
        raise ValueError("unknown journal event %r" % kind)
    out = {"at": now(), "kind": kind, "by": _actor["by"], "madreel": __version__}
    out.update({k: v for k, v in fields.items() if v is not None})
    return out


def location(data, repo):
    return manifest.path(data, "journal", repo)


def append(data, repo, kind, **fields):
    """Write one event and return it."""
    made = event(kind, **fields)
    path = location(data, repo)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(made, ensure_ascii=False, sort_keys=True) + "\n")
    return made


def load(path):
    """Every event, in the order written. A line that does not parse is kept
    as an event of its own, so a damaged journal is seen and never hidden."""
    if not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except ValueError:
                item = {"kind": "unreadable", "line": number, "text": line.strip()[:200]}
            if isinstance(item, dict):
                out.append(item)
    return out
