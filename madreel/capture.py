"""Capture: record a scripted run from a Godot project with its movie maker.

The game repository owns the run. Its manifest names a scene that plays a
scripted camera path and quits when it is done; madreel starts Godot with
`--write-movie` and `--fixed-fps 30`, so every frame is rendered at the exact
time step whatever the machine's speed, and the recording is the same on every
take. `--quit-after` is a safety cap from the run's `seconds`, for a scene that
forgets to quit.

The movie's size is the window's, and Godot 4.8 ignores `--resolution` when it
writes a movie: it records at the project's window size whatever the flag says
(found by session 1 against a real Godot). So madreel sets the size the way
Godot reads it, with an `override.cfg` beside project.godot (or beside the
exported build) that sets `display/window/size/window_width_override` and
`window_height_override`, and removes the file when the run ends. A project
that already has an `override.cfg` is refused rather than edited.

Each capture gets a sidecar JSON beside it naming the run, the scene, the
project's commit and whether its tree was dirty, and the file's sha256. That is
what a cut and then a ledger record call the source build.
"""

import datetime
import math
import os
import subprocess

from . import journal, manifest, media

FPS = 30

# Godot picks the writer from the extension. AVI is MJPEG with PCM sound and
# works in every Godot 4. OGV (Theora and Vorbis) arrived in 4.5. A PNG
# sequence is left out because ffmpeg would need its pattern and its .wav as
# two inputs, and neither of the others needs that.
FORMATS = ("avi", "ogv")


class CaptureError(Exception):
    pass


def command(godot, run, out, project=None, export=None, fps=FPS):
    """The argument list that records `run` into `out`.

    `project` is the folder holding project.godot, used with the editor binary.
    `export` is an exported build, which takes the same movie-maker flags and
    needs no `--path`.
    """
    frames = int(math.ceil(float(run["seconds"]) * fps))
    argv = [export or godot]
    if not export:
        argv += ["--path", project]
    argv += [
        "--write-movie", out,
        "--fixed-fps", str(fps),
        "--quit-after", str(frames),
        run["scene"],
    ]
    args = [str(a) for a in run.get("args") or []]
    if args:
        argv += ["--"] + args
    return argv


def size(run):
    width, height = manifest.RESOLUTION.match(str(run.get("resolution", "1920x1080"))).groups()
    return int(width), int(height)


OVERRIDE = """; Written by madreel for the length of one capture, then removed.
; If you can read this after a capture finished, madreel was interrupted:
; delete this file.

[display]

window/size/window_width_override=%d
window/size/window_height_override=%d
"""


class override_size(object):
    """Write override.cfg in `folder` for the length of a `with` block."""

    def __init__(self, folder, width, height):
        self.path = os.path.join(folder, "override.cfg")
        self.text = OVERRIDE % (width, height)

    def __enter__(self):
        if os.path.exists(self.path):
            raise CaptureError(
                "%s already exists. madreel sets the movie size with its own "
                "override.cfg for the length of a capture and will not edit "
                "yours; move it aside and capture again" % self.path
            )
        with open(self.path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(self.text)
        return self.path

    def __exit__(self, *exc):
        try:
            os.remove(self.path)
        except OSError:
            pass
        return False


def build_identity(repo):
    """The commit the capture was made from, and whether the tree was dirty."""
    def git(*args):
        done = subprocess.run(
            ["git", "-C", repo] + list(args), capture_output=True, text=True
        )
        return done.stdout.strip() if done.returncode == 0 else None

    commit = git("rev-parse", "HEAD")
    if commit is None:
        return {"commit": None, "describe": None, "dirty": None}
    status = git("status", "--porcelain", "--untracked-files=no")
    return {
        "commit": commit,
        "describe": git("describe", "--always", "--dirty", "--tags"),
        "dirty": bool(status),
    }


def capture(data, repo, name, godot=None, runner=subprocess.run, now=None):
    """Record run `name`. Returns the movie's path and any warnings."""
    run = manifest.run(data, name)
    settings = data.get("godot") or {}
    export = settings.get("export")
    export = os.path.normpath(os.path.join(repo, export)) if export else None
    project = os.path.normpath(os.path.join(repo, settings.get("project", ".")))
    if export is None and not os.path.isfile(os.path.join(project, "project.godot")):
        raise CaptureError(
            "no project.godot in %s; set godot.project in the manifest" % project
        )
    if export is not None and not os.path.isfile(export):
        raise CaptureError("godot.export names %s, which does not exist" % export)
    if export is None and godot is None:
        godot = media.find("godot")

    now = now or datetime.datetime.now()
    folder = manifest.path(data, "captures", repo)
    os.makedirs(folder, exist_ok=True)
    container = run.get("format", "avi")
    if container not in FORMATS:
        raise CaptureError("run %r: format must be one of %s" % (name, ", ".join(FORMATS)))
    out = os.path.join(folder, "%s-%s.%s" % (name, now.strftime("%Y%m%d-%H%M%S"), container))

    width, height = size(run)
    argv = command(godot, run, out, project=project, export=export)
    with override_size(os.path.dirname(export) if export else project, width, height):
        done = runner(argv, capture_output=True, text=True)
    if done.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) == 0:
        tail = "\n".join(((done.stderr or "") + (done.stdout or "")).strip().splitlines()[-15:])
        raise CaptureError(
            "Godot exited %s and %s\n%s"
            % (
                done.returncode,
                "wrote %s" % out if os.path.isfile(out) else "wrote no movie",
                tail,
            )
        )

    warnings = []
    written = None
    seconds = None
    try:
        info = media.probe(out)
        written = "%dx%d" % (info["width"], info["height"])
        seconds = round(info["duration"], 3)
    except media.ToolError:
        warnings.append("ffprobe could not read the movie, so its size was not checked")
    if written and written != "%dx%d" % (width, height):
        warnings.append(
            "Godot wrote %s, not the %dx%d the run asks for; check the project's "
            "window settings" % (written, width, height))

    side = {
        "kind": "capture",
        "run": name,
        "scene": run["scene"],
        "args": run.get("args") or [],
        "fps": FPS,
        "resolution": "%dx%d" % (width, height),
        "written": written,
        "seconds": seconds,
        "build": build_identity(repo),
        "exported_build": bool(export),
        "captured": now.isoformat(timespec="seconds"),
        "sha256": media.sha256(out),
        "madreel": journal.__version__,
        "by": journal._actor["by"],
    }
    media.write_sidecar(out, side)
    journal.append(data, repo, "capture", run=name, file=os.path.basename(out),
                   sha256=side["sha256"], build=side["build"], seconds=seconds,
                   resolution=side["resolution"], warnings=warnings or None)
    return out, warnings
