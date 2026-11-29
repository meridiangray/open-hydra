"""The right rail (wiki/viewside.py, assets/viewside.js): ONE component on every page with a side panel, with one Find.
On a copy of mapsaud: every such page renders the shared rail (no second card or host of its own), and the Find reaches an
entity by an alias ("MBS") on every page, past the Filter."""
import http.client
import json
import re
import threading
from pathlib import Path

import pytest

from hydra.universe import build as ubuild
from hydra.wiki import site

# every page with a right side panel; each must draw THE rail
PAGES = ("/collections", "/sources", "/review", "/labelling", "/domains", "/timeline", "/org", "/graph", "/radial", "/map")
MBS = "4cxp9h50faep"                        # Mohammed bin Salman Al Saud, alias "MBS"
VIEWSIDE = Path(__file__).resolve().parents[1] / "src" / "hydra" / "wiki" / "assets" / "viewside.js"


@pytest.fixture(scope="module")
def served(demos, tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("HYDRA_BASEMAP_DIR", str(tmp_path_factory.mktemp("basemap")))
        root = demos / "mapsaud"
        ubuild.build(root)                  # the demo's pages can be older than its canon (re-minted ids); /act/find reads both
        httpd, w = site.serve(root, 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield httpd.server_address[1]
        finally:
            httpd.shutdown()
            httpd.server_close()


def get(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    c.request("GET", path)
    r = c.getresponse()
    return r.status, r.read().decode("utf-8", "replace")


def rail_data(html):
    m = re.search(r"id=vside-data>(.*?)</script>", html, re.S)
    return json.loads(m.group(1)) if m else None


def test_every_page_with_a_side_panel_draws_the_shared_rail(served):
    for path in PAGES:
        status, html = get(served, path)
        assert status == 200, path
        assert html.count("data-right-rail") == 1, f"{path}: no shared right rail"
        assert "class=vs-find" in html and re.search(r"/viewside\.[0-9a-f]+\.js", html) and rail_data(html) is not None, path
        for gone in ("entcard.js", "HydraEntCard", "cl-side", "sp-side", "id=lb-list", "id=rv-list", "Name contains", "lb-q"):
            assert gone not in html, f"{path}: {gone}"
    for path in ("/collections", "/sources"):                    # the page's own pane is the rail's first tab
        assert "data-tab=page" in get(served, path)[1]


def test_the_find_reaches_an_alias_on_every_page(served):
    """A page's own entities are matched by title and alias in the browser (the rail's `al`); every other entity of the
    archive comes from /act/find, the strict lookup's search. Either way "MBS" finds Mohammed bin Salman."""
    status, body = get(served, "/act/find?q=MBS")
    hits = json.loads(body)
    assert status == 200 and hits and hits[0]["b"] == MBS and hits[0]["s"] == "Person" and "r" in hits[0]["on"]
    for path in PAGES:
        d = rail_data(get(served, path)[1])
        if MBS in d.get("on", {}) or MBS in d["al"]:             # among the view's own: its alias rides with the rail's data
            assert "MBS" in d["al"][MBS], path
    assert json.loads(get(served, "/act/find?q=Kingdom%20Holding")[1])[0]["t"] == "Kingdom Holding Company"


def test_the_find_looks_past_the_filter():
    """The Find matches every entity of the view (Object.keys(N)), not the Filter's `kept`; the Filter has no name box."""
    js = VIEWSIDE.read_text(encoding="utf-8")
    assert re.search(r"const shown = FQ \? \(inFavs \? favs : Object\.keys\(N\)[^;]*\.filter\(b => found\(b, FQ\)\)", js)
    found = re.search(r"const found = [^;]+;", js).group(0)
    assert "shows" not in found and "AL[b]" in found and "plain(" in found
    assert "S.q" not in js and "named(" not in js
