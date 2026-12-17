"""Read a madreel manifest: a markdown document with one fenced YAML block.

Every game repository that uses madreel holds one, at
`.claude/madreel-manifest.md`. The prose around the block is for the person
reading it; the block is all madreel reads. The block says what madreel may do
in that repository (`allow`), where its files go, which scripted runs exist to
capture, and how cuts look.

A manifest is committed, so it holds no secret and no path that only makes
sense on one machine. The Godot binary comes from the environment or the PATH,
and credentials come from the credential store (see `secrets`).
"""

import io
import os
import re

import yaml

FENCE = re.compile(r"^```ya?ml[ \t]*\r?$(.*?)^```[ \t]*\r?$", re.M | re.S)

DEFAULT_MANIFEST = os.path.join(".claude", "madreel-manifest.md")

#: Every verb a manifest can allow. `secret`, `check` and `link` are missing on
#: purpose: they change nothing in the repository and reach no platform.
VERBS = ("capture", "cut", "ledger", "track", "report")

DEFAULT_PATHS = {
    "ledger": "marketing/videos.jsonl",
    "metrics": "marketing/metrics.jsonl",
    "captures": "marketing/captures",
    "cuts": "marketing/cuts",
    "journal": "marketing/journal.jsonl",
    "reactions": "marketing/reactions",
}

RUN_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
RESOLUTION = re.compile(r"^(\d{2,5})x(\d{2,5})$")

# A drive letter or a home folder. A manifest is committed, often to a public
# repository, and a path like these names a person and a machine.
PERSONAL_PATH = re.compile(r"(^|[\s\"'=])([A-Za-z]:[\\/]|/Users/|/home/|~[\\/])")


class ManifestError(Exception):
    pass


def load(path):
    """Return the manifest's YAML block as a dict, checked."""
    if not os.path.isfile(path):
        raise ManifestError(
            "no manifest at %s; copy examples/madreel-manifest.md from madreel's "
            "repository and edit it" % path
        )
    text = io.open(path, encoding="utf-8").read()
    match = FENCE.search(text)
    if match is None:
        raise ManifestError("%s: no fenced yaml block" % path)
    data = yaml.safe_load(match.group(1))
    if not isinstance(data, dict):
        raise ManifestError("%s: the yaml block is not a mapping" % path)
    problems = check(data)
    if problems:
        raise ManifestError("%s:\n  %s" % (path, "\n  ".join(problems)))
    return data


def check(data):
    """Everything wrong with a manifest, as sentences. Empty when it is usable."""
    problems = []
    allow = data.get("allow")
    if not isinstance(allow, list) or not allow:
        problems.append(
            "'allow' must list what madreel may do here, from: %s" % ", ".join(VERBS)
        )
    else:
        for verb in allow:
            if verb not in VERBS:
                problems.append(
                    "'allow' names %r, which is not one of: %s"
                    % (verb, ", ".join(VERBS))
                )

    paths = data.get("paths") or {}
    if not isinstance(paths, dict):
        problems.append("'paths' must be a mapping")
        paths = {}
    for key, value in paths.items():
        if key not in DEFAULT_PATHS:
            problems.append("'paths' has an unknown key %r" % key)
        elif not isinstance(value, str) or os.path.isabs(value) or _personal(value):
            problems.append(
                "paths.%s must be relative to the repository, got %r" % (key, value)
            )

    # madreel writes a .gitignore in the reactions folder, so nothing else it
    # writes may live there.
    if not problems:
        places = {k: os.path.normpath(paths.get(k) or v) for k, v in DEFAULT_PATHS.items()}
        own = places.pop("reactions")
        for key, value in sorted(places.items()):
            if own == os.curdir or value == own or value.startswith(own + os.sep):
                problems.append("paths.reactions must be a folder of its own, and paths.%s "
                                "is inside it" % key)

    sources = data.get("reactions") or {}
    if not isinstance(sources, dict):
        problems.append("'reactions' must be a mapping of source name to its settings")
        sources = {}
    for name, settings in sources.items():
        if not RUN_NAME.match(str(name)):
            problems.append("reactions names %r; use lower-case letters, digits, dash and "
                            "underscore" % name)
        if settings is not None and not isinstance(settings, dict):
            problems.append("reactions.%s must be a mapping of settings, or empty" % name)
        elif (settings or {}).get("accepted_for_derived_metrics") not in (None, True, False):
            problems.append("reactions.%s.accepted_for_derived_metrics must be true or false"
                            % name)

    godot = data.get("godot") or {}
    if not isinstance(godot, dict):
        problems.append("'godot' must be a mapping")
    elif "binary" in godot:
        problems.append(
            "godot.binary does not belong in a committed manifest; set "
            "MADREEL_GODOT on the machine, or put godot on the PATH"
        )
    else:
        for key in ("project", "export"):
            value = godot.get(key)
            if value is not None and (os.path.isabs(str(value)) or _personal(str(value))):
                problems.append("godot.%s must be relative to the repository" % key)

    runs = data.get("runs") or {}
    if not isinstance(runs, dict):
        problems.append("'runs' must be a mapping of run name to run")
        runs = {}
    for name, run in runs.items():
        if not RUN_NAME.match(str(name)):
            problems.append(
                "run name %r: use lower-case letters, digits, dash and underscore"
                % name
            )
        if not isinstance(run, dict):
            problems.append("run %r must be a mapping" % name)
            continue
        if not run.get("scene"):
            problems.append("run %r names no scene" % name)
        seconds = run.get("seconds")
        if not isinstance(seconds, (int, float)) or seconds <= 0:
            problems.append("run %r needs 'seconds', the longest the run may take" % name)
        resolution = run.get("resolution", "1920x1080")
        if not RESOLUTION.match(str(resolution)):
            problems.append("run %r: resolution must look like 1920x1080" % name)
        args = run.get("args", [])
        if not isinstance(args, list):
            problems.append("run %r: args must be a list" % name)

    for key, value in _strings(data):
        if _personal(value):
            problems.append(
                "%s holds %r, which looks like a path on one person's machine"
                % (key, value)
            )
    return problems


def _strings(data, prefix=""):
    if isinstance(data, dict):
        for key, value in data.items():
            yield from _strings(value, "%s%s." % (prefix, key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield from _strings(value, "%s%d." % (prefix, index))
    elif isinstance(data, str):
        yield prefix.rstrip("."), data


def _personal(value):
    return bool(PERSONAL_PATH.search(value))


def allowed(data, verb):
    return verb in (data.get("allow") or [])


def require(data, verb, path):
    """Refuse a verb the manifest does not allow, naming where to allow it."""
    if not allowed(data, verb):
        raise ManifestError(
            "%s does not allow '%s'; add it to the manifest's allow list if "
            "madreel should do that in this repository" % (path, verb)
        )


def path(data, key, repo):
    """A repository-relative path from the manifest, made absolute."""
    value = (data.get("paths") or {}).get(key) or DEFAULT_PATHS[key]
    return os.path.normpath(os.path.join(repo, value))


def run(data, name):
    runs = data.get("runs") or {}
    if name not in runs:
        known = ", ".join(sorted(runs)) or "none"
        raise ManifestError("the manifest has no run %r (runs: %s)" % (name, known))
    return runs[name]


def cut_settings(data):
    """The `cut` block with every default filled in."""
    given = data.get("cut") or {}
    card = given.get("end_card") or {}
    return {
        "font": given.get("font", "Arial"),
        "loop_seconds": float(given.get("loop_seconds", 0.5)),
        "end_card": {
            "text": card.get("text", "Wishlist on Steam"),
            "image": card.get("image"),
            "seconds": float(card.get("seconds", 3)),
        },
    }
