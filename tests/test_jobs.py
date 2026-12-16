import os
import struct
import sys
import time

import pytest

from conftest import make_capture, needs_ffmpeg
from madreel import capture, cut, jobs, manifest, media

# A stand-in for Godot's movie maker: it writes an AVI the way Godot 4.8 does
# (RIFF, a movi list, one 00db chunk a frame), a frame at a time, and prints
# Godot's closing summary. --quit-after is honoured; FAKE_GODOT_DELAY slows it.
FAKE_GODOT = r'''
import os, struct, sys, time
argv = sys.argv[1:]
out = argv[argv.index("--write-movie") + 1]
frames = int(argv[argv.index("--quit-after") + 1])
delay = float(os.environ.get("FAKE_GODOT_DELAY", "0"))
print("Movie Maker mode enabled, recording movie", flush=True)
with open(out, "wb") as f:
    f.write(b"RIFF" + struct.pack("<I", 0) + b"AVI LIST" + struct.pack("<I", 0) + b"movi")
    f.flush()
    for n in range(frames):
        body = bytes([n % 256]) * 101
        f.write(b"00db" + struct.pack("<I", len(body)) + body + b"\0")
        f.write(b"01wb" + struct.pack("<I", 4) + b"\0\0\0\0")
        f.flush()
        time.sleep(delay)
    f.write(b"idx1" + struct.pack("<I", 0))
print("%d frames at 30 FPS" % frames, flush=True)
'''


@pytest.fixture
def fake_godot(tmp_path):
    script = tmp_path / "fake_godot.py"
    script.write_text(FAKE_GODOT)
    return [sys.executable, str(script)]


def godot_program(tmp_path, fake):
    """One program path that runs the fake, as capture() wants it."""
    if os.name == "nt":
        shim = tmp_path / "godot.cmd"
        shim.write_text('@"%s" "%s" %%*\r\n' % tuple(fake))
    else:
        shim = tmp_path / "godot"
        shim.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % tuple(fake))
        shim.chmod(0o755)
    return str(shim)


def wait_for(test, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return False


def test_an_avi_is_counted_as_it_grows(tmp_path):
    path = str(tmp_path / "growing.avi")
    head = b"RIFF" + struct.pack("<I", 0) + b"AVI LIST" + struct.pack("<I", 0) + b"movi"
    frame = b"00db" + struct.pack("<I", 3) + b"abc\0"   # odd length, padded
    sound = b"01wb" + struct.pack("<I", 2) + b"zz"
    counter = jobs.AviCounter(path)
    assert counter.count() == 0                      # not there yet
    with open(path, "wb") as f:
        f.write(head + frame + sound + frame + frame[:5])   # the third frame half-written
    assert counter.count() == 2
    with open(path, "ab") as f:
        f.write(frame[5:] + b"00dc" + struct.pack("<I", 0))
    assert counter.count() == 4                      # 00dc counts too
    with open(path, "ab") as f:
        f.write(b"idx1" + struct.pack("<I", 8) + b"x" * 8 + frame)
    assert counter.count() == 4                      # nothing after the index


def test_the_runner_reads_godots_frames_and_returns_like_subprocess_run(tmp_path, fake_godot):
    job = jobs.Job("capture", "showcase")
    out = str(tmp_path / "movie.avi")
    done = job.runner(fake_godot + ["--write-movie", out, "--fixed-fps", "30",
                                    "--quit-after", "12", "res://x.tscn"],
                      capture_output=True, text=True)
    assert done.returncode == 0
    assert "12 frames at 30 FPS" in done.stdout
    assert jobs.AviCounter(out).count() == 12
    assert job.step == 1 and job.progress() == 1.0
    assert any("Movie Maker" in line for line in job.log)


def test_cancel_stops_godot_and_removes_the_half_written_movie(tmp_path, fake_godot, monkeypatch):
    monkeypatch.setenv("FAKE_GODOT_DELAY", "0.05")
    out = str(tmp_path / "movie.avi")
    slot = jobs.Jobs()
    job = slot.start("capture", "showcase", lambda j: j.runner(
        fake_godot + ["--write-movie", out, "--quit-after", "600", "res://x.tscn"]))
    assert wait_for(lambda: (job.view()["progress"] or 0) > 0)
    seen = job.view()
    assert 0 < seen["progress"] < 1
    assert "of at most 600 frames" in seen["note"]
    assert slot.cancel()
    assert wait_for(lambda: job.view()["state"] != "running")
    assert job.view()["state"] == "cancelled"
    assert not os.path.exists(out)
    assert not slot.cancel()                     # nothing left to cancel


def test_one_job_at_a_time(fake_godot, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_GODOT_DELAY", "0.05")
    slot = jobs.Jobs()
    out = str(tmp_path / "m.avi")
    slot.start("capture", "first", lambda j: j.runner(
        fake_godot + ["--write-movie", out, "--quit-after", "600", "x"]))
    with pytest.raises(jobs.Busy):
        slot.start("cut", "second", lambda j: None)
    slot.cancel()
    assert wait_for(lambda: slot.view()["state"] == "cancelled")
    second = slot.start("cut", "second", lambda j: {"made": 1})
    assert wait_for(lambda: second.view()["state"] == "done")
    assert slot.view()["result"] == {"made": 1}


def test_a_failure_is_kept_for_the_page(tmp_path):
    slot = jobs.Jobs()

    def work(job):
        raise capture.CaptureError("Godot exited 1 and wrote no movie")

    job = slot.start("capture", "showcase", work)
    assert wait_for(lambda: job.view()["state"] == "failed")
    assert "wrote no movie" in slot.view()["error"]


def test_a_capture_through_the_runner_writes_its_movie_and_removes_override(
        repo, tmp_path, fake_godot):
    repo.write("project.godot", "config_version=5\n")
    data = manifest.load(repo.manifest)
    run = next(iter(data["runs"]))
    slot = jobs.Jobs()
    godot = godot_program(tmp_path, fake_godot)
    job = slot.start("capture", run, lambda j: capture.capture(
        data, repo.root, run, godot=godot, runner=j.runner)[0])
    assert wait_for(lambda: job.view()["state"] != "running", 60), job.view()
    view = job.view()
    assert view["state"] == "done", view
    assert os.path.isfile(view["result"])
    assert not os.path.exists(repo.path("override.cfg"))
    assert media.read_sidecar(view["result"])["run"] == run


def test_cancelling_a_capture_through_a_shim_stops_the_child_too(
        repo, tmp_path, fake_godot, monkeypatch):
    monkeypatch.setenv("FAKE_GODOT_DELAY", "0.05")
    repo.write("project.godot", "config_version=5\n")
    data = manifest.load(repo.manifest)
    run = next(iter(data["runs"]))
    data["runs"][run]["seconds"] = 60
    slot = jobs.Jobs()
    godot = godot_program(tmp_path, fake_godot)
    job = slot.start("capture", run, lambda j: capture.capture(
        data, repo.root, run, godot=godot, runner=j.runner))
    assert wait_for(lambda: (job.view()["progress"] or 0) > 0, 30), job.view()
    slot.cancel()
    assert wait_for(lambda: job.view()["state"] == "cancelled", 30), job.view()
    captures = manifest.path(data, "captures", repo.root)
    time.sleep(0.3)                           # a child left running would write again
    assert os.listdir(captures) == []
    assert not os.path.exists(repo.path("override.cfg"))


@needs_ffmpeg
def test_a_cut_reports_ffmpegs_progress_and_can_be_cancelled(repo):
    source = make_capture(repo.path("marketing", "captures", "long.avi"), seconds=40,
                          size="1920x1080")
    data = manifest.load(repo.manifest)
    slot = jobs.Jobs()
    job = slot.start("cut", "long", lambda j: cut.cut(
        data, repo.root, source, "long", hook="h", runner=j.runner), steps=2)
    assert wait_for(lambda: (job.view()["progress"] or 0) > 0.02, 60), job.view()
    assert job.view()["note"] == "ffmpeg is cutting"
    slot.cancel()
    assert wait_for(lambda: job.view()["state"] == "cancelled", 30), job.view()
    assert not os.path.exists(repo.path("marketing", "cuts", "long-vertical.mp4"))


@needs_ffmpeg
def test_a_cut_runs_to_the_end_through_the_runner(repo):
    source = make_capture(repo.path("marketing", "captures", "short.avi"), seconds=4)
    data = manifest.load(repo.manifest)
    slot = jobs.Jobs()
    job = slot.start("cut", "short", lambda j: [
        out for out, _, _ in cut.cut(data, repo.root, source, "short", hook="h",
                                     runner=j.runner)], steps=2)
    assert wait_for(lambda: job.view()["state"] != "running", 120), job.view()
    view = job.view()
    assert view["state"] == "done", view
    assert view["progress"] == 1.0 and view["step"] == 2
    assert all(os.path.isfile(p) for p in view["result"])
