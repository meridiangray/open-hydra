"""The Graph view: the archive's relationships as directed edges (wiki/graph.py), on the Pollard demo."""

import pytest

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import graph, orgchart, radial


@pytest.fixture(scope="module")
def pollard(demos):
    wiki = site.Wiki(demos / "demo-pollard")
    return wiki, graph.model(wiki, Links(static=False))


def ends(m, e):
    return m["nodes"][e[0]], m["nodes"][e[1]]


def by_title(m, title):
    return next(b for b, n in m["nodes"].items() if n["t"] == title)


def test_links_run_source_to_target(pollard):
    _, m = pollard
    for e in m["edges"]:
        a, b = ends(m, e)
        if e[2] == "Employment":                    # an employee to the employer
            assert a["s"] == "Person" and b["s"] != "Person"
        if e[2] == "Membership":                    # a member to the organization
            assert b["s"] in ("Organization", "PublicBody")
        if e[2] == "Family":                        # a person to the relative, who they are: "wife"
            assert a["s"] == b["s"] == "Person"
    sella, nyu = by_title(m, "Aviem Sella"), by_title(m, "New York University")
    assert [sella, nyu, "Membership"] == next(e[:3] for e in m["edges"] if e[:2] == [sella, nyu])
    assert not any(e[:2] == [nyu, sella] for e in m["edges"])
    pollard_, anne = by_title(m, "Jonathan Jay Pollard"), by_title(m, "Anne Henderson-Pollard")
    assert next(e for e in m["edges"] if e[:2] == [pollard_, anne])[3] == "wife"


def test_the_whole_archive_is_its_largest_component(pollard):
    _, m = pollard
    got = graph.subgraph(m)
    assert got["focus"] == "" and got["on"] == sorted(got["types"])
    linked = {x for e in got["edges"] for x in e[:2]}
    assert set(got["nodes"]) == linked and len(linked) > 10
    assert all(e[0] in got["nodes"] and e[1] in got["nodes"] for e in got["edges"])
    assert len(graph.subgraph(m, cap=5)["nodes"]) == 5


def test_a_focus_keeps_its_neighbourhood_to_the_depth(pollard):
    _, m = pollard
    sella = by_title(m, "Aviem Sella")
    one, two = graph.subgraph(m, sella, 1), graph.subgraph(m, sella, 2)
    assert {n["t"] for n in one["nodes"].values()} == {"Aviem Sella", "Israeli Air Force", "New York University",
                                                         "Jonathan Jay Pollard"}
    assert set(one["nodes"]) < set(two["nodes"])
    assert "Anne Henderson-Pollard" in {n["t"] for n in two["nodes"].values()}
    assert one["focus"] == sella
    assert graph.subgraph(m, "nobody", 1)["focus"] == ""


def test_edges_filter_the_links_and_what_they_reach(pollard):
    _, m = pollard
    sella = by_title(m, "Aviem Sella")
    got = graph.subgraph(m, sella, 2, ["Employment"])
    assert {e[2] for e in got["edges"]} == {"Employment"} and got["on"] == ["Employment"]
    assert {n["t"] for n in got["nodes"].values()} == {"Aviem Sella", "Israeli Air Force"}
    assert set(got["types"]) >= {"Employment", "Membership", "Family"}     # the chips still offer every type
    assert graph.subgraph(m, sella, 1, ["Nonesuch"])["edges"] == []


def test_a_dominant_type_starts_switched_off_in_the_whole_archive():
    types = {"Family": 90, "Membership": 8, "Ownership": 2}
    assert graph._default_edges(types) == ["Membership", "Ownership"]
    assert graph._default_edges({"Family": 5}) == ["Family"]


def test_collection_scope(pollard):
    _, m = pollard
    name = m["sets"]["collection"][0]
    got = graph.subgraph(m, c=name.upper())
    assert all(0 in m["nodes"][b]["c"] for b in got["nodes"])


def test_page_renders_with_the_vendored_script(pollard):
    wiki, _ = pollard
    html = graph.render(wiki, Links(static=False), {"focus": [by_title(pollard[1], "Aviem Sella")], "depth": ["1"]})
    assert "graph-data" in html and "/geo/vendor/d3.min.js" in html and "hydra-asset:viewside.js" in html


def test_the_org_chart_page_carries_the_cards(pollard):
    """The Org Chart: the Graph's entries as Links cards, moved by GSAP; no Radial | Directed switch of its own."""
    wiki, _ = pollard
    html = orgchart.render(wiki, Links(static=False), {"focus": [by_title(pollard[1], "Aviem Sella")], "depth": ["1"]})
    assert "oc-data" in html and "/geo/vendor/gsap.min.js" in html and "hydra-asset:linkcards.js" in html
    assert "hydra-asset:orgchart.js" in html and "id=graph-mode" not in html and "d3.min.js" not in html


def test_cards_carry_the_links_view_reading(pollard):
    """Each drawn entry its role and facts; each link where it runs (which end is above), its kind and its label."""
    wiki, m = pollard
    got = graph.subgraph(m)
    extra = orgchart.cards(wiki, Links(static=False), radial.model(wiki, Links(static=False)), got)
    assert set(extra["nodes"]) == set(got["nodes"]) and all("sub" in n for n in extra["nodes"].values())
    assert len(extra["ways"]) == len(got["edges"])
    assert all(top in (0, 1) and kind in ("parent", "other", "side") and isinstance(label, str) for top, kind, label in extra["ways"])
    for e, (top, kind, _) in zip(got["edges"], extra["ways"]):
        if e[2] == "Employment" and kind != "side":                 # the employer is the upper end, the employee under it
            assert top == 1
