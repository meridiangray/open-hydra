"""H1-fixes: the top-10 of the 2026-11-18 code-health audit, each with the case that failed before the fix."""
import http.client
import json
import threading
import time

import pytest

from hydra.enrich import enrichlog, suggest
from hydra.archive import layout, vcsread, writelock
from hydra.geo import basemap
from hydra.archive.safepath import safe_join
from hydra.wiki import site
from hydra.wiki import configgate, export
from hydra.wiki.pages import archiveconf as ac
from test_suggest import body, case, register  # noqa: F401  (the fixtures)
from test_suggest_enrich import FETCH, arch  # noqa: F401
from test_wiki import dynasty

BAD = ["../x", "..\\x", "a/../../x", "C:\\Windows\\win.ini", "C:/x", "/etc/passwd", "a\\b", "..%2Fx", "%2e%2e/x",
       "%252e%252e/x", "a/%5Cb", "", ".", "a//b", "x\0y"]


@pytest.fixture
def served(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_BASEMAP_DIR", str(tmp_path / "basemap"))
    root = dynasty(tmp_path)
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield root, httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def get(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request("GET", path)
    r = c.getresponse()
    return r.status, r.read()


# ---- 1, 2: a URL names a file only inside its folder --------------------------------------------------------------

def test_safe_join_refuses_every_way_out(tmp_path):
    (tmp_path / "ok").mkdir()
    (tmp_path / "ok" / "a.png").write_bytes(b"x")
    for bad in BAD:
        assert safe_join(tmp_path / "ok", bad) is None, bad
    assert safe_join(tmp_path / "ok", "a.png") == (tmp_path / "ok" / "a.png").resolve()
    assert safe_join(tmp_path / "ok", "a/b.png", single=True) is None


def test_geo_assets_refuse_backslash_and_drive_forms(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_BASEMAP_DIR", str(tmp_path / "basemap"))
    s = basemap.Store()
    s.save_conf(online=False)
    (tmp_path / "basemap" / "secret.txt").write_text("secret")
    for bad in ("fonts/..\\..\\secret.txt", "fonts/C:\\Windows\\win.ini", "fonts/%5C..%5Csecret.txt", "sprites/..\\secret.txt"):
        assert s.asset(bad) is None, bad


def test_the_routes_refuse_a_path_out_of_their_folder(served):
    root, port = served
    res = root / layout.RESOURCES_DIR
    (res / "brand").mkdir(parents=True, exist_ok=True)
    (res / "outside.png").write_bytes(b"\x89PNG secret")
    (res / "brand" / "logo.png").write_bytes(b"\x89PNG logo")
    assert get(port, "/brand/logo.png") == (200, b"\x89PNG logo")
    for bad in ("..%2Foutside.png", "..%5Coutside.png", "%2e%2e%2foutside.png", "C%3A%5Cx.png", "%2Fetc%2Fx.png"):
        assert get(port, "/brand/" + bad)[0] == 404, bad
    for bad in ("..%5C..%5Cx", "C%3A%5CWindows%5Cwin.ini", "fonts%2F..%5C..%5Cx"):
        assert get(port, "/geo/assets/" + bad)[0] == 404, bad
    assert get(port, "/media/..%2F..%2Fhydra.yaml")[0] == 404


# ---- 3: wiki site -o never empties what it did not write -----------------------------------------------------------

def test_site_output_is_refused_unless_it_is_new_empty_or_ours(tmp_path):
    root = dynasty(tmp_path)
    keep = tmp_path / "precious"
    keep.mkdir()
    (keep / "thesis.docx").write_text("mine")
    for out in (keep, root, root.parent, root / "collections"):
        with pytest.raises(SystemExit):
            export.site(root, out)
    assert (keep / "thesis.docx").read_text() == "mine" and (root / "collections").is_dir()
    out, _ = export.site(root, tmp_path / "out")           # new: fine, and marked
    assert (out / export.SITE_MARK).is_file()
    (out / "stale.html").write_text("old")
    export.site(root, out)                                 # ours: replaced
    assert not (out / "stale.html").exists() and (out / "index.html").is_file()
    empty = tmp_path / "empty"
    empty.mkdir()
    export.site(root, empty)                               # empty: fine
    inside, _ = export.site(root, root / "_site")          # inside the archive: written under the write lock
    assert (inside / "index.html").is_file()


# ---- 4: probe writes under the write lock, the fetch outside it -----------------------------------------------------

def test_probe_takes_the_write_lock_for_the_write_only(arch, monkeypatch):
    ann = body(arch, "Ann Lee")
    from hydra.universe import review
    seen = {}
    real = review.publish_one

    def publish(root, b, by=""):
        seen["publish"] = writelock.status(root) is not None
        return real(root, b, by=by)
    monkeypatch.setattr(review, "publish_one", publish)
    fetch = FETCH["wikidata"]

    def fetcher(p, r):
        seen["fetch"] = writelock.status(arch) is not None
        return fetch(p, r)
    got = suggest.probe(arch, ann, "wikidata", fetchers={"wikidata": fetcher})
    assert seen == {"fetch": False, "publish": True} and got["mapped"]["diff"]
    assert not list((arch / layout.CACHE_DIR / "probes" / "wikidata").glob("*.tmp"))
    assert writelock.status(arch) is None
    f = arch / layout.CACHE_DIR / "probes" / "wikidata" / f"{ann}.json"
    stamp = f.stat().st_mtime_ns
    time.sleep(0.02)
    suggest.probe(arch, ann, "wikidata", fetchers={"wikidata": lambda p, r: pytest.fail("kept")})
    assert f.stat().st_mtime_ns == stamp                 # a cache hit does not rewrite the file


# ---- 5: the network before the lock ---------------------------------------------------------------------------------

def test_fetching_a_source_holds_no_lock_until_it_writes(arch, monkeypatch):
    from hydra.wiki.labels import labelling
    from hydra.api import sources
    seen = []
    monkeypatch.setattr(sources, "page", lambda url: seen.append(("page", writelock.status(arch) is not None))
                        or {"url": url, "title": "T", "text": "Some text.", "publisher": "P", "kind": "web"})
    real = sources.fetch
    monkeypatch.setattr(sources, "fetch", lambda *a, **k: seen.append(("write", writelock.status(arch) is not None)) or real(*a, **k))
    out = labelling.add_source(arch, {"url": "https://example.org/page"})
    assert out["kept"] and seen == [("page", False), ("write", True)]
    assert writelock.status(arch) is None


def test_the_posts_that_fetch_take_no_outer_lock(served, monkeypatch):
    root, port = served
    from hydra.wiki.look import bazaar
    seen = []
    monkeypatch.setattr(bazaar, "act", lambda r, route, data: seen.append(writelock.status(root) is not None) or {"ok": True})
    for route in ("/bazaar/install", "/bazaar/registry", "/bazaar/remove"):
        c = http.client.HTTPConnection("127.0.0.1", port)
        c.request("POST", route, json.dumps({"name": "a/b"}), {"X-Hydra-Review": "1", "Content-Type": "application/json"})
        assert c.getresponse().status == 200
    assert seen == [False, False, True]


# ---- 6: /archive/save refuses before it writes ------------------------------------------------------------------------

def test_archive_save_that_is_refused_changes_nothing(tmp_path):
    root = dynasty(tmp_path)
    before_name, dirty = ac.read(root)["name"], vcsread.dirty(root)
    with pytest.raises(ac.Refused):
        ac.save(root, {"name": "Renamed", "about": "New line", "view": "nonsense"})
    got = ac.read(root)
    assert got["name"] == before_name and got["about"] == "" and vcsread.dirty(root) == dirty
    with pytest.raises(ac.Refused):
        ac.save(root, {"name": "Renamed"}, logo=(b"not a png", None))
    assert ac.read(root)["name"] == before_name


# ---- 7: an early refusal still reads the body ------------------------------------------------------------------------

def test_a_refused_post_with_a_body_gets_its_reply(served):
    root, port = served
    for route in ("/geo/site", "/archive/save", "/article/add", "/labelling/apply", "/review/answer", "/photo"):
        c = http.client.HTTPConnection("127.0.0.1", port)
        c.request("POST", route, json.dumps({"x": "y" * 400_000}), {"Content-Type": "application/json"})   # no review header
        r = c.getresponse()
        assert r.status == 403 and "error" in json.loads(r.read()), route


# ---- 8: the module-level config is applied behind a gate ---------------------------------------------------------------

def test_a_config_write_waits_for_requests_in_flight():
    gate = configgate._ConfigGate()
    order = []
    reading, release = threading.Event(), threading.Event()

    def reader():
        with gate.read():
            reading.set()
            release.wait(2)
            order.append("read done")
    t = threading.Thread(target=reader)
    t.start()
    reading.wait(2)

    def writer():
        with gate.write():
            order.append("write")
    w = threading.Thread(target=writer)
    w.start()
    time.sleep(0.1)
    assert order == []                                   # the writer is held off while a request renders
    release.set()
    t.join(), w.join()
    assert order == ["read done", "write"]
    with gate.read(), gate.read():                       # a thread already reading does not wait for itself
        pass


def test_building_a_wiki_never_shows_half_cleared_badge_rules(tmp_path):
    from hydra.wiki.look import badges
    root = dynasty(tmp_path)
    site.Wiki(root)
    stop, empty = threading.Event(), []

    def watch():
        while not stop.is_set():
            with configgate.CONFIG_GATE.read():
                if not badges.RULES:
                    empty.append(1)
    t = threading.Thread(target=watch)
    t.start()
    for _ in range(3):
        site.Wiki(root)
    stop.set()
    t.join()
    assert not empty


# ---- 9: hide and reset are recorded ------------------------------------------------------------------------------------

def test_hide_and_reset_publish_the_h_and_write_the_decision(arch):
    from test_suggest_enrich import compare
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate"})
    (row,) = enrichlog.read(arch, ann)
    decisions = lambda: (arch / layout.VERDICTS).read_text(encoding="utf-8") if (arch / layout.VERDICTS).is_file() else ""
    was = decisions()
    enrichlog.hide(arch, ann, row["id"])
    assert decisions() != was and "hdn-" in decisions()
    suggest.dismiss(arch, ann, "wkp")
    was = decisions()
    enrichlog.reset(arch, ann)
    assert decisions() != was
