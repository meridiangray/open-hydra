"""L6b: the geo Tools tab in Labels' rail (labelling.py geo_tools, labelling.js openTools, geotools.js `launch` / `fit`): what Python can see
of it: the kinds and icons are the Atlas's (one definition), each type of entry gets the kinds and roles that fit it, the scripts are shipped
before labelling.js, and only the pages that turn the tab on do so."""
import json
import re

from hydra.geo import conf as gconf
from hydra.wiki import site
from hydra.wiki.labels import labelling
from hydra.wiki.look import assets, mapvendor
from hydra.wiki.views import geomap

from test_labels import arch, Links     # noqa: F401  (the fixture)


def _wiki(arch, writable=True):
    w = site.Wiki(arch)
    w.writable = writable
    return w


def test_geo_tools_sends_the_atlas_kinds_and_icons_and_a_fit_for_every_type(arch, monkeypatch):
    monkeypatch.setattr(mapvendor, "missing", lambda: [])
    w = _wiki(arch)
    gt = labelling.geo_tools(w, gconf.load(w.root), ["Company", "Person", "Position"])
    assert gt["kinds"] == geomap._kinds(w) and gt["icons"] == geomap._tool_icons(w)       # one definition, the Atlas's
    assert set(gt["fit"]) == {"Company", "Person", "Position"}
    assert set(gt["fit"]["Company"]) == {"office", "site", "nearby"} and gt["fit"]["Company"]["office"] == ["site"]      # a company: Office, Site, Nearby only (CZ599)
    assert "home" not in gt["fit"]["Company"]
    assert gt["fit"]["Person"]["home"] == ["residence"] and "office" not in gt["fit"]["Person"]
    assert gt["fit"]["Person"]["vessel"] == ["aboard"] and "port" not in gt["fit"]["Person"]      # a person boards a vehicle; a port is a company's
    for fit in gt["fit"].values():
        assert all(k in gt["kinds"] and set(roles) <= set(gt["kinds"][k]["roles"]) for k, roles in fit.items())


def test_a_wiki_that_cannot_write_or_has_no_map_gets_no_tools_tab(arch, monkeypatch):
    monkeypatch.setattr(mapvendor, "missing", lambda: [])
    w = _wiki(arch, writable=False)
    assert labelling.geo_tools(w, gconf.load(w.root), ["Company"]) is None
    monkeypatch.setattr(mapvendor, "missing", lambda: ["maplibre-gl.mjs"])
    w = _wiki(arch)
    assert labelling.geo_tools(w, gconf.load(w.root), ["Company"]) is None


def test_the_labels_page_ships_geopick_and_geotools_before_its_own_script(arch, monkeypatch):
    monkeypatch.setattr(mapvendor, "missing", lambda: [])
    html = labelling.render(_wiki(arch), Links(static=False))
    data = json.loads(html.split("id=lb-data>")[1].split("</script>")[0])
    assert data["geoTools"]["kinds"] and "Company" in data["geoTools"]["fit"]
    order = [html.index(f"{assets.TOKEN}{n}.js") for n in ("geopick", "geotools", "labgeo", "labelling")]
    assert order == sorted(order)
    html = labelling.render(_wiki(arch, writable=False), Links(static=False))
    assert "geotools.js" not in html and json.loads(html.split("id=lb-data>")[1].split("</script>")[0])["geoTools"] is None


def test_labels_turns_the_tab_on_with_no_map_and_the_pop_up_mounts_it_with_one():
    js, tools = assets.text("labelling.js"), assets.text("geotools.js")
    assert re.search(r"tools: D\.geoTools && window\.HydraTools \? \{.*launch: id => openTools\(id\)", js, re.S)
    assert "map: g.map" in js and "fit: toolFit" in js and "sketch: false" in js and "tools?.dispose()" in js
    assert "launch(id)" in tools and "fit(entity)" in tools and "dispose" in tools
