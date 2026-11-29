"""D8 radial: edge families, the family-off rule and the grouped chord's grouping (wiki/radial.py)."""

import pytest

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import radial


def test_family_off_only_when_more_than_half():
    assert radial.default_off({"family": 6, "work": 4}) == ["family"]
    assert radial.default_off({"family": 5, "work": 5}) == []
    assert radial.default_off({"family": 9}) == []              # nothing else to show: stays on
    assert radial.default_off({"work": 9, "family": 1}) == []


def test_family_of_follows_the_link_kinds():
    assert radial.family_of("Family") == "family" and radial.family_of("Associate") == "family"
    assert radial.family_of("Membership") == "work" and radial.family_of("Ownership") == "money"
    assert radial.family_of("Nonsense") == "other"


def nodes(*specs):
    return {b: {"s": s, "k": s, "t": b, "g": g} for b, s, g in specs}


def test_grouping_order_house_org_neighbour_type():
    n = nodes(("a", "Person", [0]), ("b", "Person", []), ("c", "Person", []), ("o", "Organization", []),
              ("d", "Person", []), ("e", "Position", []), ("x", "Vessel", []), ("y", "Vessel", []))
    edges = [["b", "o", "Membership"], ["c", "o", "Employment"], ["e", "a", "Occupancy"], ["x", "y", "Ownership"]]
    g = radial.grouping(n, edges, group_names=["House of A"])
    of, arcs = g["of"], g["arcs"]
    assert arcs[of["a"]] == {"t": "House of A", "kind": "group"}
    assert of["e"] == of["a"]                                    # a position joins its holder's house
    assert arcs[of["b"]]["kind"] == "org" and of["b"] == of["c"] == of["o"]
    assert arcs[of["x"]]["kind"] == "type" and of["x"] == of["y"]
    assert of["d"] == "other" and arcs["other"]["t"] == "Other"  # alone in its type: joins Other


def test_grouping_country_before_type():
    n = nodes(("a", "Company", []), ("b", "Company", []), ("c", "Person", []))
    g = radial.grouping(n, [], country=lambda b: "Chile" if b != "c" else None)
    assert g["of"]["a"] == g["of"]["b"] and g["arcs"][g["of"]["a"]] == {"t": "Chile", "kind": "country"}


@pytest.mark.parametrize("demo", ["demo-pollard", "mapsaud"])
def test_every_entry_has_an_arc_and_the_page_carries_the_chips(demo, demos):
    w = site.Wiki(demos / demo)
    m = radial.model(w, Links(static=False))
    assert set(m["grouping"]["of"]) == set(m["nodes"]) and set(m["grouping"]["of"].values()) <= set(m["grouping"]["arcs"])
    assert set(m["kinds"]) == {e[2] for e in m["edges"]} and "family" in m["kindNames"]
    html = radial.render(w, Links(static=False))
    assert "id=radial-chips" in html and "id=radial-modes" in html and "/geo/vendor/d3.min.js" in html
    assert "d3.min.js" not in radial.render(w, Links(static=True))


def test_a_stake_carries_its_spans_and_a_sale_ends_it(demos):
    """The Plaza Hotel (mapsaud): Trump's stake runs 1988 to its sale in 1995, Al-Waleed's from 1995 to 2004; the
    Graph and the Radial draw a stake only while it is held (viewside.js `held`)."""
    w = site.Wiki(demos / "mapsaud")
    m = radial.model(w, Links(static=False))
    t = lambda b: m["nodes"][b]["t"]
    spans = {t(e[0]): e[5] for e in m["edges"] if e[2] == "Ownership" and t(e[1]) == "Plaza Hotel"}
    assert spans["Donald Trump"] == [[1988, 1995]] and spans["Alwaleed bin Talal"] == [[1995, 2004]]
    assert all(len(e) == 5 for e in m["edges"] if e[2] != "Ownership")
