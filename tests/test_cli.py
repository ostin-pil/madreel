import io
import json
import os

import pytest

from madreel import cli, ledger, media

from conftest import make_capture, needs_ffmpeg


def run(repo, *argv):
    stream = io.StringIO()
    code = cli.main(["--repo", repo.root] + list(argv), stream=stream)
    return code, stream.getvalue()


def fake_cut(repo, name="pov-01", shape="vertical"):
    out = repo.path("marketing", "cuts", "%s-%s.mp4" % (name, shape))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as handle:
        handle.write(b"not really a video")
    media.write_sidecar(out, {
        "kind": "cut", "name": name, "shape": shape, "hook": "strangest-frame",
        "format": "pov", "sound": "game", "seconds": 20.0, "loop": True,
        "captions": [], "end_card": "Wishlist on Steam", "sha256": media.sha256(out),
        "source": {"run": "showcase", "build": {"commit": "a" * 40}},
    })
    return out


def test_a_verb_the_manifest_does_not_allow_is_refused(repo):
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [cut]")
    code, out = run(repo, "report")
    assert code == 2 and "does not allow 'report'" in out


def test_ledger_add_list_link_manual_and_report(repo):
    out = fake_cut(repo)
    code, text = run(repo, "ledger", "add", "--cut", out, "--platform", "tiktok",
                     "--url", "https://www.tiktok.com/@a/video/42", "--posted", "2026-12-15")
    assert code == 0, text
    assert "recorded pov-01-tiktok" in text
    assert "utm_content=pov-01-tiktok" in text and "/app/480/" in text

    code, text = run(repo, "ledger", "list")
    assert "pov-01-tiktok" in text and "strangest-frame" in text

    code, text = run(repo, "link", "pov-01-tiktok")
    assert text.startswith("https://store.steampowered.com/app/480/?utm_source=tiktok")

    code, text = run(repo, "track", "manual", "pov-01-tiktok", "--views", "2000",
                     "--avg-percent", "75")
    assert code == 0, text

    csv_path = repo.write("utm.csv", "UTM Content,Visits,Wishlists\npov-01-tiktok,80,6\n")
    code, text = run(repo, "track", "steam", csv_path)
    assert code == 0 and "wishlists 6" in text

    code, text = run(repo, "report")
    assert code == 0 and "strangest-frame" in text and "3.00" in text

    code, text = run(repo, "report", "--json")
    data = json.loads(text)
    assert data["groups"][0]["wishlists"] == 6 and data["groups"][0]["views"] == 2000


def test_ledger_add_refuses_a_file_changed_since_its_cut(repo):
    out = fake_cut(repo)
    with open(out, "ab") as handle:
        handle.write(b"edited")
    code, text = run(repo, "ledger", "add", "--cut", out, "--platform", "tiktok")
    assert code == 2 and "has changed since madreel cut it" in text


def test_ledger_add_needs_a_cut_sidecar(repo):
    stray = repo.write("stray.mp4", "x")
    code, text = run(repo, "ledger", "add", "--cut", stray, "--platform", "tiktok")
    assert code == 2 and "no cut sidecar" in text


def test_manual_numbers_need_a_ledger_record(repo):
    code, text = run(repo, "track", "manual", "nope", "--views", "1")
    assert code == 2 and "no record nope" in text


def test_secret_list_shows_known_names_without_values(repo, store):
    store.values["youtube-client-id"] = "secret-client-id-value"
    code, text = run(repo, "secret", "list")
    assert "youtube-client-id" in text and "store" in text
    assert "secret-client-id-value" not in text
    assert "youtube-refresh-token" in text and "unset" in text


@needs_ffmpeg
def test_cut_from_the_command_line(repo):
    source = make_capture(repo.path("marketing", "captures", "showcase.avi"), seconds=4)
    caps = repo.write("caps.txt", "0 2 hello\n")
    code, text = run(repo, "cut", source, "--name", "cli-01", "--hook", "h",
                     "--captions", caps, "--shape", "vertical")
    assert code == 0, text
    assert "marketing/cuts/cli-01-vertical.mp4  1080x1920, 3.50 s, loops" in text


def test_check_reports_the_manifest_and_tools(repo, monkeypatch):
    monkeypatch.setenv("MADREEL_GODOT", "definitely-not-a-program-here")
    code, text = run(repo, "check")
    assert "allows    capture, cut, ledger, track, report" in text
    assert "run       showcase: res://capture/showcase.tscn, up to 40 s" in text
    assert "godot     missing" in text and code == 1
