"""Steam: wishlists per tracked link, from the Steamworks UTM export.

Steam has no API for UTM analytics. Its page in Steamworks (Marketing, UTM
Analytics) shows visits and the wishlists, purchases and activations made within
72 hours of a click, one row per combination of UTM values, and downloads that
table as a .csv file. Conversions are final four days after the visit, and
combinations below a minimum number of visits are hidden.

Steam does not document the export's column headers, so this reader finds its
columns by name: a column whose header mentions `utm_content` (or `content`),
one that mentions `wishlist`, and one for visits, preferring Steam's "trusted"
count (crawlers left out) over the total. When a header cannot be found the
error lists the ones that were there, so the fix is a line here and a test.

madreel puts the ledger record's `utm_content` in every link it prints, so the
rows map back to videos. Rows for the same `utm_content` (different sources or
campaigns) are added together.
"""

import csv
import io
import re

from .. import metrics
from . import TrackError


def _norm(header):
    return re.sub(r"[^a-z0-9]+", " ", (header or "").lower()).strip()


def _pick(headers, *tests):
    for test in tests:
        for header in headers:
            if test(_norm(header)):
                return header
    return None


def columns(headers):
    content = _pick(headers,
                    lambda h: h in ("utm content", "content"),
                    lambda h: "utm content" in h)
    wishlists = _pick(headers,
                      lambda h: h in ("wishlists", "wishlist", "wishlist adds"),
                      lambda h: "wishlist" in h)
    visits = _pick(headers,
                   lambda h: "trusted" in h and "visit" in h,
                   lambda h: h in ("visits", "total visits"),
                   lambda h: "visit" in h and "tracked" not in h)
    missing = [n for n, c in (("utm_content", content), ("wishlists", wishlists)) if c is None]
    if missing:
        raise TrackError(
            "the export has no column for %s; its headers are: %s"
            % (" or ".join(missing), ", ".join(headers))
        )
    return content, wishlists, visits


def _number(text):
    text = (text or "").replace(",", "").strip()
    try:
        return int(float(text)) if text else 0
    except ValueError:
        return 0


def read(path, period=None):
    """One steam-utm snapshot per utm_content in the export."""
    raw = io.open(path, encoding="utf-8-sig", newline="").read()
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        raise TrackError("%s is empty" % path)
    content, wishlists, visits = columns(reader.fieldnames)
    totals = {}
    for row in reader:
        key = (row.get(content) or "").strip()
        if not key:
            continue
        entry = totals.setdefault(key, {"wishlists": 0, "visits": 0 if visits else None})
        entry["wishlists"] += _number(row.get(wishlists))
        if visits:
            entry["visits"] += _number(row.get(visits))
    fetched = metrics.now()
    return [
        metrics.snapshot("steam-utm", utm_content=key, fetched=fetched,
                         wishlists=v["wishlists"], visits=v["visits"], period=period)
        for key, v in sorted(totals.items())
    ]
