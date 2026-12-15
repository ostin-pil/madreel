"""This repository is public. Nothing personal, secret or borrowed goes in it.

Every file git tracks (or would track, before the first commit) is scanned for
a path on someone's machine and for credential-shaped strings. A third check
reads words from `.git/info/public-deny`, one a line, if that file exists. It
lives inside `.git`, so it is never committed: the names it guards against
would themselves leak if this test listed them. On CI the file is absent and
that check passes empty; on the machine where commits are made it is not.
"""

import io
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PERSONAL = re.compile(
    r"[A-Za-z]:[\\/]+Users[\\/]+(?!someone\b)\w+"
    r"|(?<![\w.])/(?:Users|home)/(?!someone\b|runner\b)\w+",
    re.I,
)
SECRET = re.compile(
    r"ya29\.[A-Za-z0-9_-]{20,}"          # a Google access token
    r"|1//[A-Za-z0-9_-]{30,}"            # a Google refresh token
    r"|GOCSPX-[A-Za-z0-9_-]{20,}"        # a Google OAuth client secret
    r"|AIza[0-9A-Za-z_-]{35}"            # a Google API key
    r"|gh[pousr]_[A-Za-z0-9]{30,}"       # a GitHub token
    r"|act\.[A-Za-z0-9!*_-]{30,}"        # a TikTok access token
)


def tracked():
    done = subprocess.run(
        ["git", "-C", ROOT, "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True, text=True,
    )
    if done.returncode != 0:
        pytest.skip("not a git checkout")
    return [f for f in done.stdout.splitlines() if f and os.path.isfile(os.path.join(ROOT, f))]


def text_of(rel):
    try:
        return io.open(os.path.join(ROOT, rel), encoding="utf-8").read()
    except UnicodeDecodeError:
        return ""


def deny_words():
    path = os.path.join(ROOT, ".git", "info", "public-deny")
    if not os.path.isfile(path):
        return []
    with io.open(path, encoding="utf-8") as handle:
        return [w.strip() for w in handle if w.strip() and not w.startswith("#")]


def test_no_personal_paths():
    found = [(rel, m.group(0)) for rel in tracked() for m in PERSONAL.finditer(text_of(rel))]
    assert found == []


def test_no_credentials():
    found = [(rel, m.group(0)[:12] + "...") for rel in tracked()
             for m in SECRET.finditer(text_of(rel))]
    assert found == []


def test_no_denied_words():
    words = deny_words()
    if not words:
        return
    pattern = re.compile(r"\b(%s)\b" % "|".join(re.escape(w) for w in words), re.I)
    found = []
    for rel in tracked():
        if pattern.search(rel):
            found.append((rel, "(file name)"))
        for number, line in enumerate(text_of(rel).splitlines(), 1):
            if pattern.search(line):
                found.append((rel, number))
    assert found == []


def test_the_guard_patterns_catch_what_they_should():
    # Built in pieces, so this file does not trip its own scan.
    assert PERSONAL.search("C:\\Users\\" + "alice\\game")
    assert PERSONAL.search("see /home/" + "alice/x")
    assert not PERSONAL.search("C:\\Users\\someone\\game")
    assert SECRET.search("ya29." + "a" * 30)
    assert not SECRET.search("GOCSPX-client-secret-value")
