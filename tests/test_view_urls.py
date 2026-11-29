"""The one address every graph view reads (wiki/viewurl.py, designs D1), on the Pollard demo."""
import json
import re

import pytest

from tests.conftest import demo_id
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import graph, org, radial, viewurl

JJP = demo_id("demo-pollard", "person-jonathan-jay-pollard")


@pytest.fixture(scope="module")
def wiki(demos):
    return site.Wiki(demos / "demo-pollard")


@pytest.fixture(scope="module")
def L():
    return Links(static=False)


def test_focus_takes_a_record_id_or_an_h_id(wiki):
    body = viewurl.resolve(wiki, {"focus": [JJP]})["focus"]
    assert body in wiki.pages
    assert viewurl.resolve(wiki, {"focus": [body]})["focus"] == body


def test_c_takes_a_key_or_a_title(wiki):
    by_key = viewurl.resolve(wiki, {"c": ["pollard-damage-assessment"]})
    assert by_key["bodies"] and "ignored" in by_key and "c" not in by_key["ignored"]
    by_title = viewurl.resolve(wiki, {"c": ["The Jonathan Jay Pollard Espionage Case: A Damage Assessment"]})
    assert by_title["bodies"] == by_key["bodies"]


def test_unknown_values_are_dropped_not_raised(wiki):
    got = viewurl.resolve(wiki, {"focus": ["nobody"], "c": ["no-such"], "depth": ["x"], "from": ["soon"], "within": ["moon"]})
    assert set(got["ignored"]) == {"focus", "c", "depth", "from", "within"}
    assert not {"focus", "bodies", "depth", "from", "within"} & set(got)


def test_a_group_key_resolves_to_its_collections(wiki, monkeypatch):
    conf = {"collections": {"pollard-damage-assessment": {}}, "collection_groups": {"case": {"title": "The case", "collections": ["pollard-damage-assessment"]}}}
    monkeypatch.setattr(viewurl.collmeta, "meta", lambda root: conf)
    got = viewurl.resolve(wiki, {"c": ["case"]})
    assert got["bodies"] and "The case" in got["names"]


def test_graph_scope_matches_the_key(wiki, L):
    m = graph.model(wiki, L)
    v = viewurl.resolve(wiki, {"c": ["pollard-damage-assessment"]})
    assert graph._scope(m, "pollard-damage-assessment", v["bodies"]) <= set(m["nodes"])
    html = graph.render(wiki, L, {"c": ["pollard-damage-assessment"], "focus": [JJP], "depth": ["1"]})
    data = json.loads(re.search(r"id=graph-data>(.*?)</script>", html).group(1))
    assert data["focus"] and data["depth"] == 1


@pytest.mark.parametrize("mod", [radial, org])
def test_views_inline_the_address(wiki, L, mod):
    html = mod.render(wiki, L, {"focus": [JJP], "edges": ["Employment,Membership"], "depth": ["3"]})
    got = json.loads(re.search(r"id=view-url>(.*?)</script>", html).group(1))
    assert got["focus"] in wiki.pages and got["edges"] == ["Employment", "Membership"] and got["depth"] == 3


def test_years_range_scope_and_ring(wiki, L):
    full = wiki.render_years(L)
    years = sorted(wiki.years)
    only = wiki.render_years(L, {"from": [str(years[-1])], "to": [str(years[-1])]})
    assert f">{years[-1]}</a>" in only and (len(years) == 1 or f">{years[0]}</a>" not in only)
    ringed = wiki.render_years(L, {"focus": [JJP]})
    assert "box-shadow" in ringed and "box-shadow" not in full
