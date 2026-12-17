"""Report: rank hooks (or formats, sounds, platforms) by wishlists per view.

For each video in the ledger the report takes the newest snapshot of its views
and watch figures (from YouTube or typed in by hand, whichever is newer) and
the wishlists counted against its `utm_content` in the newest Steam export.

A `utm_content` that several videos share, such as one link in a TikTok bio,
cannot say which video earned a wishlist. Those wishlists are reported on their
own line and never divided among the videos, since any split would be made up.

A group with views but no wishlist figures at all ranks below every group that
has them, and a group with no views ranks last. A group under `THIN` views is marked, because a ratio from a few
hundred views is mostly noise.
"""

from collections import OrderedDict

from . import metrics

LABEL = ("Wishlists per 1,000 views is madreel's own figure, worked out from Steam's "
         "wishlists and the views read. No platform publishes it.")
GROUPS = ("hook", "format", "sound", "platform", "shape")
THIN = 1000


def _watch(newest, record_id):
    found = [s for (source, key), s in newest.items()
             if key == record_id and source in ("youtube", "manual")]
    return max(found, key=lambda s: s["fetched"]) if found else None


def _wishlists(newest, utm):
    snap = newest.get(("steam-utm", "utm:%s" % utm))
    return snap.get("wishlists") if snap else None


def rows(records, snapshots):
    """One row per video with the numbers the report needs."""
    newest = metrics.latest(snapshots)
    sharing = {}
    for record in records:
        sharing.setdefault(record.get("utm_content") or record["id"], []).append(record["id"])
    out = []
    for record in records:
        utm = record.get("utm_content") or record["id"]
        watch = _watch(newest, record["id"])
        manual_wl = None
        manual = newest.get(("manual", record["id"]))
        if manual is not None:
            manual_wl = manual.get("wishlists")
        shared = len(sharing[utm]) > 1
        wishlists = None if shared else _wishlists(newest, utm)
        if wishlists is None and manual_wl is not None:
            wishlists = manual_wl
        out.append({
            "id": record["id"],
            "hook": record.get("hook"),
            "format": record.get("format"),
            "sound": record.get("sound"),
            "platform": record.get("platform"),
            "shape": record.get("shape"),
            "utm_content": utm,
            "shared_link": shared,
            "views": (watch or {}).get("views"),
            "average_view_percentage": (watch or {}).get("average_view_percentage"),
            "wishlists": wishlists,
        })
    shared_totals = OrderedDict()
    for utm, ids in sorted(sharing.items()):
        if len(ids) > 1:
            shared_totals[utm] = {"videos": ids, "wishlists": _wishlists(newest, utm)}
    known = set(sharing)
    unmatched = OrderedDict(
        (key[1][4:], snap.get("wishlists"))
        for key, snap in sorted(newest.items())
        if key[0] == "steam-utm" and key[1][4:] not in known
    )
    return out, shared_totals, unmatched


def rank(video_rows, by="hook"):
    if by not in GROUPS:
        raise ValueError("group by one of: %s" % ", ".join(GROUPS))
    groups = OrderedDict()
    for row in video_rows:
        key = row.get(by) or "(none)"
        g = groups.setdefault(key, {
            by: key, "videos": 0, "views": 0, "wishlists": 0,
            "_pct_weight": 0, "_pct_sum": 0.0, "measured": 0,
        })
        g["videos"] += 1
        views = row.get("views") or 0
        g["views"] += views
        if row.get("wishlists") is not None:
            g["wishlists"] += row["wishlists"]
            g["measured"] += 1
        pct = row.get("average_view_percentage")
        if pct is not None and views:
            g["_pct_sum"] += float(pct) * views
            g["_pct_weight"] += views
    ranked = []
    for g in groups.values():
        g["wishlists_per_1k_views"] = (
            round(1000.0 * g["wishlists"] / g["views"], 2)
            if g["views"] and g["measured"] else None
        )
        g["average_view_percentage"] = (
            round(g["_pct_sum"] / g["_pct_weight"], 1) if g["_pct_weight"] else None
        )
        g["thin"] = g["views"] < THIN
        del g["_pct_sum"], g["_pct_weight"]
        ranked.append(g)
    ranked.sort(key=lambda g: (
        g["views"] == 0,
        g["measured"] == 0,
        -(g["wishlists"] / float(g["views"]) if g["views"] else 0),
        -g["views"],
        str(g[by]),
    ))
    for place, g in enumerate(ranked, 1):
        g["rank"] = place
    return ranked


def render(ranked, by, shared, unmatched):
    lines = []
    header = "%-4s %-28s %6s %10s %10s %12s %8s" % (
        "#", by, "videos", "views", "wishlists", "wl/1k views", "avg %")
    lines.append(header)
    lines.append("-" * len(header))
    for g in ranked:
        name = str(g[by])
        if len(name) > 28:
            name = name[:27] + "~"
        lines.append("%-4s %-28s %6d %10d %10s %12s %8s%s" % (
            g["rank"], name, g["videos"], g["views"],
            g["wishlists"] if g["measured"] else "-",
            "%.2f" % g["wishlists_per_1k_views"] if g["wishlists_per_1k_views"] is not None else "-",
            "%.1f" % g["average_view_percentage"] if g["average_view_percentage"] is not None else "-",
            "  (thin: under %d views)" % THIN if g["thin"] else "",
        ))
    lines.append("")
    lines.append(LABEL)
    if shared:
        lines.append("")
        lines.append("Wishlists from links several videos share, not given to any %s:" % by)
        for utm, item in shared.items():
            lines.append("  %s: %s wishlists, from %s" % (
                utm, item["wishlists"] if item["wishlists"] is not None else "no data",
                ", ".join(item["videos"])))
    if unmatched:
        lines.append("")
        lines.append("Steam rows whose utm_content is in no ledger record:")
        for utm, count in unmatched.items():
            lines.append("  %s: %s wishlists" % (utm, count))
    return "\n".join(lines)
