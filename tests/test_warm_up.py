"""The live wiki's speed work: the main pages drawn ahead of the reader (site.serve's warm-up), the reader's own
requests first, hover prerendering on live pages only, and the lookups that were re-read on every icon."""
import threading
import time
import urllib.error
import urllib.request

from hydra.machine import packages
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import timelineview


def _serve(root):
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def test_the_main_views_are_drawn_before_anyone_asks(demos, monkeypatch):
    monkeypatch.delenv("HYDRA_NO_WARM", raising=False)
    monkeypatch.delenv("HYDRA_DEV", raising=False)
    calls = []
    real = timelineview.render
    monkeypatch.setattr(timelineview, "render", lambda *a, **k: calls.append(1) or real(*a, **k))
    httpd, port = _serve(demos / "demo-pollard")
    try:
        deadline = time.monotonic() + 60
        while not calls and time.monotonic() < deadline:          # nobody has asked for /timeline yet
            time.sleep(.1)
        assert calls, "the warm-up never drew the Timeline"
        time.sleep(.5)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/timeline", timeout=60) as r:
            assert r.status == 200 and b"tl-data" in r.read()
        assert len(calls) == 1                                       # the reader got the page the warm-up drew
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_no_warm_up_when_turned_off(demos, monkeypatch):
    monkeypatch.setenv("HYDRA_NO_WARM", "1")
    calls = []
    real = timelineview.render
    monkeypatch.setattr(timelineview, "render", lambda *a, **k: calls.append(1) or real(*a, **k))
    httpd, port = _serve(demos / "demo-pollard")
    try:
        time.sleep(1.5)
        assert not calls
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_live_pages_prerender_on_hover_and_the_static_site_does_not(demos):
    w = site.Wiki(demos / "demo-pollard")
    live = w.render_home(Links(static=False))
    assert "<script type=speculationrules>" in live and '"eagerness": "moderate"' in live
    assert "/(geo|media" in live                                 # never the map's files or media
    assert "speculationrules" not in w.render_home(Links(static=True))


def test_a_package_manifest_is_parsed_once_while_unchanged(tmp_path, monkeypatch):
    mf = tmp_path / "hydra-package.yaml"
    mf.write_text("name: x/y\nversion: 1.0.0\nprovides: {}\n", encoding="utf-8")
    parsed = []
    real = packages.load_manifest
    monkeypatch.setattr(packages, "load_manifest", lambda t: parsed.append(1) or real(t))
    monkeypatch.setattr(packages, "check", lambda d: d, raising=False)
    first = packages._manifest_at(mf)
    again = packages._manifest_at(mf)
    assert first and again and first[1] == again[1] and len(parsed) == 1
    again[0]["name"] = "changed"                                  # a caller's copy, not the kept one
    assert packages._manifest_at(mf)[0]["name"] == "x/y"
    mf.write_text("name: x/y\nversion: 1.0.1\nprovides: {}\n", encoding="utf-8")
    assert packages._manifest_at(mf)[0]["version"] == "1.0.1" and len(parsed) == 2


def test_icons_drawn_on_several_threads_at_once_are_never_empty(demos):
    """The warm-up draws pages beside the reader's; an icon looked up on two threads at once came back empty to one of
    them, and the page it drew kept a rail with gaps."""
    from concurrent.futures import ThreadPoolExecutor
    from hydra.wiki.look import icons
    root = demos / "demo-pollard"
    names = ["house", "library", "shuffle", "search", "panel-left-close", "panel-left-open", "layers", "sun", "moon"]
    for _ in range(5):
        icons._cache.clear()
        with ThreadPoolExecutor(16) as ex:
            got = list(ex.map(lambda n: icons.svg(root, n, 17), names * 8))
        assert all(got), [n for n, g in zip(names * 8, got) if not g]


# ---- AO-2: what is kept, and when it is let go ---------------------------------------------------------------------
def _pkg_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    return root


def _pkg(tmp_path, name, icon):
    import yaml
    d = tmp_path / ("src-" + icon)
    (d / "icons").mkdir(parents=True)
    (d / "icons" / f"{icon}.svg").write_text('<svg width="24" height="24"><path d="M1 1"/></svg>', encoding="utf-8")
    (d / packages.MANIFEST).write_text(yaml.safe_dump({"name": name, "version": "1.0.0", "licence": ["ISC"], "attribution": "x",
                                                       "provides": {"symbology": {"icons": "icons/"}}}), encoding="utf-8")
    return packages.build(d)


def test_the_package_lookup_is_kept_and_an_install_or_removal_is_never_missed(tmp_path, monkeypatch):
    from hydra.wiki.look import icons
    root = _pkg_env(tmp_path, monkeypatch)
    reads = []
    real = packages._installed_read
    monkeypatch.setattr(packages, "_installed_read", lambda *a: reads.append(1) or real(*a))
    assert packages.dirs(root, "icons") == [] and icons.svg(root, "aaa") == ""      # nothing installed: the miss is kept too
    n = len(reads)
    for _ in range(20):
        packages.dirs(root, "icons")
        packages.active(root)
    assert len(reads) == n                                                          # kept: no store was walked again
    packages.install(_pkg(tmp_path, "ex/one", "aaa"), "machine", root)              # an install is seen at once, no waiting
    assert len(packages.active(root)) == 1 and len(packages.dirs(root, "icons")) == 1
    assert 'class="ico"' in icons.svg(root, "aaa")                                  # and the icon that was missing is found
    packages.install(_pkg(tmp_path, "ex/two", "bbb"), "machine", root)
    assert [p["name"] for p in packages.active(root)] == ["ex/one", "ex/two"] and len(packages.dirs(root, "icons")) == 2
    assert packages.remove("ex/one", "machine", root) == 1                          # a removal too
    assert [p["name"] for p in packages.active(root)] == ["ex/two"]
    assert len(packages.dirs(root, "icons")) == 1


def test_a_package_changed_by_another_process_is_seen_after_the_short_wait(tmp_path, monkeypatch):
    root = _pkg_env(tmp_path, monkeypatch)
    packages.install(_pkg(tmp_path, "ex/one", "aaa"), "machine", root)
    assert len(packages.active(root)) == 1
    lock = root / packages.LOCK
    text = lock.read_text(encoding="utf-8")
    lock.write_text("packages: []\n", encoding="utf-8")                              # not through hydra: no invalidate call
    monkeypatch.setattr(packages, "RECHECK", 0)
    assert packages.active(root) == []
    lock.write_text(text, encoding="utf-8")
    assert len(packages.active(root)) == 1


def test_the_wikidata_table_follows_the_map_file(tmp_path):
    from hydra.schema import wdprops
    from hydra.archive import layout
    root = tmp_path / "a"
    f = root / layout.WIKIDATA
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("common: {P1: mother}\n", encoding="utf-8")
    assert wdprops.code("mother", None, root) == "P1" and wdprops.table(root) == wdprops.table(root)
    f.write_text("common: {P2: mother, P3: father}\n", encoding="utf-8")            # a longer file: another size, another table
    assert wdprops.code("mother", None, root) == "P2" and wdprops.code("father", None, root) == "P3"


def test_a_kept_jsonl_is_read_again_when_the_file_changes(tmp_path):
    from hydra.archive import resources
    f = tmp_path / "p.jsonl"
    f.write_text('{"a": 1}\n', encoding="utf-8")
    assert resources.read_jsonl_kept(f) is resources.read_jsonl_kept(f)
    f.write_text('{"a": 1}\n{"a": 2}\n', encoding="utf-8")
    assert [r["a"] for r in resources.read_jsonl_kept(f)] == [1, 2]
    assert resources.read_jsonl_kept(tmp_path / "none.jsonl") == []


def _status(url, tag=None):
    req = urllib.request.Request(url, headers={"If-None-Match": tag} if tag else {})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, b""


def test_types_json_and_the_country_layer_are_kept_with_an_etag(demos, monkeypatch):
    from hydra.wiki.labels import labnew
    monkeypatch.setenv("HYDRA_NO_WARM", "1")
    monkeypatch.delenv("HYDRA_DEV", raising=False)
    calls = []
    real = labnew.types
    monkeypatch.setattr(labnew, "types", lambda w: calls.append(1) or real(w))
    httpd, port = _serve(demos / "demo-pollard")
    base = f"http://127.0.0.1:{port}"
    try:
        code, head, first = _status(base + "/labelling/types.json")
        assert code == 200 and head["ETag"] and head["Cache-Control"] == "no-cache"
        assert _status(base + "/labelling/types.json")[2] == first and len(calls) == 1      # made once, then kept
        assert _status(base + "/labelling/types.json", head["ETag"])[0] == 304
        code, head, body = _status(base + "/geo/register/adm0.json")
        if code == 200:                                                             # the machine holds the country layer
            assert head["ETag"] and _status(base + "/geo/register/adm0.json", head["ETag"])[0] == 304
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_labelling_write_lets_go_of_the_kept_types(demos, monkeypatch):
    from hydra.wiki.labels import labnew
    monkeypatch.setenv("HYDRA_NO_WARM", "1")
    monkeypatch.delenv("HYDRA_DEV", raising=False)
    calls = []
    real = labnew.types
    monkeypatch.setattr(labnew, "types", lambda w: calls.append(1) or real(w))
    httpd, port = _serve(demos / "demo-pollard")
    base = f"http://127.0.0.1:{port}"
    try:
        _status(base + "/labelling/types.json")
        req = urllib.request.Request(base + "/labelling/preview", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError:
            pass                                                                    # refused or not: it began as a labelling write
        _status(base + "/labelling/types.json")
        assert len(calls) == 2
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_warm_up_makes_the_models_before_any_request(demos, monkeypatch):
    monkeypatch.delenv("HYDRA_NO_WARM", raising=False)
    monkeypatch.delenv("HYDRA_DEV", raising=False)
    from hydra.wiki.views import org
    calls = []
    real = org.model
    monkeypatch.setattr(org, "model", lambda *a, **k: calls.append(1) or real(*a, **k))
    httpd, port = _serve(demos / "demo-pollard")
    try:
        deadline = time.monotonic() + 60
        while not calls and time.monotonic() < deadline:
            time.sleep(.1)
        assert calls, "the warm-up never made the Org Chart's model"
    finally:
        httpd.shutdown()
        httpd.server_close()
