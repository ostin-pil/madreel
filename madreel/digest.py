"""Digests: what people said about a video, kept when the comments go.

    madreel digest brief pov-01-tiktok > brief.md   what a reader needs: the
                                                    rules, the shape, the comments
    madreel digest add pov-01-tiktok digest.json    check it and keep it
    madreel digest show pov-01-tiktok

The comments themselves are kept only as long as their platform allows
(`madreel.reactions`). A digest is what stays: the sentiment, the references
people made, their questions and the rest of `SHAPE`, each with how many
comments it rests on. A person or a Claude Code session reads the brief and
writes the digest. madreel writes no digest itself, and runs no model.

A digest holds no comment and no name. `add` refuses one that repeats eight
words in a row from any kept comment, and its shape has no place for who the
commenters are (their age, faith, politics, health and the like), which
YouTube also forbids.

A source decides whether its reactions may be digested at all, with
`may_digest(settings)`; a source without one may. YouTube's comments may be
digested only once YouTube has accepted the project for its derived metrics
use case (D-018), which the manifest states with
`accepted_for_derived_metrics: true` under `youtube-comments`.

A digest is madreel's own reading and never a platform's figures, and
everything that shows one says so. It lives in `<paths.reactions>/digests/`,
which git ignores, because YouTube lets derived data be kept 36 months and git
would keep it for ever. Each digest carries `keep_until`, from the shortest
`digest_keep_days` among the sources it rests on.
"""

import datetime
import json
import os
import re

from . import __version__, journal, ledger, manifest, reactions

COUNT = "a whole number of comments, at least 0"
SHAPE = {
    "made_by": "who read the comments: a person, or 'Claude Code session' and its model",
    "summary": "two or three sentences in your own words, with no quotes",
    "languages": ["language codes the comments are written in, such as en"],
    "sentiment": {about: {"positive": COUNT, "mixed": COUNT, "negative": COUNT}
                  for about in ("game", "video", "price", "wait")},
    "references": [{"name": "what was named", "kind": "actual or cultural",
                    "what": "game, film, show, book, person, place, event, meme, "
                            "catchphrase, genre, era or other",
                    "tone": "praise, complaint or neutral", "count": COUNT}],
    "intent": {"wishlisted": COUNT, "will_buy": COUNT, "will_not": COUNT,
               "reasons_not": [{"theme": "why not, in a few words", "count": COUNT}]},
    "questions": [{"theme": "platform, release date, price, language, how it plays...",
                   "count": COUNT}],
    "requests": [{"theme": "an idea or a wish", "count": COUNT}],
    "complaints": [{"theme": "including bugs seen in the footage", "count": COUNT}],
    "misreadings": [{"theme": "what viewers took the game or the hook to be", "count": COUNT}],
    "moments": [{"second": "where in the video, or null", "theme": "what happens there",
                 "count": COUNT}],
    "hook": {"repeated": COUNT, "answered": COUNT, "argued": COUNT},
}
CHOICES = {
    "kind": ("actual", "cultural"),
    "what": ("game", "film", "show", "book", "person", "place", "event", "meme",
             "catchphrase", "genre", "era", "other"),
    "tone": ("praise", "complaint", "neutral"),
}
LISTS = ("questions", "requests", "complaints", "misreadings")
LABEL = "madreel's own reading of what people said, not figures from the platform"
WORDS = re.compile(r"\w+", re.U)
RUN = 8  # words in a row that make a quote
LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


class DigestError(Exception):
    pass


def folder(data, repo):
    return os.path.join(reactions.folder(data, repo), "digests")


def path(data, repo):
    return os.path.join(folder(data, repo), "digests.jsonl")


def load(data, repo, now=None):
    """Every kept digest, oldest first. One past its last day is deleted."""
    where = path(data, repo)
    with reactions._LOCK:
        if not os.path.isfile(where):
            return []
        with open(where, encoding="utf-8") as handle:
            items = [json.loads(line) for line in handle if line.strip()]
        moment = reactions._now(now)
        kept = [i for i in items if not reactions._expired(i, moment)]
        if len(kept) != len(items):
            _write(data, repo, kept)
        return kept


def _write(data, repo, items):
    where = folder(data, repo)
    os.makedirs(where, exist_ok=True)
    ignore = os.path.join(where, ".gitignore")
    if not os.path.exists(ignore):
        with open(ignore, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("# Written by madreel. A digest may be kept no longer than its "
                         "source allows,\n# and git would keep it for ever.\n/*.jsonl\n")
    temp = path(data, repo) + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temp, path(data, repo))


# --- what may be digested -----------------------------------------------------------

def _allowed(data, name):
    """(may it be digested, how many days a digest of it may be kept)."""
    settings = reactions.configured(data).get(name, {})
    try:
        made = reactions.source(name)
    except reactions.ReactionError:
        return False, None
    check = getattr(made, "may_digest", None)
    allowed = check(settings) if callable(check) else True
    return bool(allowed), getattr(made, "digest_keep_days", None)


def material(data, repo, record_id):
    """The kept reactions of one video that may be digested, and the count of any
    that may not, by source."""
    ledger.find(ledger.load(manifest.path(data, "ledger", repo)), record_id)
    usable, refused, by_source = [], {}, {}
    for item in reactions.load_all(data, repo):
        if item["video"] == record_id:
            by_source.setdefault(item["source"], []).append(item)
    for name, items in sorted(by_source.items()):
        allowed, days = _allowed(data, name)
        if allowed:
            usable += [dict(i, _keep_days=days) for i in items]
        else:
            refused[name] = len(items)
    usable.sort(key=lambda i: (i["at"], i["id"]))
    return usable, refused


def _refusal(record_id, refused):
    if not refused:
        return ("nothing is kept about %s to digest; read its reactions first with "
                "`madreel track reactions`" % record_id)
    names = ", ".join("%s (%d)" % kv for kv in sorted(refused.items()))
    hint = ""
    if "youtube-comments" in refused:
        hint = (" YouTube allows a digest of its comments only once it has accepted the "
                "project for derived metrics; then set accepted_for_derived_metrics: true "
                "under youtube-comments in the manifest (D-018).")
    return "nothing kept about %s may be digested (refused: %s).%s" % (record_id, names, hint)


def brief(data, repo, record_id):
    """Everything a reader needs to write one digest, as text."""
    items, refused = material(data, repo, record_id)
    if not items:
        raise DigestError(_refusal(record_id, refused))
    record = ledger.find(ledger.load(manifest.path(data, "ledger", repo)), record_id)
    lines = [
        "# Write a digest of what people said about %s" % record_id,
        "",
        "The video went to %s on %s with the hook \"%s\". Below are the %d comment(s) "
        "kept about it. Read them, write one JSON object in the shape below, and run"
        % (record.get("platform"), record.get("posted"), record.get("hook"), len(items)),
        "",
        "    madreel digest add %s <file.json>" % record_id,
        "",
        "Rules:",
        "- Count comments; do not quote them. Eight words in a row from any comment are refused.",
        "- No names, handles or links of the people who commented.",
        "- Nothing about who they are: no age, gender, race, faith, politics, sexuality or "
        "health, guessed or stated.",
        "- A reference is something named: a game, film, show, book, person, place or event "
        "(actual), or a meme, catchphrase, genre or era (cultural). Say whether the "
        "comparison is praise, a complaint or neutral.",
        "- Leave a list empty rather than guess. Every count is how many comments say it.",
        "- Comments marked [own] were written by the video's own channel: leave them out "
        "of every count.",
        "",
        "The shape:",
        "",
        json.dumps(SHAPE, indent=2),
        "",
        "The comments, oldest first. A reply is indented.",
        "",
    ]
    for item in items:
        mark = "[own] " if item.get("own") else ""
        indent = "    " if item.get("parent") else ""
        text = " ".join(str(item["text"]).split())
        lines.append("%s- %s %s%s" % (indent, item["at"][:16].replace("T", " "), mark, text))
    if refused:
        lines += ["", "Not included, because their source may not be digested: %s."
                  % ", ".join(sorted(refused))]
    return "\n".join(lines) + "\n"


# --- checking and keeping ----------------------------------------------------------------

def _count(value, where, problems, most):
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        problems.append("%s must be a whole number of comments" % where)
    elif value > most:
        problems.append("%s says %d, more than the %d comment(s) read" % (where, value, most))


def _text(value, where, problems, longest=200, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()):
        problems.append("%s must be text" % where)
    elif len(value) > longest:
        problems.append("%s is longer than %d characters" % (where, longest))


def _keys(value, allowed, where, problems):
    if not isinstance(value, dict):
        problems.append("%s must be an object" % where)
        return False
    extra = sorted(set(value) - set(allowed))
    if extra:
        problems.append("%s has %s, which a digest has no place for" % (where, ", ".join(extra)))
    return True


def _list(value, where, problems):
    if not isinstance(value, list):
        problems.append("%s must be a list" % where)
        return []
    return value


def _themes(items, where, problems, most):
    for i, item in enumerate(_list(items, where, problems)):
        at = "%s[%d]" % (where, i)
        if _keys(item, ("theme", "count"), at, problems):
            _text(item.get("theme"), at + ".theme", problems, 120)
            _count(item.get("count"), at + ".count", problems, most)


def check(made, most):
    """Everything wrong with a digest, as sentences. `most` is how many
    comments it may count."""
    problems = []
    if not _keys(made, SHAPE, "the digest", problems):
        return problems
    _text(made.get("made_by"), "made_by", problems, 120)
    _text(made.get("summary", ""), "summary", problems, 600, empty=True)
    for lang in _list(made.get("languages", []), "languages", problems):
        if not isinstance(lang, str) or not LANGUAGE.match(lang):
            problems.append("languages must be codes such as en or pt-BR, not %r" % (lang,))
    sentiment = made.get("sentiment", {})
    if _keys(sentiment, SHAPE["sentiment"], "sentiment", problems):
        for about, counts in sentiment.items():
            if about in SHAPE["sentiment"] and _keys(
                    counts, ("positive", "mixed", "negative"), "sentiment." + about, problems):
                for k, v in counts.items():
                    _count(v, "sentiment.%s.%s" % (about, k), problems, most)
    for i, ref in enumerate(_list(made.get("references", []), "references", problems)):
        at = "references[%d]" % i
        if _keys(ref, SHAPE["references"][0], at, problems):
            _text(ref.get("name"), at + ".name", problems, 120)
            for key, options in CHOICES.items():
                if ref.get(key) not in options:
                    problems.append("%s.%s must be one of: %s" % (at, key, ", ".join(options)))
            _count(ref.get("count"), at + ".count", problems, most)
    intent = made.get("intent", {})
    if _keys(intent, SHAPE["intent"], "intent", problems):
        for k in ("wishlisted", "will_buy", "will_not"):
            if k in intent:
                _count(intent[k], "intent." + k, problems, most)
        _themes(intent.get("reasons_not", []), "intent.reasons_not", problems, most)
    for key in LISTS:
        _themes(made.get(key, []), key, problems, most)
    for i, moment in enumerate(_list(made.get("moments", []), "moments", problems)):
        at = "moments[%d]" % i
        if _keys(moment, SHAPE["moments"][0], at, problems):
            second = moment.get("second")
            if second is not None and (isinstance(second, bool) or
                                       not isinstance(second, (int, float)) or second < 0):
                problems.append("%s.second must be a number of seconds, or null" % at)
            _text(moment.get("theme"), at + ".theme", problems, 120)
            _count(moment.get("count"), at + ".count", problems, most)
    hook = made.get("hook", {})
    if _keys(hook, SHAPE["hook"], "hook", problems):
        for k, v in hook.items():
            _count(v, "hook." + k, problems, most)
    return problems


def _strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)
    elif isinstance(value, str):
        yield value


def _runs(text):
    words = [w.lower() for w in WORDS.findall(text)]
    return {tuple(words[i:i + RUN]) for i in range(len(words) - RUN + 1)}


def quotes(made, items):
    """The ids of the comments a digest repeats eight words in a row of."""
    said = set()
    for text in _strings({k: v for k, v in made.items() if k != "made_by"}):
        said |= _runs(text)
    return [i["id"] for i in items if _runs(i["text"]) & said]


def add(data, path_, repo, record_id, made, now=None):
    """Check a digest against what was read, and keep it. Returns it as kept."""
    manifest.require(data, "track", path_)
    items, refused = material(data, repo, record_id)
    if not items:
        raise DigestError(_refusal(record_id, refused))
    readers = [i for i in items if not i.get("own")]
    problems = check(made, len(readers))
    if problems:
        raise DigestError("the digest of %s:\n  %s" % (record_id, "\n  ".join(problems)))
    quoted = quotes(made, items)
    if quoted:
        raise DigestError("the digest of %s quotes %d comment(s); say it in your own words"
                          % (record_id, len(quoted)))
    moment = reactions._now(now)
    lasts = [i["_keep_days"] for i in items if i["_keep_days"] is not None]
    kept = dict(made, video=record_id, at=moment.astimezone().isoformat(timespec="seconds"),
                madreel=__version__, by=journal._actor["by"], label=LABEL,
                rests_on={"sources": sorted({i["source"] for i in items}),
                          "comments": len(readers),
                          "from": items[0]["at"], "to": items[-1]["at"]})
    if lasts:
        kept["keep_until"] = (moment + datetime.timedelta(days=min(lasts))).isoformat(
            timespec="seconds")
    with reactions._LOCK:
        _write(data, repo, load(data, repo, now=moment) + [kept])
    journal.append(data, repo, "digest", record=record_id,
                   sources=kept["rests_on"]["sources"], comments=len(readers))
    return kept


def latest(data, repo, record_id):
    found = [d for d in load(data, repo) if d["video"] == record_id]
    return found[-1] if found else None


def render(made):
    """A digest in plain words, for the terminal. Its first line names it."""
    from .trail import plain
    rests = made["rests_on"]
    lines = ["Digest of %s, %s" % (made["video"], made["at"][:16].replace("T", " ")),
             "This is %s." % LABEL,
             "From %d comment(s), %s to %s, read by %s." % (
                 rests["comments"], rests["from"][:10], rests["to"][:10],
                 plain(made["made_by"]))]
    if made.get("summary"):
        lines.append(plain(made["summary"]))
    for about, c in (made.get("sentiment") or {}).items():
        lines.append("on the %-6s %d positive, %d mixed, %d negative" % (
            about, c.get("positive", 0), c.get("mixed", 0), c.get("negative", 0)))
    for ref in made.get("references") or []:
        lines.append("reference    %s (%s %s), %s, %d" % (
            plain(ref["name"]), ref["kind"], ref["what"], ref["tone"], ref["count"]))
    intent = made.get("intent") or {}
    if intent:
        lines.append("intent       wishlisted %d, will buy %d, will not %d" % (
            intent.get("wishlisted", 0), intent.get("will_buy", 0), intent.get("will_not", 0)))
        for t in intent.get("reasons_not") or []:
            lines.append("  why not    %s, %d" % (plain(t["theme"]), t["count"]))
    for key in LISTS:
        for t in made.get(key) or []:
            lines.append("%-12s %s, %d" % (key[:-1], plain(t["theme"]), t["count"]))
    for m in made.get("moments") or []:
        at = "%g s: " % m["second"] if m.get("second") is not None else ""
        lines.append("moment       %s%s, %d" % (at, plain(m["theme"]), m["count"]))
    hook = made.get("hook") or {}
    if hook:
        lines.append("the hook     repeated %d, answered %d, argued with %d" % (
            hook.get("repeated", 0), hook.get("answered", 0), hook.get("argued", 0)))
    if made.get("languages"):
        lines.append("languages    %s" % ", ".join(made["languages"]))
    return "\n".join(lines)
