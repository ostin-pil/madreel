"""Metrics: snapshots of how each video is doing, appended and never edited.

Every `track` run appends one snapshot per video it read, so the file is a
history: views on the day after posting and a month later are both there. The
report reads the newest snapshot for each video and source.

Sources:
    youtube     the YouTube Data and Analytics APIs
    steam-utm   a Steamworks UTM export, keyed by utm_content, not by video
    manual      typed in by a person, for platforms with no usable API

Metric names are the same whatever the source:
    views, average_view_duration (seconds), average_view_percentage (0-100),
    likes, comments, shares, retention ([[elapsed ratio, audience watch ratio]...]),
    visits, wishlists
"""

import datetime
import io
import json
import os

FIELDS = (
    "views", "average_view_duration", "average_view_percentage", "likes",
    "comments", "shares", "retention", "relative_retention", "visits", "wishlists",
    "engaged_views",
)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def load(path):
    if not os.path.isfile(path):
        return []
    with io.open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def append(path, snapshots):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with io.open(path, "a", encoding="utf-8", newline="\n") as handle:
        for snap in snapshots:
            handle.write(json.dumps(snap, sort_keys=True, ensure_ascii=False) + "\n")
    return len(snapshots)


def snapshot(source, video=None, utm_content=None, fetched=None, **values):
    unknown = set(values) - set(FIELDS) - {"period", "platform_id", "note"}
    if unknown:
        raise ValueError("unknown metric(s): %s" % ", ".join(sorted(unknown)))
    snap = {"source": source, "fetched": fetched or now()}
    if video:
        snap["video"] = video
    if utm_content:
        snap["utm_content"] = utm_content
    snap.update({k: v for k, v in values.items() if v is not None})
    return snap


def latest(snapshots):
    """The newest value of each metric, per (source, video or utm_content).

    Merged field by field, oldest first, so an entry that carries only today's
    views keeps the wishlists and watch figures typed a week ago. `fetched` is
    the newest entry's time.
    """
    newest = {}
    for snap in sorted(snapshots, key=lambda s: s["fetched"]):
        key = (snap["source"], snap.get("video") or "utm:%s" % snap.get("utm_content"))
        merged = newest.setdefault(key, {})
        merged.update({k: v for k, v in snap.items() if v is not None})
        if "note" not in snap:
            merged.pop("note", None)  # a note belongs to the entry that carried it
    return newest
