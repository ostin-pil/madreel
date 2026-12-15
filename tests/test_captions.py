import pytest

from madreel import captions


def test_plain_format(tmp_path):
    path = tmp_path / "c.txt"
    path.write_text(
        "# a comment\n\n0 2.5 POV: five minutes\n0:02.5   0:06  which one?\\nA or B\n",
        encoding="utf-8",
    )
    assert captions.load(str(path)) == [
        (0.0, 2.5, "POV: five minutes"),
        (2.5, 6.0, "which one?\nA or B"),
    ]


def test_srt(tmp_path):
    path = tmp_path / "c.srt"
    path.write_text(
        "1\n00:00:00,000 --> 00:00:02,500\nfirst\n\n2\n00:00:02,500 --> 00:00:04,000\n"
        "second\nline\n",
        encoding="utf-8",
    )
    assert captions.load(str(path)) == [(0.0, 2.5, "first"), (2.5, 4.0, "second\nline")]


def test_a_bad_line_names_its_number(tmp_path):
    path = tmp_path / "c.txt"
    path.write_text("0 1 fine\nno times here\n", encoding="utf-8")
    with pytest.raises(captions.CaptionError, match="line 2"):
        captions.load(str(path))


def test_backwards_times_are_refused(tmp_path):
    path = tmp_path / "c.txt"
    path.write_text("3 1 oops\n", encoding="utf-8")
    with pytest.raises(captions.CaptionError, match="ends before it starts"):
        captions.load(str(path))


def test_clip_drops_what_starts_after_the_end_and_trims_the_rest():
    kept, dropped = captions.clip([(0, 2, "a"), (5, 9, "b"), (10, 12, "c")], 7.5)
    assert kept == [(0, 2, "a"), (5, 7.5, "b")]
    assert dropped == ["c"]


def test_ass_places_captions_by_shape():
    vertical = captions.ass([(0, 1, "x")], 1080, 1920)
    horizontal = captions.ass([(0, 1, "x")], 1920, 1080)
    assert "PlayResX: 1080" in vertical and "PlayResY: 1920" in vertical
    # Alignment 8 is top centre, 2 is bottom centre.
    assert ",8,86,86,345,1" in vertical
    assert ",2,153,153,75,1" in horizontal


def test_ass_text_cannot_become_ass_syntax():
    script = captions.ass([(0, 1.234, "{\\b1}bold?\nnext")], 1920, 1080)
    line = [l for l in script.splitlines() if l.startswith("Dialogue")][0]
    assert line.endswith("(＼b1)bold?\\Nnext")
    assert "0:00:01.23" in line


def test_the_card_is_its_own_event():
    script = captions.ass([], 1080, 1920, card=(4.5, 7.5, "Wishlist on Steam"))
    assert "Dialogue: 1,0:00:04.50,0:00:07.50,Card,,0,0,0,,{\\fad(200,0)}Wishlist on Steam" in script
