"""Shared scripts and the stylesheet are files with a content hash in the name, cached for a year; pages link them."""
import re
import threading
import urllib.error
import urllib.request

import pytest

from hydra.wiki import site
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
    out, _ = site.site(root, tmp_path / "out")
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "<script src='a/act.js'>" in page and "href='wiki.css'" in page and assets.TOKEN not in page
    assert (out / "a" / "act.js").is_file() and (out / "wiki.css").is_file()
    assert "Suggestions" not in page
