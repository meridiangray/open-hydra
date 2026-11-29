"""The rail's bookmark (B46): its shade and SVG art in wiki.yaml, the SVG made safe, the header the frame draws."""
import re
from pathlib import Path

import pytest
import yaml

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.look import bookmark
from hydra.wiki.pages import archiveconf as ac

from test_wiki import dynasty

ART = (b"<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' width='600' height='200' onload='x()'>"
       b"<script>alert(1)</script><defs><linearGradient id='g'><stop offset='0' stop-color='#123'/></linearGradient></defs>"
       b"<rect width='600' height='200' fill='url(#g)' onclick='y()'/><image href='http://evil.example/a.png'/>"
       b"<a xlink:href='http://evil.example'><rect width='1' height='1' fill='url(http://evil.example/p)'/></a>"
       b"<foreignObject><div>hi</div></foreignObject><use href='#g'/></svg>")


@pytest.fixture
def root(tmp_path):
    return dynasty(tmp_path)


def conf(root):
    p = Path(root) / "universe" / "wiki.yaml"
    return (yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None) or {}


def test_clean_drops_what_could_run_or_fetch():
    out = bookmark.clean(ART).decode()
    assert "<svg" in out and "viewBox=\"0 0 600 200\"" in out and "slice" in out and "width=" not in out.split(">")[1]
    for bad in ("script", "onload", "onclick", "evil.example", "image", "foreignObject", "alert"):
        assert bad not in out
    assert "url(#g)" in out and "href=\"#g\"" in out and "linearGradient" in out


@pytest.mark.parametrize("data", [b"", b"not xml", b"<html/>", b"<!DOCTYPE svg [<!ENTITY a 'b'>]><svg viewBox='0 0 1 1'/>",
                                 b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"\xff\xfe<svg/>"])
def test_clean_refuses(data):
    with pytest.raises(bookmark.Refused):
        bookmark.clean(data)


def test_shade_and_art_are_kept_in_the_one_rail_image_key(root):
    ac.set_rail_shape(root, "circle")
    ac.set_rail_shade(root, "ink")
    assert conf(root)["rail_image"] == {"shape": "circle", "shade": "ink"}
    ac.set_rail_shape(root, "square")                                   # the shade stays when the shape goes back to default
    assert conf(root)["rail_image"] == {"shade": "ink"}
    ac.set_rail_art(root, ART)
    d = Path(root) / ac.BRAND
    assert (d / bookmark.ART).is_file() and b"script" not in (d / bookmark.ART).read_bytes()
    assert conf(root)["rail_image"] == {"shade": "ink", "art": bookmark.ART}
    got = ac.read(root)
    assert got["rail_shade"] == "ink" and got["rail_art"] is True
    ac.set_rail_shade(root, bookmark.DEFAULT)
    ac.set_rail_art(root, None)
    assert "rail_image" not in conf(root) and not (d / bookmark.ART).exists()
    assert ac.read(root)["rail_shade"] == bookmark.DEFAULT and ac.read(root)["rail_art"] is False
    with pytest.raises(ac.Refused):
        ac.set_rail_shade(root, "magenta")
    with pytest.raises(ac.Refused):
        ac.set_rail_art(root, b"<html/>")


def test_save_takes_shade_and_art_as_one_step(root):
    ac.save(root, {"rail_shade": "soft"}, art=ART)
    assert conf(root)["rail_image"] == {"shade": "soft", "art": bookmark.ART}
    with pytest.raises(ac.Refused):
        ac.save(root, {"rail_shade": "soft"}, art=b"nope")
    with pytest.raises(ac.Refused):
        ac.save(root, {"rail_shade": "neon"})
    ac.save(root, {"rail_shade": bookmark.DEFAULT}, art="clear")
    assert "rail_image" not in conf(root)


def test_frame_draws_a_fixed_header_with_shade_and_art(root):
    L = Links(static=False)
    html = site.Wiki(root).frame(L, "x", "")
    assert f"<div class='bar bm' data-shade={bookmark.DEFAULT}>" in html and "bm-art" not in html
    ac.save(root, {"rail_shade": "link"}, art=ART)
    html = site.Wiki(root).frame(L, "x", "")
    assert "<div class='bar bm art' data-shade=link>" in html and "class=bm-art src='" in html and "brand/rail-art.svg" in html
    ac.set_header(root, "Testa", "a dynasty")
    assert "bar bm art sub" in site.Wiki(root).frame(L, "x", "")
    assert "brand withlogo" in html                                     # the icon and name stay one block in the header


def test_settings_page_holds_the_control(root):
    ac.rebuild(root)
    html = site.Wiki(root).render_archive_settings(Links(static=False))
    assert "class='ac-ib bm-open'" in html and "bm-up" in html and "bm-reset" in html and "type=file class=bm-file" in html
    assert all(f"data-v={k}" in html for k in bookmark.SHADES)


def test_css_block_uses_theme_variables_only():
    css = (Path(site.__file__).parent / "assets" / "wiki.css").read_text(encoding="utf-8")
    block = css.split("/* B46: rail bookmark */", 1)[1]
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", block)
    for k in bookmark.SHADES:
        assert f"data-shade={k}]" in block or k == "tint"
