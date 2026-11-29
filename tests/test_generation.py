"""One build id per build (G13) and the live wiki's generation (P2): what the caches keep is dropped together on a
rebuild, two archives (or a static export of one) never see each other's kept values, and the place worker (P5)
answers what the page server computed itself."""
import threading
import time
import urllib.request

import yaml

from hydra.build import run as build, freshness, gencache
from hydra.archive import collmeta, layout, resources
from hydra.geo import query, worker as gworker
from hydra.universe import build as ubuild
from hydra.wiki import site
from hydra.wiki import export
from test_labgeo import _make, body  # noqa: F401


def _serve(root):
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _stop(httpd):
    httpd.shutdown()
    httpd.server_close()


def test_a_build_stamps_its_id_and_the_code_that_made_it(built):
    root = built("labgeo", _make, "geo")
    doc = yaml.safe_load((root / layout.BUILD_YAML).read_text(encoding="utf-8"))
    assert doc["code_stamp"] == freshness.code_id() and doc["hydra_version"] and len(doc["build_id"]) == 20
    assert freshness.built_by_this_code(root)
    rep = __import__("json").loads((root / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))
    assert rep["archive_build"] == doc["build_id"] and rep["code_stamp"] == freshness.code_id() and rep["build_id"]
    text = (root / layout.BUILD_YAML).read_text(encoding="utf-8").replace(doc["code_stamp"], "0" * 24)
    (root / layout.BUILD_YAML).write_text(text, encoding="utf-8")
    assert not freshness.built_by_this_code(root)               # other code made it: rebuilt on open, never misread


def test_the_same_inputs_at_the_same_time_give_the_same_build_id(built):
    root = built("labgeo", _make, "geo")
    a = build.build_archive(root, now="2026-01-01T00:00:00+00:00")["build_id"]
    b = build.build_archive(root, now="2026-01-01T00:00:00+00:00")["build_id"]
    c = build.build_archive(root, now="2026-01-02T00:00:00+00:00")["build_id"]
    assert a == b != c


def test_a_live_wiki_keeps_values_for_its_generation_and_a_rebuild_drops_them_together(built):
    root = built("labgeo", _make, "geo")
    pages = root / layout.UNIVERSE_PARSED / "pages.jsonl"
    httpd = _serve(root)
    try:
        gen = gencache.generation(root)
        assert gen is not None and gencache.build_id(root) == httpd.current().generation != ""
        rows, model = resources.read_jsonl_kept(pages), query.load_kept(root)
        assert resources.read_jsonl_kept(pages) is rows and query.load_kept(root) is model
        ws = [0]
        real = resources.read_jsonl
        resources.read_jsonl = lambda p: ws.__setitem__(0, ws[0] + 1) or real(p)
        try:
            for _ in range(5):
                resources.read_jsonl_kept(pages)
        finally:
            resources.read_jsonl = real
        assert ws == [0]                                            # kept: neither read nor stat'ed again
        build.build_archive(root)
        ubuild.build(root)                                          # a build in this process moves the generation on
        assert gencache.generation(root) > gen
        assert resources.read_jsonl_kept(pages) is not rows and query.load_kept(root) is not model
        rows2 = resources.read_jsonl_kept(pages)
        httpd.reload_now()                                          # and so does the wiki reading the new build
        assert resources.read_jsonl_kept(pages) is not rows2
    finally:
        _stop(httpd)
    assert gencache.generation(root) is None                       # stopped: back to comparing stamps on every call


def test_hand_edits_of_files_the_build_does_not_write_are_seen_on_the_next_request(built, monkeypatch):
    monkeypatch.setenv("HYDRA_NO_WARM", "1")                        # no request of the warm-up between the two looks
    root = built("labgeo", _make, "geo")
    httpd = _serve(root)
    try:
        before = collmeta._meta_ro(root)
        text = (root / layout.MANIFEST).read_text(encoding="utf-8") + "\ncollections:\n  base:\n    title: Renamed by hand\n"
        (root / layout.MANIFEST).write_text(text, encoding="utf-8")
        assert collmeta._meta_ro(root) is before                    # within one request: not looked at again
        gencache.touch(root)                                        # the next request
        assert collmeta.collection_title(root, "base") == "Renamed by hand"
    finally:
        _stop(httpd)


def test_two_archives_and_a_static_export_never_see_each_others_values(built, tmp_path):
    a, b = built("labgeo", _make, "a"), built("labgeo", _make, "b")
    (b / layout.MANIFEST).write_text((b / layout.MANIFEST).read_text(encoding="utf-8")
                                     + "\ncollections:\n  base:\n    title: Only in B\n", encoding="utf-8")
    ha, hb = _serve(a), _serve(b)
    try:
        assert collmeta.collection_title(a, "base") != "Only in B"
        assert collmeta.collection_title(b, "base") == "Only in B"
        assert resources.read_jsonl_kept(a / layout.UNIVERSE_PARSED / "pages.jsonl") is not \
            resources.read_jsonl_kept(b / layout.UNIVERSE_PARSED / "pages.jsonl")
        out, _ = export.site(a, tmp_path / "out")                     # a static export of A, while A is served
        assert (out / "index.html").is_file()
        assert collmeta.collection_title(a, "base") != "Only in B"
    finally:
        _stop(ha)
        _stop(hb)
    assert gencache.generation(a) is None and gencache.generation(b) is None


def test_the_place_worker_answers_what_the_server_computed(built, monkeypatch):
    from hydra.enrich import suggest
    from hydra.wiki.labels import labgeo
    root = built("labgeo", _make, "geo")
    w = site.Wiki(root)
    b = body(root, "Ann Lee")
    labgeo._CACHE.clear()
    here = labgeo.detected(w, b, wait=True)
    places_here = suggest._places_for("Riyadh", ["SA"])
    worker = gworker.enable()
    try:
        labgeo._CACHE.clear()
        there = labgeo.detected(w, b, wait=True)
        assert worker.pid and there == here
        assert worker.call("places", {"text": "Riyadh", "countries": ["SA"]}, timeout=120) == places_here
        stats = worker.call("stats", {}, timeout=30)
        assert stats["ws_mb"] < gworker.LIMIT_MB
    finally:
        gworker.disable()
    assert worker.proc is None                                      # stopped with the last wiki


def test_a_band_with_places_still_being_matched_says_so_and_comes_back_complete(built, monkeypatch):
    monkeypatch.setenv("HYDRA_NO_WARM", "1")
    from hydra.wiki.labels import labgeo
    root = built("labgeo", _make, "geo")
    labgeo._CACHE.clear()
    httpd = _serve(root)
    port = httpd.server_address[1]
    try:
        b = body(root, "Ann Lee")
        assert gworker.active() is not None
        get = lambda: urllib.request.urlopen(f"http://127.0.0.1:{port}/suggest/{b}.band", timeout=120).read()
        first = get()
        deadline = time.monotonic() + 120
        got = first
        while b"data-pending" in got and time.monotonic() < deadline:
            time.sleep(.2)
            got = get()
        assert b"data-pending" not in got and b"data-sg='plc." in got
    finally:
        _stop(httpd)
    assert gworker.active() is None
