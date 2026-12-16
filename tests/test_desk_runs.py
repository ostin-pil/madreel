"""The desk's Setup, Capture and Cut screens: everything that runs a program."""

import os
import struct
import sys
import time

import pytest

from conftest import make_capture, needs_ffmpeg
from madreel import config, manifest, media
from madreel import secrets as vault
from test_desk import running  # noqa: F401  (the fixture)
from test_jobs import FAKE_GODOT, godot_program, wait_for


@pytest.fixture
def godot(tmp_path):
    """A fake Godot reachable as one program, which answers --version too."""
    script = tmp_path / "fake_godot.py"
    script.write_text("import sys\nif sys.argv[1:] == ['--version']:\n"
                      "    print('4.8.stable.fake'); sys.exit(0)\n" + FAKE_GODOT)
    return godot_program(tmp_path, [sys.executable, str(script)])


def wait_work(r, seconds=120):
    assert wait_for(lambda: r.json("GET", "/api/work")[1]["state"] != "running", seconds)
    return r.json("GET", "/api/work")[1]


def test_setup_says_where_each_program_came_from(repo, running, godot, monkeypatch):
    r = running()
    status, setup = r.json("GET", "/api/setup")
    assert status == 200
    assert setup["tools"]["godot"]["env"] == "MADREEL_GODOT"
    assert setup["project_found"] is False and setup["runs"] == 1
    names = {s["name"]: s for s in setup["secrets"]}
    assert names["youtube-client-id"]["typed"] and not names["youtube-refresh-token"]["typed"]

    status, saved = r.json("POST", "/api/setup/godot", {"path": godot})
    assert status == 200, saved
    assert saved["version"] == "4.8.stable.fake"
    assert saved["tools"]["godot"] == dict(saved["tools"]["godot"], found=True,
                                           path=godot, source="config")
    assert config.tool("godot") == godot

    # The environment still wins, and the screen says so.
    monkeypatch.setenv("MADREEL_GODOT", sys.executable)
    _, setup = r.json("GET", "/api/setup")
    assert setup["tools"]["godot"]["source"] == "env"
    assert setup["tools"]["godot"]["saved"] == godot

    # An empty path forgets the saved one.
    monkeypatch.delenv("MADREEL_GODOT")
    r.json("POST", "/api/setup/godot", {"path": ""})
    assert config.tool("godot") is None


def test_a_program_that_is_not_godot_is_not_saved(repo, running, tmp_path):
    r = running()
    status, body = r.json("POST", "/api/setup/godot", {"path": str(tmp_path / "nope.exe")})
    assert status == 400 and "not a file" in body["error"]
    other = tmp_path / "other.py"
    other.write_text("print('hello')\n")
    shim = godot_program(tmp_path, [sys.executable, str(other)])
    status, body = r.json("POST", "/api/setup/godot", {"path": shim})
    assert status == 400 and "like Godot" in body["error"]
    assert config.tool("godot") is None


def test_a_saved_path_that_went_away_is_an_error_not_a_fallback(tmp_path):
    config.set_tool("godot", str(tmp_path / "gone.exe"))
    with pytest.raises(media.ToolError, match="Setup screen"):
        media.locate("godot")


def test_the_page_sets_the_youtube_client_and_nothing_else(repo, running, store):
    r = running()
    status, body = r.json("POST", "/api/secret",
                          {"name": "youtube-client-id", "value": " abc.apps "})
    assert status == 200 and body["source"] == "store"
    assert store.values["youtube-client-id"] == "abc.apps"
    status, body = r.json("POST", "/api/secret",
                          {"name": "youtube-refresh-token", "value": "x"})
    assert status == 400
    status, body = r.json("POST", "/api/secret", {"name": "youtube-client-secret", "value": ""})
    assert status == 400
    _, setup = r.json("GET", "/api/setup")
    assert "abc.apps" not in str(setup)          # a value never comes back


def test_connect_needs_the_client_first_then_runs_the_consent(repo, running, store, monkeypatch):
    from madreel.desk import youtube_track
    r = running()
    status, body = r.json("POST", "/api/youtube/connect")
    assert status == 400 and "youtube-client-id" in body["error"]
    store.values.update({"youtube-client-id": "id", "youtube-client-secret": "s"})

    def authorise(say, open_browser=None):
        say("Opening Google's consent page. If no browser opens, visit:\n"
            "https://accounts.google.com/o/oauth2/v2/auth?x=1")
        store.values["youtube-refresh-token"] = "t"
        return True

    monkeypatch.setattr(youtube_track, "authorise", authorise)
    status, body = r.json("POST", "/api/youtube/connect")
    assert status == 200 and body["state"] == "waiting"
    assert wait_for(lambda: r.json("GET", "/api/setup")[1]["connect"]["state"] == "done")


def test_runs_and_captures_are_listed(repo, running):
    folder = repo.path("marketing", "captures")
    os.makedirs(folder)
    open(os.path.join(folder, "showcase-20261216-101010.avi"), "wb").write(b"x")
    media.write_sidecar(os.path.join(folder, "showcase-20261216-101010.avi"), {
        "kind": "capture", "run": "showcase", "seconds": 40.0,
        "build": {"commit": "b" * 40, "dirty": True}, "written": "1920x1080"})
    open(os.path.join(folder, "notes.txt"), "w").write("not a capture")
    r = running()
    status, body = r.json("GET", "/api/runs")
    assert status == 200
    assert [x["name"] for x in body["runs"]] == ["showcase"]
    assert body["runs"][0]["seconds"] == 40
    assert [c["file"] for c in body["captures"]] == ["showcase-20261216-101010.avi"]
    assert body["captures"][0]["seconds"] == 40.0 and not body["captures"][0]["preview"]
    assert body["allow"] == {"capture": True, "cut": True}


@pytest.mark.parametrize("name", ["../videos.jsonl", "..\\x.avi", "a/b.avi", ".hidden.avi",
                                  "showcase.exe", ""])
def test_the_page_can_only_name_a_capture_in_the_captures_folder(repo, running, name):
    r = running()
    status, body = r.json("POST", "/api/cut", {"capture": name, "name": "x", "hook": "h"})
    assert status == 400, body
    status, _ = r.json("POST", "/api/frame", {"capture": name})
    assert status == 400


def test_a_capture_needs_capture_allowed_and_a_run_the_manifest_names(repo, running):
    r = running()
    status, body = r.json("POST", "/api/capture", {"run": "nope"})
    assert status == 400 and "no run 'nope'" in body["error"]
    status, _ = r.json("POST", "/api/capture", {"run": "showcase"}, token=False)
    assert status == 403
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [report]")
    r2 = running()
    status, body = r2.json("POST", "/api/capture", {"run": "showcase"})
    assert status == 400 and "does not allow 'capture'" in body["error"]
    status, body = r2.json("POST", "/api/cut", {"capture": "x.avi", "name": "x", "hook": "h"})
    assert status == 400 and "does not allow 'cut'" in body["error"]


def test_a_capture_from_the_desk_uses_the_saved_godot(repo, running, godot):
    repo.write("project.godot", "config_version=5\n")
    repo.edit_manifest("seconds: 40", "seconds: 2")
    config.set_tool("godot", godot)
    r = running()
    status, body = r.json("POST", "/api/capture", {"run": "showcase"})
    assert status == 200 and body["state"] == "running", body
    status, busy = r.json("POST", "/api/capture", {"run": "showcase"})
    assert status == 400 and "still running" in busy["error"]
    work = wait_work(r)
    assert work["state"] == "done", work
    assert work["result"]["capture"].startswith("showcase-")
    _, runs = r.json("GET", "/api/runs")
    assert runs["captures"][0]["file"] == work["result"]["capture"]
    assert not os.path.exists(repo.path("override.cfg"))


def test_cancel_from_the_page(repo, running, godot, monkeypatch):
    monkeypatch.setenv("FAKE_GODOT_DELAY", "0.05")
    repo.write("project.godot", "config_version=5\n")
    config.set_tool("godot", godot)
    r = running()
    r.json("POST", "/api/capture", {"run": "showcase"})
    assert wait_for(lambda: (r.json("GET", "/api/work")[1]["progress"] or 0) > 0, 30)
    status, body = r.json("POST", "/api/work/cancel")
    assert status == 200 and body["cancelled"]
    work = wait_work(r, 30)
    assert work["state"] == "cancelled"
    assert r.json("GET", "/api/runs")[1]["captures"] == []


@needs_ffmpeg
def test_a_capture_gets_a_preview_a_browser_can_play(repo, running):
    make_capture(repo.path("marketing", "captures", "showcase-20261216-101010.avi"), seconds=3)
    r = running()
    status, body = r.json("POST", "/api/preview", {"capture": "showcase-20261216-101010.avi"})
    assert status == 200, body
    assert wait_work(r)["state"] == "done"
    res, raw = r.request("GET", "/media/preview/showcase-20261216-101010.mp4",
                         headers={"Range": "bytes=0-99"})
    assert res.status == 206 and len(raw) == 100
    info = media.probe(repo.path("marketing", "captures", ".previews",
                                 "showcase-20261216-101010.mp4"))
    assert info["video_codec"] == "h264" and info["height"] == 540
    assert r.json("GET", "/api/runs")[1]["captures"][0]["preview"] is True
    res, _ = r.request("GET", "/media/preview/..%2Fvideos.mp4")
    assert res.status == 404


@needs_ffmpeg
def test_the_framing_preview_is_one_png_frame(repo, running):
    make_capture(repo.path("marketing", "captures", "c.avi"), seconds=2)
    r = running()
    res, raw = r.request("POST", "/api/frame", {"capture": "c.avi", "at": 1.0,
                                                "shape": "vertical", "focus": 0.2})
    assert res.status == 200 and res.getheader("Content-Type") == "image/png"
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", raw[16:24])
    assert (width, height) == (540, 960)


@needs_ffmpeg
def test_a_cut_from_the_desk_saves_its_captions_and_lands_on_the_cuts_screen(repo, running):
    make_capture(repo.path("marketing", "captures", "c.avi"), seconds=5)
    repo.write("audio/music/theme.wav", "")
    r = running()
    _, sounds = r.json("GET", "/api/sounds")
    assert "audio/music/theme.wav" in sounds
    status, body = r.json("POST", "/api/cut", {
        "capture": "c.avi", "name": "pov-01", "hook": "strangest-frame", "format": "pov",
        "start": 0.5, "length": 4, "shape": "vertical", "fit": "blur", "focus": 0.5,
        "captions": [{"start": 1, "end": 2.5, "text": "and then\nthis"},
                     {"start": 0, "end": 1, "text": "POV: five minutes"},
                     {"start": 2, "end": 3, "text": "   "}]})
    assert status == 200, body
    work = wait_work(r)
    assert work["state"] == "done", work
    assert work["result"]["files"] == ["pov-01-vertical.mp4"]
    status, caps = r.json("GET", "/api/captions?name=pov-01")
    assert caps["file"] == "marketing/cuts/pov-01.txt"
    assert [c["text"] for c in caps["cues"]] == ["POV: five minutes", "and then\nthis"]
    _, cuts = r.json("GET", "/api/cuts")
    assert cuts[0]["name"] == "pov-01" and cuts[0]["hook"] == "strangest-frame"
    assert cuts[0]["captions"] == ["POV: five minutes", "and then\nthis"]


@needs_ffmpeg
def test_a_bad_cut_form_fails_before_any_job_starts(repo, running, tmp_path):
    make_capture(repo.path("marketing", "captures", "c.avi"), seconds=3)
    outside = tmp_path.parent / "outside.wav"
    outside.write_bytes(b"")
    r = running()
    cases = [
        ({"name": "Bad Name"}, "cut name"),
        ({"hook": ""}, "hook"),
        ({"start": 9}, "outside the capture"),
        ({"sound": "../outside.wav"}, "inside the repository"),
        ({"sound": str(outside)}, "inside the repository"),
        ({"focus": 2}, "focus"),
        ({"captions": [{"start": 2, "end": 1, "text": "x"}]}, "ends before"),
    ]
    for change, words in cases:
        form = dict({"capture": "c.avi", "name": "ok", "hook": "h"}, **change)
        status, body = r.json("POST", "/api/cut", form)
        assert status == 400 and words in body["error"], (change, body)
    assert r.json("GET", "/api/work")[1]["state"] == "idle"
