import os
import subprocess

import pytest

from madreel import cut, manifest, media

from conftest import make_capture, needs_ffmpeg


# --- the plan and the graph, no ffmpeg ---------------------------------------

def test_vertical_loops_by_default_and_comes_out_shorter():
    p = cut.plan(10.0, "vertical", start=1.0, length=6.0)
    assert p["loop"] and p["window"] == 6.0 and p["output"] == 5.5
    assert p["card_start"] == 2.5 and (p["width"], p["height"]) == (1080, 1920)


def test_horizontal_does_not_loop_by_default():
    p = cut.plan(10.0, "horizontal")
    assert not p["loop"] and p["output"] == 10.0 and p["card_start"] == 7.0


def test_the_window_stops_at_the_end_of_the_capture():
    assert cut.plan(5.0, "horizontal", start=3.0, length=10.0)["window"] == 2.0


def test_a_start_past_the_end_is_refused():
    with pytest.raises(cut.CutError, match="outside the capture"):
        cut.plan(5.0, "vertical", start=5.0)


def test_a_window_too_short_to_loop_is_refused():
    with pytest.raises(cut.CutError, match="too short to loop"):
        cut.plan(10.0, "vertical", length=1.0, loop_seconds=0.5)


def test_a_short_cut_gets_a_card_no_longer_than_itself():
    p = cut.plan(2.0, "horizontal", card_seconds=3)
    assert p["card_seconds"] == 2.0 and p["card_start"] == 0.0


def test_the_loop_graph_fades_the_tail_into_the_head():
    p = cut.plan(10.0, "vertical", length=8.0)
    graph = cut.filtergraph(p, audio="source")
    assert "[body0]trim=start=0.5:end=8" in graph
    assert "[head0]trim=start=0:end=0.5" in graph
    assert "xfade=transition=fade:duration=0.5:offset=7" in graph
    assert "acrossfade=d=0.5" in graph
    assert graph.endswith("[aout]")


def test_crop_focus_moves_the_window():
    p = cut.plan(10.0, "vertical")
    assert "crop=1080:1920:(iw-1080)*0.25:(ih-1920)/2" in cut.filtergraph(p, focus=0.25)
    with pytest.raises(cut.CutError):
        cut.filtergraph(p, focus=1.5)


def test_blur_fit_and_silent_audio():
    p = cut.plan(10.0, "vertical")
    graph = cut.filtergraph(p, fit="blur", audio="silent", subtitles=None)
    assert "boxblur" in graph and "anullsrc" in graph and "subtitles" not in graph


def test_card_image_input_index_follows_the_sound():
    p = cut.plan(10.0, "horizontal")
    assert "[1:v]scale" in cut.filtergraph(p, audio="source", card_image=True)
    assert "[2:v]scale" in cut.filtergraph(p, audio="sound", card_image=True)


def test_command_seeks_the_window_and_encodes_for_platforms():
    p = cut.plan(10.0, "vertical", start=2.0, length=6.0)
    argv = cut.command("ffmpeg", "in.avi", "out.mp4", p, "GRAPH")
    assert argv[argv.index("-ss") + 1] == "2" and argv[argv.index("-t") + 1] == "6"
    for flag in ("libx264", "yuv420p", "aac", "+faststart"):
        assert flag in argv or flag in " ".join(argv)


def test_cut_names_are_checked(repo):
    data = manifest.load(repo.manifest)
    with pytest.raises(cut.CutError, match="cut name"):
        cut.cut(data, repo.root, "x.avi", "Bad Name")


# --- real ffmpeg -------------------------------------------------------------

def _gray(path, index, w=48, h=48):
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vf",
         "select=eq(n\\,%d),scale=%d:%d,format=gray" % (index, w, h),
         "-frames:v", "1", "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    )
    assert len(done.stdout) == w * h
    return done.stdout


def _diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / float(len(a))


@needs_ffmpeg
def test_both_shapes_from_one_capture(repo):
    source = make_capture(repo.path("marketing", "captures", "run.avi"), seconds=6)
    caps = repo.write("caps.txt", "0 2 first line\n2 4 second\n9 10 too late\n")
    data = manifest.load(repo.manifest)
    made = cut.cut(data, repo.root, source, "first", caption_file=caps, hook="strange-frame")
    assert [side["shape"] for _, side, _ in made] == ["vertical", "horizontal"]

    (v_out, v_side, v_warn), (h_out, h_side, _) = made
    v, h = media.probe(v_out), media.probe(h_out)
    assert (v["width"], v["height"], v["fps"]) == (1080, 1920, 30.0)
    assert (h["width"], h["height"], h["fps"]) == (1920, 1080, 30.0)
    assert v["audio"] and h["audio"] and v["video_codec"] == "h264"
    assert abs(v["duration"] - 5.5) < 0.1 and abs(h["duration"] - 6.0) < 0.1

    assert v_side["captions"] == ["first line", "second"]
    assert any("too late" in w for w in v_warn)
    assert v_side["end_card"] == "Wishlist on Steam"
    assert v_side["source"]["file"] == "marketing/captures/run.avi"
    assert v_side["sha256"] == media.sha256(v_out)
    assert media.read_sidecar(h_out)["hook"] == "strange-frame"


@needs_ffmpeg
def test_the_vertical_cut_ends_where_it_starts(repo):
    """The seam test: the loop's last frame matches its first, and a plain cut's does not."""
    source = make_capture(repo.path("cap.avi"), seconds=5, audio=False, sliding=True)
    data = manifest.load(repo.manifest)
    (looped, side, _), = cut.cut(data, repo.root, source, "loop", shapes=("vertical",), card=False)
    (plain, plain_side, _), = cut.cut(data, repo.root, source, "plain", shapes=("vertical",),
                                      card=False, loop=False)
    frames = int(round(side["seconds"] * 30))
    first, last, middle = _gray(looped, 0), _gray(looped, frames - 1), _gray(looped, frames // 2)
    seam = _diff(first, last)
    assert seam < _diff(first, middle) / 3.0, (seam, _diff(first, middle))

    plain_frames = int(round(plain_side["seconds"] * 30))
    plain_seam = _diff(_gray(plain, 0), _gray(plain, plain_frames - 1))
    assert seam < plain_seam / 3.0, (seam, plain_seam)


@needs_ffmpeg
def test_a_silent_capture_still_gets_a_sound_track(repo):
    source = make_capture(repo.path("cap.avi"), seconds=3, audio=False)
    data = manifest.load(repo.manifest)
    (out, side, _), = cut.cut(data, repo.root, source, "quiet", shapes=("horizontal",))
    assert media.probe(out)["audio"] and side["sound"] is None


@needs_ffmpeg
def test_a_sound_replaces_the_games_and_an_image_card_overlays(repo):
    source = make_capture(repo.path("cap.avi"), seconds=4)
    sound = repo.path("jingle.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=660:sample_rate=48000", "-t", "2", sound], check=True)
    card = repo.path("marketing", "card.png")
    os.makedirs(os.path.dirname(card), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=red:size=400x100", "-frames:v", "1", card], check=True)
    repo.edit_manifest("    # image: marketing/end-card.png", "    image: marketing/card.png")
    data = manifest.load(repo.manifest)
    (out, side, _), = cut.cut(data, repo.root, source, "jingle", shapes=("horizontal",),
                              sound=sound, sound_name="the jingle")
    info = media.probe(out)
    assert info["audio"] and abs(info["duration"] - 4.0) < 0.1
    assert side["sound"] == "the jingle" and side["end_card"] == "card.png"
    # The red card covers the centre in the last three seconds and not before.
    def centre(index):
        done = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", out, "-vf",
             "select=eq(n\\,%d),crop=40:20:940:530,scale=1:1,format=rgb24" % index,
             "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True)
        return tuple(done.stdout)
    late = centre(110)
    assert late[0] > 200 and late[1] < 60 and late[2] < 60, late
    assert centre(5) != late


@needs_ffmpeg
def test_a_missing_card_image_is_refused_before_ffmpeg(repo):
    source = make_capture(repo.path("cap.avi"), seconds=2, audio=False)
    repo.edit_manifest("    # image: marketing/end-card.png", "    image: marketing/none.png")
    data = manifest.load(repo.manifest)
    with pytest.raises(cut.CutError, match="end card image"):
        cut.cut(data, repo.root, source, "x")
