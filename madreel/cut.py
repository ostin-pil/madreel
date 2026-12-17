"""Cut: one capture in, a vertical and a horizontal video out.

    vertical    1080x1920  TikTok, Instagram Reels, YouTube Shorts
    horizontal  1920x1080  YouTube videos, the Steam trailer

Every cut is a window of the capture (`start`, `length`), framed to the shape,
with captions burned in from a text file and an end card over its last few
seconds. A vertical cut also loops: its last `loop_seconds` cross-fade into its
first frame, so a viewer who watches twice sees no seam, and the cut comes out
`loop_seconds` shorter than the window.

The loop works like this. Take the window S, of length D, and let L be the
loop length. The cut plays S from L to D, and over its last L seconds it fades
from the tail of S into S's first L seconds. The final frame is therefore S at
L, which is the cut's first frame. Sound gets the same treatment with an audio
cross-fade, unless a separate sound track replaces it.

Framing is `crop` (fill the frame, cut the sides, `focus` 0..1 says where from)
or `blur` (the whole picture, over a blurred, filled copy of itself).
"""

import os
import shutil
import subprocess
import tempfile

from . import __version__, captions, journal, manifest, media, versions

SHAPES = {
    "vertical": (1080, 1920),
    "horizontal": (1920, 1080),
}
FPS = 30


class CutError(Exception):
    pass


def plan(duration, shape, start=0.0, length=None, loop=None, loop_seconds=0.5,
         card_seconds=3.0):
    """Every number the filter graph needs, checked before ffmpeg runs."""
    if shape not in SHAPES:
        raise CutError("unknown shape %r; use vertical or horizontal" % shape)
    if start < 0 or start >= duration:
        raise CutError(
            "start %.2f s is outside the capture, which is %.2f s long" % (start, duration)
        )
    window = duration - start if length is None else min(float(length), duration - start)
    if window <= 0:
        raise CutError("the window is empty")
    loop = (shape == "vertical") if loop is None else bool(loop)
    loop_seconds = float(loop_seconds) if loop else 0.0
    if loop and window <= 2 * loop_seconds + 1.0 / FPS:
        raise CutError(
            "a %.2f s window is too short to loop over %.2f s" % (window, loop_seconds)
        )
    output = window - loop_seconds
    card_seconds = min(float(card_seconds or 0), output)
    width, height = SHAPES[shape]
    return {
        "shape": shape,
        "width": width,
        "height": height,
        "start": float(start),
        "window": round(window, 3),
        "loop": loop,
        "loop_seconds": loop_seconds,
        "output": round(output, 3),
        "card_start": round(output - card_seconds, 3) if card_seconds else None,
        "card_seconds": card_seconds,
    }


def _frame(width, height, fit, focus):
    fill = (
        "scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=%d:%d:(iw-%d)*%s:(ih-%d)/2"
        % (width, height, width, height, width, _num(focus), height)
    )
    if fit == "crop":
        return "%s,setsar=1" % fill
    if fit == "blur":
        return (
            "split=2[bg][fg];"
            "[bg]%s,boxblur=luma_radius=40:luma_power=2,eq=brightness=-0.08[bgb];"
            "[fg]scale=%d:%d:force_original_aspect_ratio=decrease:flags=lanczos[fgs];"
            "[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1"
            % (fill.replace("*%s" % _num(focus), "*0.5"), width, height)
        )
    raise CutError("unknown fit %r; use crop or blur" % fit)


def _num(value):
    return ("%.4f" % float(value)).rstrip("0").rstrip(".") or "0"


def filtergraph(p, fit="crop", focus=0.5, audio="source", card_image=False,
                subtitles="captions.ass"):
    """The -filter_complex text, ending in [vout] and [aout].

    `audio` is `source` (the capture's own sound), `sound` (input 1, a track
    that replaces it) or `silent`. With `card_image` the card is the last
    input. `subtitles` names an ASS file in ffmpeg's working folder, or None.
    """
    if not 0.0 <= float(focus) <= 1.0:
        raise CutError("focus must be between 0 and 1")
    w, h = p["width"], p["height"]
    L, D, O = p["loop_seconds"], p["window"], p["output"]
    parts = ["[0:v]fps=%d,%s[framed]" % (FPS, _frame(w, h, fit, focus))]
    if p["loop"]:
        parts += [
            "[framed]split=2[body0][head0]",
            "[body0]trim=start=%s:end=%s,setpts=PTS-STARTPTS[body]" % (_num(L), _num(D)),
            "[head0]trim=start=0:end=%s,setpts=PTS-STARTPTS[head]" % _num(L),
            "[body][head]xfade=transition=fade:duration=%s:offset=%s[looped]"
            % (_num(L), _num(D - 2 * L)),
        ]
        current = "looped"
    else:
        current = "framed"

    if card_image:
        index = 2 if audio == "sound" else 1
        parts += [
            "[%d:v]scale=%d:-1:flags=lanczos,format=rgba,fade=t=in:st=0:d=0.2:alpha=1,"
            "setpts=PTS-STARTPTS+%s/TB[card]" % (index, int(w * 0.8), _num(p["card_start"])),
            "[%s][card]overlay=(W-w)/2:(H-h)/2:eof_action=pass[carded]" % current,
        ]
        current = "carded"

    if subtitles:
        parts.append("[%s]subtitles=filename=%s[vsub]" % (current, subtitles))
        current = "vsub"
    parts.append("[%s]format=yuv420p,trim=duration=%s[vout]" % (current, _num(O)))

    if audio == "source":
        if p["loop"]:
            parts += [
                "[0:a]aresample=48000,asplit=2[abody0][ahead0]",
                "[abody0]atrim=start=%s:end=%s,asetpts=PTS-STARTPTS[abody]" % (_num(L), _num(D)),
                "[ahead0]atrim=start=0:end=%s,asetpts=PTS-STARTPTS[ahead]" % _num(L),
                "[abody][ahead]acrossfade=d=%s:c1=tri:c2=tri[aout]" % _num(L),
            ]
        else:
            parts.append("[0:a]aresample=48000,apad,atrim=duration=%s[aout]" % _num(O))
    elif audio == "sound":
        fade_out = max(0.0, O - 0.25)
        parts.append(
            "[1:a]aresample=48000,apad,atrim=duration=%s,asetpts=PTS-STARTPTS,"
            "afade=t=in:d=0.05,afade=t=out:st=%s:d=0.25[aout]" % (_num(O), _num(fade_out))
        )
    elif audio == "silent":
        parts.append(
            "anullsrc=channel_layout=stereo:sample_rate=48000,atrim=duration=%s[aout]"
            % _num(O)
        )
    else:
        raise CutError("unknown audio %r" % audio)
    return ";".join(parts)


def command(ffmpeg, source, out, p, graph, sound=None, sound_start=0.0, card_image=None):
    argv = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", _num(p["start"]), "-t", _num(p["window"]), "-i", source]
    if sound:
        argv += ["-ss", _num(sound_start), "-i", sound]
    if card_image:
        argv += ["-loop", "1", "-framerate", str(FPS), "-t", _num(p["card_seconds"]),
                 "-i", card_image]
    argv += [
        "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-t", _num(p["output"]), out,
    ]
    return argv


def preview_command(ffmpeg, source, out, seconds):
    """A small H.264 copy of a capture that a browser can play and scrub.

    Godot writes MJPEG in AVI or Theora in OGV, and browsers play neither, so
    the desk's Cut screen plays this instead. A keyframe every half second
    keeps scrubbing exact enough to mark in and out points by eye.
    """
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", source,
            "-vf", "scale=-2:'min(540,ih)':flags=bilinear,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-g", str(FPS // 2), "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart", "-t", _num(seconds), out]


def preview(source, out, runner=subprocess.run):
    info = media.probe(source)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    done = runner(preview_command(media.find("ffmpeg"), source, out, info["duration"]),
                  capture_output=True, text=True)
    if done.returncode != 0 or not os.path.isfile(out):
        raise CutError("ffmpeg could not make a preview of %s:\n%s"
                       % (source, (done.stderr or "").strip()))
    return out


def frame_command(ffmpeg, source, at, shape, fit="crop", focus=0.5, scale=0.5):
    """One frame of a cut's framing, as PNG on stdout, before the cut runs."""
    if shape not in SHAPES:
        raise CutError("unknown shape %r; use vertical or horizontal" % shape)
    if not 0.0 <= float(focus) <= 1.0:
        raise CutError("focus must be between 0 and 1")
    width, height = SHAPES[shape]
    graph = "%s,scale=%d:%d" % (_frame(width, height, fit, focus),
                                int(width * scale), int(height * scale))
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", _num(max(0.0, at)),
            "-i", source, "-frames:v", "1", "-filter_complex", "[0:v]" + graph,
            "-f", "image2pipe", "-c:v", "png", "-"]


def frame(source, at, shape, fit="crop", focus=0.5):
    done = subprocess.run(frame_command(media.find("ffmpeg"), source, at, shape, fit, focus),
                          capture_output=True)
    if done.returncode != 0 or not done.stdout:
        raise CutError("ffmpeg could not take a frame at %.2f s: %s"
                       % (at, done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout


def cut(data, repo, source, name, shapes=("vertical", "horizontal"), caption_file=None,
        start=0.0, length=None, hook=None, fmt=None, sound=None, sound_name=None,
        sound_start=0.0, fit="crop", focus=0.5, loop=None, card=True, runner=subprocess.run):
    """Make each shape and return [(path, sidecar dict, warnings)]."""
    if not manifest.RUN_NAME.match(name or ""):
        raise CutError(
            "cut name %r: use lower-case letters, digits, dash and underscore" % name
        )
    settings = manifest.cut_settings(data)
    info = media.probe(source)
    cues = captions.load(caption_file) if caption_file else []
    card_text = settings["end_card"]["text"] if card else None
    card_image = settings["end_card"]["image"] if card else None
    if card_image:
        card_image = os.path.normpath(os.path.join(repo, card_image))
        if not os.path.isfile(card_image):
            raise CutError("the end card image %s does not exist" % card_image)
    if sound and not os.path.isfile(sound):
        raise CutError("the sound %s does not exist" % sound)
    audio = "sound" if sound else ("source" if info["audio"] else "silent")
    capture_side = media.read_sidecar(source) or {}

    folder = manifest.path(data, "cuts", repo)
    os.makedirs(folder, exist_ok=True)
    ffmpeg = media.find("ffmpeg")
    version = versions.next_version(folder, name)
    source_sha = media.sha256(source)
    made = []
    written = []
    try:
        made = _shapes(data, repo, source, name, shapes, folder, ffmpeg, version, settings,
                       info, cues, card_text, card_image, sound, sound_name, sound_start,
                       audio, capture_side, source_sha, start, length, loop, card, fit,
                       focus, hook, fmt, runner, written)
    except BaseException:
        versions.remove_partials(written)
        raise
    # Every shape succeeded: the version replaces the current files only now,
    # so a failed or cancelled cut leaves the last version as it was.
    final = []
    current = versions.current(folder, name)
    for partial_path, side, warnings in made:
        out = os.path.join(folder, "%s-%s.mp4" % (name, side["shape"]))
        if side["shape"] in current:
            versions.archive(*current[side["shape"]])
        os.replace(partial_path, out)
        media.write_sidecar(out, side)
        final.append((out, side, warnings))
    journal.append(data, repo, "cut", name=name, version=version, hook=hook, format=fmt,
                   files=[{"shape": side["shape"], "file": os.path.basename(out),
                           "sha256": side["sha256"], "seconds": side["seconds"]}
                          for out, side, _ in final],
                   source=final[0][1]["source"] if final else None)
    return final


def _shapes(data, repo, source, name, shapes, folder, ffmpeg, version, settings, info, cues,
            card_text, card_image, sound, sound_name, sound_start, audio, capture_side,
            source_sha, start, length, loop, card, fit, focus, hook, fmt, runner, written):
    made = []
    for shape in shapes:
        p = plan(info["duration"], shape, start=start, length=length, loop=loop,
                 loop_seconds=settings["loop_seconds"],
                 card_seconds=settings["end_card"]["seconds"] if card else 0)
        kept, dropped = captions.clip(cues, p["output"])
        warnings = [
            "caption %r starts after the %.2f s cut ends and was left out" % (t, p["output"])
            for t in dropped
        ]
        card_event = None
        if card_text and not card_image and p["card_start"] is not None:
            card_event = (p["card_start"], p["output"], card_text)
        out = versions.partial(folder, name, shape, version)
        written.append(out)
        work = tempfile.mkdtemp(prefix="madreel-")
        try:
            subs = None
            if kept or card_event:
                subs = "captions.ass"
                with open(os.path.join(work, subs), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(captions.ass(kept, p["width"], p["height"],
                                          font=settings["font"], card=card_event))
            graph = filtergraph(p, fit=fit, focus=focus, audio=audio,
                                card_image=bool(card_image), subtitles=subs)
            argv = command(ffmpeg, os.path.abspath(source), os.path.abspath(out), p, graph,
                           sound=os.path.abspath(sound) if sound else None,
                           sound_start=sound_start,
                           card_image=card_image)
            # Run inside the work folder so the subtitles filter gets a bare
            # file name. A Windows path in a filter argument needs its drive
            # colon escaped twice over, and a bare name needs nothing.
            done = runner(argv, capture_output=True, text=True, cwd=work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if done.returncode != 0 or not os.path.isfile(out):
            raise CutError("ffmpeg failed on the %s cut:\n%s" % (shape, (done.stderr or "").strip()))
        side = {
            "kind": "cut",
            "name": name,
            "version": version,
            "made": journal.now(),
            "madreel": __version__,
            "by": journal._actor["by"],
            "shape": shape,
            "width": p["width"],
            "height": p["height"],
            "fps": FPS,
            "seconds": p["output"],
            "loop": p["loop"],
            "loop_seconds": p["loop_seconds"],
            "window": {"start": p["start"], "seconds": p["window"]},
            "fit": fit,
            "focus": focus,
            "hook": hook,
            "format": fmt,
            "sound": sound_name or (os.path.basename(sound) if sound else
                                    ("game" if audio == "source" else None)),
            "captions": [t for _, _, t in kept],
            "cues": [[round(a, 3), round(b, 3), t] for a, b, t in kept],
            "sound_start": float(sound_start or 0),
            "end_card": (card_text if card_event else
                         (os.path.basename(card_image) if card_image else None)),
            "source": {
                "file": os.path.relpath(os.path.abspath(source), repo).replace(os.sep, "/"),
                "sha256": source_sha,
                "run": capture_side.get("run"),
                "build": capture_side.get("build"),
            },
            "sha256": media.sha256(out),
        }
        made.append((out, side, warnings))
    return made
