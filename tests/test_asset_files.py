"""Shared scripts and the stylesheet are files with a content hash in the name, cached for a year; pages link them."""
import re
import threading
import urllib.error
import urllib.request

import pytest

from hydra.wiki import site
from hydra.wiki import export
from hydra.wiki.look import assets

from test_wiki import dynasty


def test_digest_names_follow_the_content():
    assert assets.digest(b"a") != assets.digest(b"b") and len(assets.digest(b"a")) == 8
    html = assets.link(f"x {assets.tag('act.js')} y", False)
    assert re.search(r"<script src='/a/act\.[0-9a-f]{8}\.js'>", html) and assets.TOKEN not in html
    assert "<script src='a/act.js'>" in assets.link(assets.tag("act.js"), True)


def test_live_pages_link_files_and_the_files_are_immutable(tmp_path):
    root = dynasty(tmp_path)
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        html = urllib.request.urlopen(url + "/").read().decode()
        assert assets.TOKEN not in html and "<script>" + assets.script("act.js")[:40] not in html
        css = re.search(r"<link rel=stylesheet href='(/a/wiki\.[0-9a-f]{8}\.css)'", html)
        js = re.search(r"<script src='(/a/act\.[0-9a-f]{8}\.js)'", html)
        assert css and js
        for path, kind in ((css.group(1), "text/css"), (js.group(1), "text/javascript")):
            r = urllib.request.urlopen(url + path)
            assert "immutable" in r.headers["Cache-Control"] and "max-age=31536000" in r.headers["Cache-Control"]
            assert r.headers["Content-Type"].startswith(kind)
        assert b"act.js" in urllib.request.urlopen(url + js.group(1)).read()
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(url + "/a/nothing.00000000.js")
        assert err.value.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_static_site_writes_the_scripts_beside_the_pages(tmp_path):
    root = dynasty(tmp_path)
    out, _ = export.site(root, tmp_path / "out")
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "<script src='a/act.js'>" in page and "href='wiki.css'" in page and assets.TOKEN not in page
    assert (out / "a" / "act.js").is_file() and (out / "wiki.css").is_file()
    assert "Suggestions" not in page


HASHED = re.compile(r"^/a/[A-Za-z0-9_-]+\.[0-9a-f]{8}\.(js|css)$")
FIXED = ("/geo/vendor/", "/ui/settings.js", "/theme/")      # third-party libraries and per-reader answers: no-cache, asked each time


def test_every_asset_address_is_hashed_or_asked_each_time(tmp_path):
    """A page's scripts and styles, and the modules one script imports, are all content-hashed (or revalidated): nothing can stay stale."""
    root = dynasty(tmp_path)
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    seen, mods = set(), set()
    try:
        for page in ("/", "/timeline", "/atlas", "/graph", "/org", "/radial", "/browse", "/documents", "/sources", "/collections", "/labelling", "/bazaar", "/symbology", "/settings"):
            try:
                r = urllib.request.urlopen(url + page)
            except urllib.error.HTTPError:
                continue
            assert r.headers["Cache-Control"] in ("no-cache", "no-store"), page          # a page is asked about every time
            html = r.read().decode()
            for m in re.finditer(r"<script[^>]*\ssrc=['\"]?([^'\" >]+)|<link[^>]*rel=\"?stylesheet\"?[^>]*href=['\"]?([^'\" >]+)", html):
                src = m.group(1) or m.group(2)
                if src.startswith("http") or src.startswith("data:"):
                    continue
                seen.add(src)
        assert any("/a/act." in s for s in seen) and any("/a/timelineview." in s for s in seen)
        for src in seen:
            assert HASHED.match(src) or src.startswith(FIXED), src
            if HASHED.match(src) and src.endswith(".js"):
                mods.add(src)
        for f in sorted(assets.DIR.glob("*.js")):                                       # every script as served, not only the ones these pages carry
            js = assets.resolve(f"{f.stem}.{assets.stamp(f.name)}.js")[0].decode()
            for ref in re.findall(r"""(?:import\s*\(\s*|from\s+|import\s+)['"]([^'"]+)['"]""", js):
                assert HASHED.match(ref) or "/" not in ref, (f.name, ref)                  # a bare name is the import map's (terra-draw)
        for name in ("geomap.js", "labelling.js"):                                      # the chain is followed: an edit down it changes the importer's address
            assert HASHED.match(f"/a/{name[:-3]}.{assets.stamp(name)}.js")
        assert assets.stamp("geomap.js") != assets.digest(assets.text("geomap.js").encode())
    finally:
        httpd.shutdown()
        httpd.server_close()
