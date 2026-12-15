"""Finding ffmpeg and Godot, asking ffprobe about a file, hashing a file.

madreel bundles neither tool. Each is found from an environment variable first
(`MADREEL_FFMPEG`, `MADREEL_FFPROBE`, `MADREEL_GODOT`) and the PATH second, so a
committed manifest never has to name where a tool is installed.
"""

import hashlib
import json
import os
import shutil
import subprocess


class ToolError(Exception):
    pass


TOOLS = {
    "ffmpeg": ("MADREEL_FFMPEG", ["ffmpeg"]),
    "ffprobe": ("MADREEL_FFPROBE", ["ffprobe"]),
    "godot": ("MADREEL_GODOT", ["godot", "godot4", "Godot"]),
}


def find(tool):
    env, names = TOOLS[tool]
    given = os.environ.get(env)
    if given:
        if os.path.isfile(given) or shutil.which(given):
            return given
        raise ToolError("%s is set to %r, which is not a program" % (env, given))
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    raise ToolError(
        "%s was not found; put it on the PATH or set %s to the program" % (tool, env)
    )


def probe(path):
    """Duration, size, frame rate and whether there is sound, from ffprobe."""
    command = [
        find("ffprobe"), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise ToolError("ffprobe could not read %s: %s" % (path, done.stderr.strip()))
    data = json.loads(done.stdout)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if video is None:
        raise ToolError("%s has no video stream" % path)
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    return {
        "duration": duration,
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": _rate(video.get("avg_frame_rate") or video.get("r_frame_rate")),
        "audio": audio is not None,
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name") if audio else None,
    }


def _rate(text):
    try:
        top, _, bottom = str(text).partition("/")
        return round(float(top) / float(bottom or 1), 3)
    except (ValueError, ZeroDivisionError):
        return None


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sidecar(path):
    """The JSON file that describes a capture or a cut, beside it."""
    return os.path.splitext(path)[0] + ".json"


def read_sidecar(path):
    side = sidecar(path)
    if not os.path.isfile(side):
        return None
    with open(side, encoding="utf-8") as handle:
        return json.load(handle)


def write_sidecar(path, data):
    with open(sidecar(path), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
