import datetime
import os
import subprocess
from types import SimpleNamespace

import pytest

from madreel import capture, manifest, media

NOW = datetime.datetime(2026, 12, 15, 21, 30, 0)


def test_command_records_at_a_fixed_30_fps():
    run = {"scene": "res://capture/a.tscn", "seconds": 12.5, "resolution": "1080x1920",
           "args": ["--capture-run=a", 3]}
    argv = capture.command("godot", run, "out.avi", project="proj")
    assert argv == [
        "godot", "--path", "proj", "--write-movie", "out.avi", "--fixed-fps", "30",
        "--quit-after", "375", "res://capture/a.tscn",
        "--", "--capture-run=a", "3",
    ]


def test_an_exported_build_needs_no_path():
    argv = capture.command(None, {"scene": "res://a.tscn", "seconds": 1}, "o.avi",
                           export="builds/game.exe")
    assert argv[0] == "builds/game.exe" and "--path" not in argv and "--" not in argv


def _fake_godot(writes=b"RIFF....AVI ", code=0):
    seen = {}

    def runner(argv, **kwargs):
        seen["argv"] = argv
        folder = os.path.dirname(argv[0]) if "--path" not in argv else argv[argv.index("--path") + 1]
        cfg = os.path.join(folder, "override.cfg")
        seen["override"] = open(cfg, encoding="utf-8").read() if os.path.isfile(cfg) else None
        out = argv[argv.index("--write-movie") + 1]
        if writes:
            with open(out, "wb") as handle:
                handle.write(writes)
        return SimpleNamespace(returncode=code, stdout="", stderr="godot said no" if code else "")

    return runner, seen


def test_capture_writes_the_movie_and_its_sidecar(repo):
    repo.write("project.godot", "; a project\n")
    subprocess.run(["git", "init", "-q", repo.root], check=True)
    data = manifest.load(repo.manifest)
    runner, seen = _fake_godot()
    out, warnings = capture.capture(data, repo.root, "showcase", godot="godot", runner=runner, now=NOW)
    assert out == os.path.normpath(repo.path("marketing", "captures", "showcase-20261215-213000.avi"))
    # The size goes in through override.cfg, which is gone once the run ends.
    assert "window/size/window_width_override=1920" in seen["override"]
    assert "window/size/window_height_override=1080" in seen["override"]
    assert not os.path.exists(repo.path("override.cfg"))
    # The fake movie is not a real one, so its size could not be checked.
    assert warnings and "size was not checked" in warnings[0]
    side = media.read_sidecar(out)
    assert side["run"] == "showcase" and side["fps"] == 30
    assert side["sha256"] == media.sha256(out)
    assert side["captured"] == "2026-12-15T21:30:00"
    assert side["build"] == {"commit": None, "describe": None, "dirty": None}
    assert seen["argv"][-2:] == ["--", "--capture-run=showcase"]


def test_the_build_is_the_commit_and_whether_the_tree_was_dirty(repo):
    def git(*args):
        subprocess.run(["git", "-C", repo.root, "-c", "user.name=t", "-c", "user.email=t@t"]
                       + list(args), check=True, capture_output=True)
    git("init", "-q")
    repo.write("project.godot", "; a project\n")
    git("add", "project.godot")
    git("commit", "-q", "-m", "one")
    clean = capture.build_identity(repo.root)
    assert len(clean["commit"]) == 40 and clean["dirty"] is False
    repo.write("project.godot", "; changed\n")
    assert capture.build_identity(repo.root)["dirty"] is True


def test_ogv_is_a_choice_and_anything_else_is_refused(repo):
    repo.write("project.godot", "")
    repo.edit_manifest("format: avi ", "format: ogv ")
    data = manifest.load(repo.manifest)
    runner, _ = _fake_godot()
    out, _ = capture.capture(data, repo.root, "showcase", godot="godot", runner=runner, now=NOW)
    assert out.endswith(".ogv")
    data["runs"]["showcase"]["format"] = "png"
    with pytest.raises(capture.CaptureError, match="format must be one of"):
        capture.capture(data, repo.root, "showcase", godot="godot", runner=runner, now=NOW)


def test_a_failed_run_shows_what_godot_said(repo):
    repo.write("project.godot", "")
    data = manifest.load(repo.manifest)
    runner, _ = _fake_godot(writes=None, code=1)
    with pytest.raises(capture.CaptureError, match="godot said no"):
        capture.capture(data, repo.root, "showcase", godot="godot", runner=runner, now=NOW)


def test_an_existing_override_cfg_is_never_touched(repo):
    repo.write("project.godot", "")
    mine = repo.write("override.cfg", "[display]\nmine=1\n")
    data = manifest.load(repo.manifest)
    runner, seen = _fake_godot()
    with pytest.raises(capture.CaptureError, match="will not edit yours"):
        capture.capture(data, repo.root, "showcase", godot="godot", runner=runner, now=NOW)
    assert "argv" not in seen
    assert open(mine, encoding="utf-8").read() == "[display]\nmine=1\n"


def test_override_cfg_is_removed_when_godot_fails(repo):
    repo.write("project.godot", "")
    data = manifest.load(repo.manifest)
    runner, seen = _fake_godot(writes=None, code=1)
    with pytest.raises(capture.CaptureError):
        capture.capture(data, repo.root, "showcase", godot="godot", runner=runner, now=NOW)
    assert seen["override"] and not os.path.exists(repo.path("override.cfg"))


def test_an_exported_build_gets_its_override_beside_it(repo):
    exe = repo.write("builds/game.exe", "")
    repo.edit_manifest("  # export: builds/game.exe", "  export: builds/game.exe")
    data = manifest.load(repo.manifest)
    runner, seen = _fake_godot()
    capture.capture(data, repo.root, "showcase", runner=runner, now=NOW)
    assert seen["argv"][0] == exe and "window_width_override=1920" in seen["override"]
    assert not os.path.exists(repo.path("builds", "override.cfg"))


def test_no_project_godot_is_refused(repo):
    data = manifest.load(repo.manifest)
    with pytest.raises(capture.CaptureError, match="no project.godot"):
        capture.capture(data, repo.root, "showcase", godot="godot", runner=None)


def test_godot_comes_from_the_environment(monkeypatch, tmp_path):
    fake = tmp_path / "godot-bin"
    fake.write_text("")
    monkeypatch.setenv("MADREEL_GODOT", str(fake))
    assert media.find("godot") == str(fake)
    monkeypatch.setenv("MADREEL_GODOT", str(tmp_path / "missing"))
    with pytest.raises(media.ToolError, match="MADREEL_GODOT"):
        media.find("godot")
