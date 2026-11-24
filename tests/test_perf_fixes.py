"""P1-perf: the shortcuts that make a write and a page cheaper, and that each leave the output as it was."""
import base64
import json
import threading
import urllib.request

from hydra.archive import layout
from hydra.geo import register, shapes
from hydra.universe import build as ubuild
from hydra.wiki import site
from hydra.wiki.pages import archiveconf as ac

from test_archiveconf import PNG, root  # noqa: F401  (the fixture)


def _live(root):
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(path):
        return urllib.request.urlopen(url + path).read().decode()

    def post(path, data):
        req = urllib.request.Request(url + path, json.dumps(data).encode(), {"Content-Type": "application/json", "X-Hydra-Review": "1"})
        return json.loads(urllib.request.urlopen(req).read())
    return httpd, w, get, post


def test_box_hits_is_what_intersects_bbox_asks():
    g = {"type": "Polygon", "coordinates": [[[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]]}
    for box in ([1, 1, 1, 1], [5, 5, 5, 5], [4, 4, 6, 6], [-3, 1, -1, 2]):
        assert shapes.box_hits(shapes.bbox(g), box) == shapes.intersects_bbox(g, box)


def test_norm_name_is_cached_without_changing_what_it_says():
    for text, want in (("The Kingdom", "kingdom"), ("Café  d'Or", "cafe d or"), (12, "12"), ("", "")):
        assert register.norm_name(text) == want
        assert register.norm_name(text) == want                                  # the second answer comes from the cache


def test_a_header_alone_keeps_the_located_places_and_a_rename_recomputes_them(root):
    ac.rebuild(root)
    geo = root / layout.GEO_PARSED
    geo.mkdir(parents=True, exist_ok=True)
    (geo / "located.jsonl").write_text("", encoding="utf-8")
    (geo / "findings.json").write_text("[]", encoding="utf-8")
    (geo / "marker").write_text("kept", encoding="utf-8")
    httpd, w, get, post = _live(root)
    try:
        post("/archive/save", {"fields": {"title": "A new header"}})
        assert (geo / "marker").exists()                                         # a header moves no place
        post("/archive/save", {"fields": {"name": "A new name"}})
        assert not (geo / "marker").exists()                                     # a name can reach every title: recomputed
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_front_page_and_the_big_views_are_drawn_once_per_load(root, monkeypatch):
    ac.rebuild(root)
    calls = {"home": 0, "graph": 0}
    real_home, real_graph = site.Wiki.render_home, None
    from hydra.wiki.views import graph

    def home(self, L):
        calls["home"] += 1
        return real_home(self, L)
    real_graph = graph.render

    def draw(w, L, q=None):
        calls["graph"] += 1
        return real_graph(w, L, q) if q is not None else real_graph(w, L)
    monkeypatch.setattr(site.Wiki, "render_home", home)
    monkeypatch.setattr(graph, "render", draw)
    httpd, w, get, post = _live(root)
    try:
        assert calls["home"] == 0                                                # not drawn until someone asks
        a, b = get("/"), get("/")
        assert a == b and calls["home"] == 1
        g1, g2 = get("/graph"), get("/graph")
        assert g1 == g2 and calls["graph"] == 1
        king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
        post("/photo", {"body": king, "image": "data:image/png;base64," + base64.b64encode(PNG).decode()})
        assert calls["home"] == 1                                                # the write does not draw it
        get("/")
        get("/graph")
        assert calls["home"] == 2 and calls["graph"] == 2                        # a write makes the next ask draw it again
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_portrait_import_keeps_the_located_places(root, monkeypatch):
    from hydra.enrich import suggest
    ac.rebuild(root)
    seen = []
    real = ubuild.build
    monkeypatch.setattr(ubuild, "build", lambda r, **k: (seen.append(k), real(r, **k))[1])
    monkeypatch.setattr(suggest, "_get_image", lambda url: (PNG, "image/png"))
    w = site.Wiki(root)
    body = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    rec = suggest._record_id(w.pages[body])
    suggest.run(root, "portrait_import", {"body": body, "record": rec, "file": "File:King.png", "download": "http://x/k.png", "title": "Old King"})
    assert seen and seen[-1].get("keep_geo") is True


def test_a_geo_rebuild_compiles_the_archive_once(root, monkeypatch):
    from hydra.build import run as build
    from hydra.geo import bind
    got = []
    real_b, real_u = build.build_archive, ubuild.build
    monkeypatch.setattr(build, "build_archive", lambda r, **k: (got.append(("archive", k.get("capture"))), real_b(r, **k))[1])
    monkeypatch.setattr(ubuild, "build", lambda r, **k: (got.append(("universe", k.get("capture"))), real_u(r, **k))[1])
    bind._rebuild(root)
    arch = next(c for what, c in got if what == "archive")
    assert arch is not None and any(what == "universe" and c is arch for what, c in got)       # the universe reads that one result
