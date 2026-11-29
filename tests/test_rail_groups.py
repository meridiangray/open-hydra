"""B5: each rail group (Notebook, Charts, Archive) has a heading button that swaps its text list for icon buttons."""
import re

import pytest

from hydra.wiki import frame, site
from hydra.wiki.links import Links
from hydra.wiki.look import icons

from test_wiki import dynasty


@pytest.fixture
def root(tmp_path):
    return dynasty(tmp_path)


def groups(html):
    return {m.group(1): m.group(0) for m in re.finditer(r"<div class=navgroup data-g='([a-z-]+)'>.*?</div></div>", html, re.S)}


def test_live_frame_has_a_toggle_and_an_icon_for_every_entry(root):
    w = site.Wiki(root)
    html = w.frame(Links(static=False), "x", "")
    g = groups(html)
    assert set(g) == {"notebook", "charts", "archive"}
    for key, block in g.items():
        assert re.search(rf"<h2><button class=rg type=button data-g='{key}' aria-pressed=false onclick='hydraRail\(this\)'>", block)
        text = re.search(r"<div class=rl>(.*?)</div><div class=ri>", block, re.S).group(1)
        tiles = re.search(r"<div class=ri>(.*)</div></div>$", block, re.S).group(1)
        assert len(re.findall(r"<a ", text)) + len(re.findall(r"<span class=soon", text)) == len(re.findall(r"<(?:a|span class=soon)[ >]", tiles))
        for a in re.findall(r"<a [^>]*data-tip='([^']+)' aria-label='\1'[^>]*>(.*?)</a>", tiles):
            assert "<svg" in a[1]
        assert tiles.count("<svg") == tiles.count("<a ") + tiles.count("<span class=soon")
    assert "hydra-rail:" in html and "hydraRailGroup(" in html     # each group reads its choice as it is parsed, before first paint
    assert "Planned:" in g["notebook"] and "Communications" not in g["charts"]
    for soon in re.findall(r"<span class=soon[^>]*>", html):
        assert "href" not in soon


def test_every_rail_icon_exists(root):
    for name, token in frame.RAIL_ICON.items():
        assert icons.svg(root, token, 17), f"{name}: no icon file {token}.svg"


def test_every_nav_entry_has_an_icon(root):
    w = site.Wiki(root)
    html = w.frame(Links(static=False), "x", "")
    for blk in groups(html).values():
        tiles = re.search(r"<div class=ri>(.*)</div></div>$", blk, re.S).group(1)
        for t in re.findall(r"data-tip='([^']+)'", tiles):
            assert t.startswith("Planned:") or t in frame.RAIL_ICON


def test_static_frame_toggles_too_and_drops_soon(root):
    html = site.Wiki(root).frame(Links(static=True), "x", "")
    assert "button class=rg" in html and "hydraRail" in html
    assert "class=soon" not in html


def test_current_page_is_marked_in_both_lists(root):
    html = site.Wiki(root).frame(Links(static=False), "Sources", "")
    blk = groups(html)["notebook"]
    assert blk.count("aria-current=page") == 2
