"""The ledger: one record for every video posted, in the game repository.

A JSONL file, one record a line, sorted by id when written so a diff shows the
change and nothing else. A record says what went out (hook, format, shape,
sound, the cut and the build it came from), where (platform, URL, date), and
which `utm_content` its Steam link carries, which is how tracked wishlists find
their way back to it.

A record is written from a cut's sidecar, so the facts about the video are
copied from what made it rather than typed again. Paths on the machine are left
out on purpose: the ledger is committed.
"""

import datetime
import io
import json
import os
import re
from urllib.parse import parse_qs, urlencode, urlsplit

PLATFORMS = {
    # platform: shapes it takes
    "tiktok": ("vertical",),
    "youtube-shorts": ("vertical",),
    "instagram": ("vertical",),
    "youtube": ("vertical", "horizontal"),
    "steam": ("horizontal",),
    "other": ("vertical", "horizontal"),
}

ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TIKTOK_ID = re.compile(r"/video/(\d+)")


class LedgerError(Exception):
    pass


def load(path):
    if not os.path.isfile(path):
        return []
    records = []
    with io.open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except ValueError as exc:
                raise LedgerError("%s line %d: %s" % (path, number, exc))
    return records


def save(path, records):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        for item in sorted(records, key=lambda r: r["id"]):
            handle.write(json.dumps(item, sort_keys=True, ensure_ascii=False) + "\n")


def platform_id(platform, url):
    """The platform's own id for a video, read from its URL, or None."""
    if not url:
        return None
    split = urlsplit(url)
    host = split.netloc.lower()
    if platform.startswith("youtube") or "youtu" in host:
        candidate = None
        if host.endswith("youtu.be"):
            candidate = split.path.strip("/").split("/")[0]
        elif "/shorts/" in split.path or "/live/" in split.path:
            candidate = split.path.rstrip("/").split("/")[-1]
        else:
            candidate = (parse_qs(split.query).get("v") or [None])[0]
        return candidate if candidate and YOUTUBE_ID.match(candidate) else None
    if platform == "tiktok":
        match = TIKTOK_ID.search(split.path)
        return match.group(1) if match else None
    return None


def check(record):
    problems = []
    if not ID.match(record.get("id") or ""):
        problems.append("id %r: use lower-case letters, digits, dash and underscore"
                        % record.get("id"))
    platform = record.get("platform")
    if platform not in PLATFORMS:
        problems.append("platform %r is not one of: %s" % (platform, ", ".join(PLATFORMS)))
    elif record.get("shape") not in PLATFORMS[platform]:
        problems.append("a %s video goes to %s, which takes %s"
                        % (record.get("shape"), platform, " or ".join(PLATFORMS[platform])))
    if not DATE.match(record.get("posted") or ""):
        problems.append("posted must be a date like 2026-12-15")
    if not record.get("hook"):
        problems.append("every video needs a hook, or the report cannot rank it")
    url = record.get("url")
    if url and urlsplit(url).scheme not in ("http", "https"):
        problems.append("url %r is not a web address" % url)
    if platform in ("youtube", "youtube-shorts") and url and not record.get("platform_id"):
        problems.append("no YouTube video id could be read from %s" % url)
    return problems


def from_cut(side, platform, posted=None, url=None, hook=None, fmt=None, sound=None,
             record_id=None, utm_content=None, notes=None):
    """A record built from a cut's sidecar plus what only the poster knows."""
    posted = posted or datetime.date.today().isoformat()
    record_id = record_id or "%s-%s" % (side["name"], platform)
    source = side.get("source") or {}
    record = {
        "id": record_id,
        "posted": posted,
        "platform": platform,
        "shape": side["shape"],
        "hook": hook or side.get("hook"),
        "format": fmt or side.get("format"),
        "sound": sound or side.get("sound"),
        "url": url,
        "platform_id": platform_id(platform, url),
        "utm_content": utm_content or record_id,
        "build": source.get("build"),
        "cut": {
            "name": side["name"],
            "version": side.get("version") or 1,
            "sha256": side.get("sha256"),
            "seconds": side.get("seconds"),
            "loop": side.get("loop"),
            "captions": side.get("captions") or [],
            "end_card": side.get("end_card"),
            "run": source.get("run"),
        },
        "notes": notes,
    }
    return record


def add(path, record, replace=False):
    problems = check(record)
    if problems:
        raise LedgerError("record %s:\n  %s" % (record.get("id"), "\n  ".join(problems)))
    records = load(path)
    existing = [r for r in records if r["id"] == record["id"]]
    if existing and not replace:
        raise LedgerError(
            "%s is already in the ledger; pass --replace to overwrite it" % record["id"]
        )
    records = [r for r in records if r["id"] != record["id"]] + [record]
    save(path, records)
    return record


def find(records, record_id):
    for record in records:
        if record["id"] == record_id:
            return record
    raise LedgerError("no record %s in the ledger" % record_id)


def steam_link(app_id, record, campaign=None, medium="video"):
    """The store link to put under this video, tagged so Steam counts it."""
    params = [
        ("utm_source", record["platform"]),
        ("utm_medium", medium),
    ]
    if campaign:
        params.append(("utm_campaign", campaign))
    params.append(("utm_content", record["utm_content"]))
    return "https://store.steampowered.com/app/%s/?%s" % (app_id, urlencode(params))
