import io
import os
import shutil
import subprocess

import pytest

from madreel import journal, secrets

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXAMPLE = os.path.join(ROOT, "examples", "madreel-manifest.md")

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
# CI sets this where it installs ffmpeg, so the cut tests cannot pass by being
# skipped there.
if os.environ.get("MADREEL_REQUIRE_FFMPEG") and not HAVE_FFMPEG:
    raise RuntimeError("MADREEL_REQUIRE_FFMPEG is set and ffmpeg is not on the PATH")
needs_ffmpeg = pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg is not installed")


class Repo(object):
    """A game repository in a temporary folder, with the example manifest."""

    def __init__(self, root):
        self.root = str(root)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    @property
    def manifest(self):
        return self.path(".claude", "madreel-manifest.md")

    def write_manifest(self, text):
        os.makedirs(self.path(".claude"), exist_ok=True)
        with io.open(self.manifest, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)

    def edit_manifest(self, old, new):
        text = io.open(self.manifest, encoding="utf-8").read()
        assert old in text, old
        self.write_manifest(text.replace(old, new))

    def write(self, rel, text):
        target = self.path(*rel.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with io.open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return target


@pytest.fixture
def repo(tmp_path):
    made = Repo(tmp_path)
    made.write_manifest(io.open(EXAMPLE, encoding="utf-8").read())
    return made


class FakeStore(object):
    """An in-memory credential store. No test reaches a real vault."""

    backend_name = "tests.FakeStore"

    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        return self.values.pop(name, None) is not None


@pytest.fixture
def store(monkeypatch):
    made = FakeStore()
    monkeypatch.setattr(secrets, "_store", lambda: made)
    return made


@pytest.fixture(autouse=True)
def never_a_real_vault(monkeypatch):
    """A mistake in substituting the store must fail, not write to a keychain."""
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    monkeypatch.delenv("MADREEL_SECRET_BACKEND", raising=False)
    for name in list(os.environ):
        if name.startswith("MADREEL_SECRET_"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(secrets, "_STORE", None)


@pytest.fixture(autouse=True)
def journal_written_by_the_cli():
    """A desk started by one test must not sign the next test's journal lines."""
    journal.set_actor("cli")
    yield
    journal.set_actor("cli")


@pytest.fixture(autouse=True)
def never_this_machines_config(monkeypatch, tmp_path_factory):
    """Each test gets its own madreel config, so a path saved on the machine
    running the suite never decides where a test finds Godot."""
    folder = tmp_path_factory.mktemp("config")
    monkeypatch.setenv("MADREEL_CONFIG", os.path.join(str(folder), "config.json"))
    for name in ("MADREEL_GODOT",):
        monkeypatch.delenv(name, raising=False)


# A ramp that slides sideways a few levels a frame, so every pixel changes over
# time. ffmpeg's test pattern is mostly still colour bars in the middle, where a
# vertical crop looks.
SLIDING = "color=c=black:size=320x180:rate=30,format=gray,geq=lum='mod(X*2+N*5\\,256)'"


def make_capture(path, seconds=6, size="1280x720", audio=True, sliding=False):
    """A synthetic capture: a moving test pattern, MJPEG in AVI like Godot's."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pattern = SLIDING if sliding else "testsrc2=size=%s:rate=30" % size
    argv = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", pattern]
    if audio:
        argv += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]
    argv += ["-t", str(seconds), "-c:v", "mjpeg", "-q:v", "5"]
    if audio:
        argv += ["-c:a", "pcm_s16le"]
    argv.append(path)
    subprocess.run(argv, check=True)
    return path
