import os

import pytest

from madreel import manifest


def test_the_example_manifest_loads(repo):
    data = manifest.load(repo.manifest)
    assert data["allow"] == ["capture", "cut", "ledger", "track", "report"]
    assert manifest.run(data, "showcase")["scene"] == "res://capture/showcase.tscn"
    assert manifest.path(data, "ledger", repo.root) == os.path.normpath(
        repo.path("marketing", "videos.jsonl"))


def test_a_missing_manifest_says_where_to_start(tmp_path):
    with pytest.raises(manifest.ManifestError, match="examples/madreel-manifest.md"):
        manifest.load(str(tmp_path / "nope.md"))


def test_prose_without_a_block_is_refused(repo):
    repo.write_manifest("# just prose\n")
    with pytest.raises(manifest.ManifestError, match="no fenced yaml block"):
        manifest.load(repo.manifest)


def test_a_verb_left_out_of_allow_is_refused(repo):
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [cut]")
    data = manifest.load(repo.manifest)
    manifest.require(data, "cut", repo.manifest)
    with pytest.raises(manifest.ManifestError, match="does not allow 'track'"):
        manifest.require(data, "track", repo.manifest)


def test_an_unknown_verb_is_refused(repo):
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [cut, upload]")
    with pytest.raises(manifest.ManifestError, match="'upload'"):
        manifest.load(repo.manifest)


def test_allow_is_required(repo):
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "")
    with pytest.raises(manifest.ManifestError, match="'allow' must list"):
        manifest.load(repo.manifest)


@pytest.mark.parametrize("value", [
    "C:\\\\Users\\\\someone\\\\game",
    "/Users/someone/game",
    "/home/someone/game",
    "~/game",
])
def test_a_personal_path_is_refused_anywhere(repo, value):
    repo.edit_manifest("  project: .", "  project: \"%s\"" % value)
    with pytest.raises(manifest.ManifestError, match="relative|one person's machine"):
        manifest.load(repo.manifest)


def test_godot_binary_does_not_belong_in_a_manifest(repo):
    repo.edit_manifest("  project: .", "  project: .\n  binary: godot")
    with pytest.raises(manifest.ManifestError, match="MADREEL_GODOT"):
        manifest.load(repo.manifest)


def test_res_paths_and_urls_are_not_personal():
    assert manifest.check({
        "allow": ["cut"],
        "runs": {"a": {"scene": "res://x.tscn", "seconds": 3}},
        "notes": "https://example.com/a",
    }) == []


def test_runs_are_checked(repo):
    repo.edit_manifest("    seconds: 40\n", "")
    repo.edit_manifest("resolution: 1920x1080", "resolution: big")
    with pytest.raises(manifest.ManifestError) as caught:
        manifest.load(repo.manifest)
    assert "needs 'seconds'" in str(caught.value)
    assert "1920x1080" in str(caught.value)


def test_an_unknown_run_lists_the_known_ones(repo):
    data = manifest.load(repo.manifest)
    with pytest.raises(manifest.ManifestError, match="runs: showcase"):
        manifest.run(data, "trailer")


def test_cut_settings_fill_defaults():
    settings = manifest.cut_settings({})
    assert settings["loop_seconds"] == 0.5
    assert settings["end_card"] == {"text": "Wishlist on Steam", "image": None, "seconds": 3.0}
