"""Cut versions: cutting again under a name makes the next version.

The newest version of a cut stays where it always was, `<cuts>/<name>-<shape>.mp4`
with its sidecar, so the desk, the ledger and anything else that reads cuts
keeps working. An older version moves, with its sidecar, to

    <cuts>/.history/<name>/v<n>/<name>-<shape>.mp4

and is never overwritten. A ledger record names the version and the sha256 it
posted, so the trail from a post back to its file holds after a re-cut.

A version is all of its shapes made by one cut. `madreel cut --shape vertical`
makes a version with only a vertical, and the horizontal of the version
before stays current until it is cut again.
"""

import os
import re
import shutil

from . import media

HISTORY = ".history"
VERSION_DIR = re.compile(r"^v(\d+)$")
SHAPES = ("vertical", "horizontal")


def history_folder(cuts, name):
    return os.path.join(cuts, HISTORY, name)


def current(cuts, name):
    """{shape: (path, sidecar)} for the newest files of a cut."""
    out = {}
    for shape in SHAPES:
        path = os.path.join(cuts, "%s-%s.mp4" % (name, shape))
        side = media.read_sidecar(path) if os.path.isfile(path) else None
        if side and side.get("kind") == "cut":
            out[shape] = (path, side)
    return out


def versions(cuts, name):
    """Every version of a cut, oldest first: [{version, current, shapes}].

    `shapes` maps a shape to {"path", "side"}. A cut made before versions
    existed has no number in its sidecar and counts as version 1.
    """
    found = {}
    folder = history_folder(cuts, name)
    if os.path.isdir(folder):
        for entry in os.listdir(folder):
            match = VERSION_DIR.match(entry)
            if not match:
                continue
            number = int(match.group(1))
            for shape in SHAPES:
                path = os.path.join(folder, entry, "%s-%s.mp4" % (name, shape))
                side = media.read_sidecar(path) if os.path.isfile(path) else None
                if side:
                    found.setdefault(number, {"version": number, "current": False,
                                              "shapes": {}})["shapes"][shape] = {
                        "path": path, "side": side}
    for shape, (path, side) in current(cuts, name).items():
        number = int(side.get("version") or 1)
        item = found.setdefault(number, {"version": number, "current": False, "shapes": {}})
        item["current"] = True
        item["shapes"][shape] = {"path": path, "side": side}
    return [found[n] for n in sorted(found)]


def next_version(cuts, name):
    known = [v["version"] for v in versions(cuts, name)]
    return max(known) + 1 if known else 1


def partial(cuts, name, shape, version):
    """Where a version is written until every shape of it has succeeded."""
    return os.path.join(cuts, ".%s-%s.v%d.partial.mp4" % (name, shape, version))


def archive(path, side):
    """Move a current cut and its sidecar into the history. Returns the new path."""
    cuts = os.path.dirname(path)
    number = int(side.get("version") or 1)
    folder = os.path.join(history_folder(cuts, side["name"]), "v%d" % number)
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, os.path.basename(path))
    if os.path.exists(target):
        raise OSError("%s already exists; a version is never overwritten" % target)
    shutil.move(path, target)
    if os.path.isfile(media.sidecar(path)):
        shutil.move(media.sidecar(path), media.sidecar(target))
    return target


def remove_partials(paths):
    for path in paths:
        try:
            os.remove(path)
        except OSError:
            pass
