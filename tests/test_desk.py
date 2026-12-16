import http.client
import json
import os
import re
import threading
import time

import pytest

from madreel import desk as desk_mod
from madreel import ledger, manifest, media, metrics

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "madreel", "desk", "desk.html")


def fake_cut(repo, name, shape, body=b"0123456789" * 1000, hook="strangest-frame"):
    out = repo.path("marketing", "cuts", "%s-%s.mp4" % (name, shape))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as handle:
        handle.write(body)
    media.write_sidecar(out, {
        "kind": "cut", "name": name, "shape": shape, "hook": hook, "format": "pov",
        "sound": "game", "seconds": 20.0, "loop": shape == "vertical", "width": 1080,
        "height": 1920, "captions": ["POV: five minutes"], "end_card": "Wishlist on Steam",
        "sha256": media.sha256(out),
        "source": {"run": "showcase", "build": {"commit": "a" * 40, "dirty": False}},
    })
    return out


class Running(object):
    def __init__(self, made):
        self.desk = made
        self.ready = threading.Event()
        self.thread = threading.Thread(target=desk_mod.serve, args=(made,),
                                       kwargs={"port": 0, "ready": self._ready}, daemon=True)
        self.thread.start()
        assert self.ready.wait(5)

    def _ready(self, server, url):
        self.server, self.port = server, server.server_address[1]
        self.ready.set()

    def request(self, method, path, body=None, headers=None, token=True, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = dict(headers or {})
        if host:
            headers["Host"] = host
        if token and method == "POST":
            headers["X-Madreel-Token"] = self.desk.token
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=body, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        return res, raw

    def json(self, method, path, body=None, **kw):
        res, raw = self.request(method, path, body, **kw)
        return res.status, json.loads(raw)

    def stop(self):
        self.server.shutdown()


@pytest.fixture
def running(repo):
    started = []

    def start(fetch=None):
        data = manifest.load(repo.manifest)
        made = desk_mod.Desk(data, repo.manifest, repo.root, fetch=fetch)
        r = Running(made)
        started.append(r)
        return r

    yield start
    for r in started:
        r.stop()


def test_the_desk_needs_report_allowed(repo):
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [cut]")
    data = manifest.load(repo.manifest)
    with pytest.raises(manifest.ManifestError, match="does not allow 'report'"):
        desk_mod.Desk(data, repo.manifest, repo.root)


def test_the_page_carries_its_token_and_reaches_no_other_site(repo, running):
    r = running()
    res, raw = r.request("GET", "/")
    page = raw.decode()
    assert res.status == 200 and r.desk.token in page
    assert "connect-src 'self'" in res.getheader("Content-Security-Policy")
    assert '"product": "Example Game"' in page
    assert not re.search(r"(src|href)=\"https?://", page)


def test_the_page_never_writes_markup_from_data():
    text = open(PAGE, encoding="utf-8").read()
    assert "innerHTML" not in text and "outerHTML" not in text
    assert "insertAdjacentHTML" not in text and "document.write" not in text


def test_a_foreign_host_is_refused(repo, running):
    r = running()
    res, _ = r.request("GET", "/api/cuts", host="evil.example")
    assert res.status == 403
    res, _ = r.request("POST", "/api/manual", body={"id": "x"}, host="evil.example")
    assert res.status == 403


def test_a_write_without_the_token_is_refused(repo, running):
    r = running()
    status, body = r.json("POST", "/api/manual", {"id": "x", "views": 1}, token=False)
    assert status == 403 and "reload" in body["error"]
    status, body = r.json("POST", "/api/manual", {"id": "x", "views": 1},
                          headers={"X-Madreel-Token": "guess"}, token=False)
    assert status == 403


def test_cuts_group_both_shapes_and_show_what_was_posted(repo, running):
    fake_cut(repo, "pov-01", "vertical")
    fake_cut(repo, "pov-01", "horizontal")
    fake_cut(repo, "other-02", "vertical", hook="before-after")
    repo.write("marketing/cuts/notes.json", "{}")
    r = running()
    status, cuts = r.json("GET", "/api/cuts")
    assert status == 200
    by = {c["name"]: c for c in cuts}
    assert set(by["pov-01"]["shapes"]) == {"vertical", "horizontal"}
    assert by["pov-01"]["build"]["commit"] == "a" * 40 and by["pov-01"]["posted"] == []
    status, out = r.json("POST", "/api/post", {
        "cut": "pov-01", "shape": "vertical", "platform": "tiktok",
        "url": "https://www.tiktok.com/@a/video/42", "posted": "2026-12-16"})
    assert status == 200, out
    assert out["record"]["id"] == "pov-01-tiktok"
    assert "utm_content=pov-01-tiktok" in out["steam_link"]
    _, cuts = r.json("GET", "/api/cuts")
    assert {c["name"]: c for c in cuts}["pov-01"]["posted"][0]["platform"] == "tiktok"
    assert ledger.load(repo.path("marketing", "videos.jsonl"))[0]["build"]["commit"] == "a" * 40


def test_post_follows_the_same_rules_as_the_command_line(repo, running):
    fake_cut(repo, "wide-01", "horizontal")
    r = running()
    status, out = r.json("POST", "/api/post", {"cut": "wide-01", "shape": "horizontal",
                                              "platform": "tiktok", "posted": "2026-12-16"})
    assert status == 400 and "takes vertical" in out["error"]
    status, out = r.json("POST", "/api/post", {"cut": "../x", "shape": "vertical", "platform": "tiktok"})
    assert status == 400 and "no vertical cut" in out["error"]
    status, _ = r.json("POST", "/api/post", {"cut": "wide-01", "shape": "horizontal",
                                            "platform": "steam", "posted": "2026-12-16"})
    assert status == 200
    status, out = r.json("POST", "/api/post", {"cut": "wide-01", "shape": "horizontal",
                                              "platform": "steam", "posted": "2026-12-16"})
    assert status == 400 and "already in the ledger" in out["error"]


def test_post_is_refused_when_the_manifest_does_not_allow_ledger(repo, running):
    repo.edit_manifest("allow: [capture, cut, ledger, track, report]", "allow: [report]")
    fake_cut(repo, "pov-01", "vertical")
    r = running()
    status, out = r.json("POST", "/api/post", {"cut": "pov-01", "shape": "vertical",
                                              "platform": "tiktok"})
    assert status == 400 and "does not allow 'ledger'" in out["error"]
    status, out = r.json("POST", "/api/youtube")
    assert status == 400 and "does not allow 'track'" in out["error"]


def test_media_streams_with_ranges_and_only_cuts(repo, running):
    body = bytes(range(256)) * 40
    fake_cut(repo, "pov-01", "vertical", body=body)
    r = running()
    res, raw = r.request("GET", "/media/pov-01-vertical.mp4")
    assert res.status == 200 and raw == body and res.getheader("Accept-Ranges") == "bytes"
    res, raw = r.request("GET", "/media/pov-01-vertical.mp4", headers={"Range": "bytes=100-199"})
    assert res.status == 206 and raw == body[100:200]
    assert res.getheader("Content-Range") == "bytes 100-199/%d" % len(body)
    res, raw = r.request("GET", "/media/pov-01-vertical.mp4", headers={"Range": "bytes=-10"})
    assert res.status == 206 and raw == body[-10:]
    res, _ = r.request("GET", "/media/pov-01-vertical.mp4", headers={"Range": "bytes=999999-"})
    assert res.status == 416
    for bad in ("/media/..%2F..%2F.claude%2Fmadreel-manifest.md", "/media/pov-01-vertical.json",
                "/media/..%5Cpov-01-vertical.mp4"):
        res, _ = r.request("GET", bad)
        assert res.status == 404, bad


def test_manual_numbers_and_the_video_screen(repo, running):
    fake_cut(repo, "pov-01", "vertical")
    r = running()
    r.json("POST", "/api/post", {"cut": "pov-01", "shape": "vertical", "platform": "tiktok",
                                 "posted": "2026-12-16"})
    status, out = r.json("POST", "/api/manual", {"id": "pov-01-tiktok", "views": "1500",
                                                "average_view_percentage": "71.5", "note": "from the app"})
    assert status == 200 and out["views"] == 1500 and out["average_view_percentage"] == 71.5
    status, out = r.json("POST", "/api/manual", {"id": "pov-01-tiktok"})
    assert status == 400 and "at least one number" in out["error"]
    status, out = r.json("POST", "/api/manual", {"id": "nope", "views": 3})
    assert status == 400 and "no record nope" in out["error"]
    status, out = r.json("POST", "/api/manual", {"id": "pov-01-tiktok", "views": "lots"})
    assert status == 400
    status, video = r.json("GET", "/api/video?id=pov-01-tiktok")
    assert status == 200 and video["record"]["hook"] == "strangest-frame"
    assert [s["views"] for s in video["snapshots"]] == [1500]
    assert video["record"]["steam_link"].startswith("https://store.steampowered.com/app/480/")


def test_a_steam_export_is_read_and_a_copy_kept(repo, running):
    fake_cut(repo, "pov-01", "vertical")
    r = running()
    r.json("POST", "/api/post", {"cut": "pov-01", "shape": "vertical", "platform": "tiktok",
                                 "posted": "2026-12-16"})
    r.json("POST", "/api/manual", {"id": "pov-01-tiktok", "views": 2000})
    csv = b"UTM Content,Visits,Wishlists\npov-01-tiktok,90,8\nreddit,5,1\n"
    status, out = r.json("POST", "/api/steam?from=2026-12-01&to=2026-12-12", csv,
                         headers={"Content-Type": "text/csv"})
    assert status == 200, out
    assert out["kept"].startswith("marketing/steam/utm-") and out["kept"].endswith(".csv")
    with open(repo.path(*out["kept"].split("/")), "rb") as handle:
        assert handle.read() == csv
    snaps = metrics.load(repo.path("marketing", "metrics.jsonl"))
    steam = [s for s in snaps if s["source"] == "steam-utm"]
    assert steam[0]["period"] == {"from": "2026-12-01", "to": "2026-12-12"}
    assert steam[0]["export"] == out["kept"]
    status, rows = r.json("GET", "/api/ledger")
    assert rows[0]["wishlists"] == 8 and rows[0]["views"] == 2000
    status, rep = r.json("GET", "/api/report?by=platform")
    assert rep["groups"][0]["wishlists_per_1k_views"] == 4.0 and rep["unmatched"] == {"reddit": 1}
    status, out = r.json("POST", "/api/steam", b"Date,Visits\n1,2\n", headers={"Content-Type": "text/csv"})
    assert status == 400 and "headers are" in out["error"]
    status, out = r.json("GET", "/api/report?by=colour")
    assert status == 400


def test_youtube_refresh_runs_in_the_background(repo, running):
    fake_cut(repo, "pov-01", "vertical")
    gate = threading.Event()

    def fetch(records):
        gate.wait(5)
        return [metrics.snapshot("youtube", video=r["id"], views=77) for r in records]

    r = running(fetch=fetch)
    r.json("POST", "/api/post", {"cut": "pov-01", "shape": "vertical", "platform": "youtube-shorts",
                                 "url": "https://youtube.com/shorts/dQw4w9WgXcQ", "posted": "2026-12-16"})
    status, job = r.json("POST", "/api/youtube")
    assert status == 200 and job["state"] == "running"
    status, again = r.json("POST", "/api/youtube")
    assert again["state"] == "running"
    gate.set()
    for _ in range(50):
        _, job = r.json("GET", "/api/job")
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job == {"state": "done", "snapshots": 1}
    _, rows = r.json("GET", "/api/ledger")
    assert rows[0]["views"] == 77


def test_a_failed_youtube_read_is_reported(repo, running):
    def fetch(records):
        raise RuntimeError("quota exceeded")

    r = running(fetch=fetch)
    r.json("POST", "/api/youtube")
    for _ in range(50):
        _, job = r.json("GET", "/api/job")
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job == {"state": "failed", "error": "quota exceeded"}


def test_an_oversized_upload_is_refused(repo, running):
    r = running()
    conn = http.client.HTTPConnection("127.0.0.1", r.port, timeout=10)
    conn.putrequest("POST", "/api/steam")
    conn.putheader("X-Madreel-Token", r.desk.token)
    conn.putheader("Content-Length", str(desk_mod.MAX_UPLOAD + 1))
    conn.endheaders()
    res = conn.getresponse()
    assert res.status == 413
    conn.close()
