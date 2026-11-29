"""The shared GSAP motion (assets/motion.js): the Org Chart and the Graph load it between gsap and their own script,
it exposes what both use, and neither keeps a copy of it."""

import pytest

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.look import assets
from hydra.wiki.views import graph, orgchart

PAGES = {"orgchart": ("orgchart.js", orgchart), "graph": ("graph.js", graph)}


@pytest.fixture(scope="module")
def wiki(demos):
    return site.Wiki(demos / "demo-pollard")


@pytest.mark.parametrize("name", PAGES)
def test_the_page_loads_gsap_then_motion_then_its_script(wiki, name):
    script, view = PAGES[name]
    html = view.render(wiki, Links(static=False), {})
    order = [html.index(x) for x in ("/geo/vendor/gsap.min.js", "hydra-asset:motion.js", f"hydra-asset:{script}")]
    assert order == sorted(order) and len(set(order)) == 3


def test_motion_exposes_what_both_charts_use():
    src = assets.text("motion.js")
    assert "window.HydraMotion" in src
    for name in ("G", "REDUCED", "EASE", "OUT", "MOVE", "T", "hold", "instant"):
        assert name in src.split("return {", 1)[1], name
    for script, _ in PAGES.values():
        js = assets.text(script)
        assert "HydraMotion" in js
        assert "window.gsap" not in js and "matchMedia" not in js and "get('slow')" not in js     # no copy of motion.js
