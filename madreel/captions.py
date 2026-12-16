"""Captions: read them from a text file, write them as an ASS script for libass.

Two input formats. An `.srt` file is read as SubRip. Anything else is madreel's
plain format, one caption a line:

    # times are from the start of the cut, in seconds or m:ss.s
    0      2.5   POV: you have five minutes
    2.5    6     to take the television back
    0:06   0:09  which version?\\nA or B

A literal `\\n` breaks a caption over two lines. Blank lines and lines starting
with `#` are skipped.

Burning in goes through ffmpeg's `subtitles` filter, which is libass. An ASS
script carries its own frame size and styles, so the same captions sit in the
right place on a 1080x1920 cut and a 1920x1080 one, and the end card's text is
one more event in the same script rather than a second text renderer with its
own font lookup.
"""

import io
import re


class CaptionError(Exception):
    pass


TIME = r"(\d+(?::\d{1,2})?(?:[.,]\d+)?)"
PLAIN = re.compile(r"^\s*%s\s+%s\s+(.+?)\s*$" % (TIME, TIME))
SRT_TIME = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def seconds(text):
    text = text.replace(",", ".")
    if ":" in text:
        minutes, _, rest = text.partition(":")
        return int(minutes) * 60 + float(rest)
    return float(text)


def load(path):
    """A list of (start, end, text) cues, in seconds, sorted by start."""
    raw = io.open(path, encoding="utf-8-sig").read()
    cues = _srt(raw) if path.lower().endswith(".srt") else _plain(raw, path)
    for start, end, text in cues:
        if end <= start:
            raise CaptionError("%s: the caption %r ends before it starts" % (path, text))
    return sorted(cues)


def _plain(raw, path):
    cues = []
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = PLAIN.match(line)
        if match is None:
            raise CaptionError(
                "%s line %d: expected 'START END text', got %r" % (path, number, line)
            )
        start, end, text = match.groups()
        cues.append((seconds(start), seconds(end), text.replace("\\n", "\n")))
    return cues


def _srt(raw):
    cues = []
    for block in re.split(r"\r?\n\s*\r?\n", raw.strip()):
        lines = block.splitlines()
        for index, line in enumerate(lines):
            match = SRT_TIME.search(line)
            if match:
                g = [int(x) for x in match.groups()]
                start = g[0] * 3600 + g[1] * 60 + g[2] + int(match.group(4).ljust(3, "0")) / 1000.0
                end = g[4] * 3600 + g[5] * 60 + g[6] + int(match.group(8).ljust(3, "0")) / 1000.0
                text = "\n".join(lines[index + 1:]).strip()
                if text:
                    cues.append((start, end, text))
                break
    return cues


def plain(cues):
    """Cues as madreel's plain format, the text `load` reads back."""
    lines = ["# start  end  text, in seconds from the start of the cut"]
    for start, end, text in sorted(cues):
        if end <= start:
            raise CaptionError("the caption %r ends before it starts" % text)
        text = str(text).replace("\r", "").strip().replace("\n", "\\n")
        if not text:
            raise CaptionError("a caption has no text")
        lines.append("%-6s %-6s %s" % (_short(start), _short(end), text))
    return "\n".join(lines) + "\n"


def _short(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".") or "0"


def write(path, cues):
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(plain(cues))
    return path


def clip(cues, length):
    """Cues inside a cut of `length` seconds, and the texts that fell outside."""
    kept, dropped = [], []
    for start, end, text in cues:
        if start >= length:
            dropped.append(text)
        else:
            kept.append((start, min(end, length), text))
    return kept, dropped


def _stamp(value):
    centis = int(round(max(0.0, value) * 100))
    hours, centis = divmod(centis, 360000)
    minutes, centis = divmod(centis, 6000)
    secs, centis = divmod(centis, 100)
    return "%d:%02d:%02d.%02d" % (hours, minutes, secs, centis)


def _escape(text):
    # ASS reads braces as override blocks and a backslash as the start of a
    # tag. Captions are plain text, so neither may reach libass as syntax.
    text = text.replace("\\", "＼").replace("{", "(").replace("}", ")")
    return text.replace("\r", "").replace("\n", "\\N")


def ass(cues, width, height, font="Arial", card=None):
    """An ASS script for a frame of width x height.

    On a vertical frame the captions sit in the upper third, clear of the
    platform's own caption, buttons and progress bar along the bottom and the
    right. On a horizontal one they sit along the bottom. `card` is an optional
    (start, end, text) shown large in the centre: the end card.
    """
    vertical = height > width
    size = int(round(width * (0.06 if vertical else 0.03)))
    card_size = int(round(size * 1.4))
    outline = max(2, size // 14)
    if vertical:
        alignment, margin_v = 8, int(height * 0.18)
    else:
        alignment, margin_v = 2, int(height * 0.07)
    margin_h = int(width * 0.08)
    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: %d" % width,
        "PlayResY: %d" % height,
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        "Style: Caption,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,"
        "100,100,0,0,1,%d,0,%d,%d,%d,%d,1"
        % (font, size, outline, alignment, margin_h, margin_h, margin_v),
        "Style: Card,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,"
        "100,100,0,0,1,%d,0,5,%d,%d,0,1"
        % (font, card_size, outline + 2, margin_h, margin_h),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events = [
        "Dialogue: 0,%s,%s,Caption,,0,0,0,,%s" % (_stamp(s), _stamp(e), _escape(t))
        for s, e, t in cues
    ]
    if card:
        s, e, t = card
        events.append(
            "Dialogue: 1,%s,%s,Card,,0,0,0,,{\\fad(200,0)}%s"
            % (_stamp(s), _stamp(e), _escape(t))
        )
    return "\n".join(header + events) + "\n"
