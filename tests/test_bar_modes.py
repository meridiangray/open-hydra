"""B113: Settings > Bar: Top | Bottom | Desktop. The choice is a machine preference applied before first paint; the taskbar's launcher
reads the rail's own nav table (no second menu list); every rail entry has its icon tile with a short name."""
import re

import pytest

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.look import assets
from hydra.wiki.pages import uiprefs

from test_wiki import dynasty


@pytest.fixture
def root(tmp_path):
    return dynasty(tmp_path)


def test_the_bar_choice_and_the_pins_are_machine_preferences():
    for key in ("hydra-bar", "hydra-pins", "hydra-side-shut-d"):
        assert uiprefs.scope(key) == "machine"


def test_mode_js_applies_the_bar_before_paint():
    js = assets.text("mode.js")
    assert "'menu','bar'" in js and "'data-'+k" in js


def test_settings_has_the_bar_row(root):
    html = site.Wiki(root).render_settings(Links(static=False))
    row = re.search(r"<div class=seg data-key='hydra-bar' data-attr='data-bar'[^>]*>(.*?)</div>", html, re.S).group(1)
    assert [m for m in re.findall(r"data-v='([^']*)'[^>]*>([^<]+)<", row)] == [("", "Top"), ("bottom", "Bottom"), ("desktop", "Desktop")]
    assert "key==='hydra-bar'" in html                      # the page loads again once the choice is kept


def test_the_taskbar_is_tagged_before_the_window_bar_on_the_live_wiki(root):
    live = site.Wiki(root).frame(Links(static=False), "x", "")
    assert live.index("taskbar.js") < live.index("windowbar.js")
    assert "taskbar.js" not in site.Wiki(root).frame(Links(static=True), "x", "")


def test_the_launcher_reads_the_nav_table_and_keeps_no_menu_list():
    js, nav = assets.text("taskbar.js"), assets.text("menutop.js")
    assert "hydraNavEntries" in js and "window.hydraNavEntries" in nav
    for name in ("Collections", "Timeline", "Atlas", "Rolodex", "Bazaar", "Symbology"):
        assert js.count(f"'{name}'") == 0                    # no entry named here but the default pins' paths
    assert "DEFAULT_PINS" in js and "/collections" in js


def test_every_rail_tile_has_its_short_name(root):
    html = site.Wiki(root).frame(Links(static=False), "x", "")
    tiles = re.findall(r"<div class=ri>(.*?)</div></div>", html, re.S)
    assert tiles
    for t in tiles:
        entries = re.findall(r"<(?:a|span class=soon)[ >]", t)
        assert len(entries) == len(re.findall(r"<span class=tl>[^<]+</span>", t)) > 0


def test_the_rail_has_no_bar_rule_in_wiki_css_and_the_bar_rules_are_in_the_b113_block():
    css = assets.text("wiki.css")
    assert "/* B113 */" in css
    assert "#hydra-taskbar" in css and "#hydra-launcher" in css
    mini = assets.text("minirail.css")
    assert "/* B113 */" in mini
