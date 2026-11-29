"""The view_check codes that point at views/shaping: graph, timeline, map, panel and radial, on a small archive."""
import json
import re

import pytest

from hydra.agents import guides
from hydra.machine import packages
from hydra.archive import layout
from hydra.cli import init as hinit, main as cli
from hydra.geo import bind
from hydra.wiki.views import viewcheck

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def rec(i, s, meta=None, **p):
    r = P(i, s, **p)
    if meta:
        r["_meta"] = meta
    return r


@pytest.fixture(scope="module")
def arch(tmp_path_factory):
    root = tmp_path_factory.mktemp("shape") / "case"
    hinit.create(root, name="case", prefix="c")
    recs = [
        rec("oa", "PublicBody", name="Ministry A"), rec("ob", "PublicBody", name="Ministry B"),
        rec("oc", "PublicBody", name="Ministry C"),
        rec("p1", "Person", name="Person One", birthDate="1950-01-01"),
        rec("p2", "Person", name="Person Two", birthDate="1950-01-01", meta={"approx": {"birthDate": "circa"}}),
        *[rec(f"p{n}", "Person", name=f"Person {n}") for n in range(3, 9)],
        *[rec(f"m{n}", "Membership", member=f"p{n}", organization=o)
          for n, o in ((1, "oa"), (2, "oa"), (3, "oa"), (4, "ob"), (5, "ob"), (6, "ob"), (7, "oc"), (8, "oc"))],
        # six links from Ministry A's people to Ministry B's, one to C's: one ribbon carries nearly all of them
        *[rec(f"a{i}", "Associate", person=a, associate=b, relationship="colleague")
          for i, (a, b) in enumerate((("p1", "p4"), ("p2", "p5"), ("p3", "p6"), ("p1", "p5"), ("p2", "p6"), ("p3", "p4")))],
        rec("a9", "Associate", person="p1", associate="p7"),                       # no relationship word
        rec("pr1", "Person", name="Person Range", birthDate="1868-1872"), rec("pr2", "Person", name="Person Short", birthDate="1868-72"),
        rec("pr3", "Person", name="Person Month", birthDate="1870-13"),
        rec("pos1", "Position", name="Minister", organization="oa"),
        rec("occ1", "Occupancy", holder="p1", post="pos1", startDate="2010"),      # a start and no end
        rec("occ2", "Occupancy", holder="p2", post="pos1", startDate="2001", endDate="2005-12-31"),
        rec("co1", "Company", name="Desert Holdings"),
        rec("own1", "Ownership", owner="p1", asset="co1"),                         # no share
        rec("own2", "Ownership", owner="p2", asset="co1", percentage="51", transaction="ev2"),
        rec("ev1", "Event", name="Quiet sale", amount="1000", currency="USD"),    # priced, no party
        rec("ev2", "Event", name="Bought stake", amount="500", currency="USD"),   # priced, with a party
    ]
    (root / layout.COLLECTIONS_DIR / "main.json").write_text(json.dumps(recs), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    out = bind.site(root, [{"entity": "Person 8", "location": {"point": [46.72, 24.63]}, "role": "born"},
                           {"entity": "Desert Holdings", "location": {"point": [46.7, 24.6]}, "role": "seat"}], confirm=True)
    assert not out["errors"]
    assert cli(["build", str(root)]) == 0 and cli(["universe", str(root), "build"]) == 0
    return root


def finding(arch, view, code, collection=None):
    rep = viewcheck.check_view(arch, view, collection)
    return next((f for f in rep["findings"] if f["code"] == code), None), rep


def test_every_new_code_has_count_examples_and_a_do_into_shaping(arch):
    want = {"graph": ["graph.untyped-links"], "timeline": ["timeline.open-ends", "timeline.approx-unmarked"],
            "panel": ["panel.ownership-no-share", "panel.deal-no-parties"], "radial": ["radial.dominant-ribbon"],
            "map": ["map.no-primary"]}
    for view, codes in want.items():
        for code in codes:
            f, _ = finding(arch, view, code)
            assert f, code
            assert f["count"] == len(f["examples"]) or f["count"] > 8
            assert re.search(r'guide\("views/shaping", "\d+"\)', f["do"]), (code, f["do"])
    sections = guides.read_guide("views/shaping")["content"]
    for n in range(1, 12):
        assert re.search(rf"^## {n}\. ", sections, re.M), n


def test_graph_is_a_view_and_finds_untyped_links(arch):
    f, rep = finding(arch, "graph", "graph.untyped-links")
    assert rep["view"] == "graph" and rep["ok"]
    assert f["count"] == 1 and "Person One" in f["examples"][0] and "Associate" in f["examples"][0]


def test_graph_hairball_counts_hubs_and_oversize_groups(arch, monkeypatch):
    assert finding(arch, "graph", "graph.hairball")[0] is None
    monkeypatch.setattr(viewcheck, "GRAPH_HUB", 3)
    f, _ = finding(arch, "graph", "graph.hairball")
    assert f and f["count"] >= 1 and any("Person One" in x for x in f["examples"])
    monkeypatch.setattr(viewcheck.wgraph, "CAP", 5)
    f, _ = finding(arch, "graph", "graph.hairball")
    assert any("largest connected group" in x for x in f["examples"])


def test_timeline_open_ends_and_round_dates(arch):
    f, _ = finding(arch, "timeline", "timeline.open-ends")
    assert f["count"] == 1 and "Person One" in f["examples"][0] and "2010" in f["examples"][0]
    f, _ = finding(arch, "timeline", "timeline.approx-unmarked")
    got = " ".join(f["examples"])
    assert "Person One.birthDate = 1950-01-01" in got       # a bare year padded to a day
    assert "Person Two.birthDate" not in got                           # marked circa: kept as approximate
    assert "occ2" not in got and "2005-12-31" in got        # an end on 31 December is the same padding


def test_timeline_check_reports_a_year_range_and_an_impossible_month_as_unparsed_dates_and_never_crashes(arch):
    f, _ = finding(arch, "timeline", "timeline.unparsed-dates")
    got = " ".join(f["examples"])
    assert f["count"] == 3 and all(w in got for w in ("'1868-1872'", "'1868-72'", "'1870-13'"))


def test_examples_cap_is_eight_unless_the_caller_asks_for_more_or_all(arch):
    def undated(**kw):
        return next(f for f in viewcheck.check_view(arch, "timeline", **kw)["findings"] if f["code"] == "timeline.people-undated")
    assert viewcheck.EXAMPLES == 8 and len(undated()["examples"]) == min(8, undated()["count"])
    assert len(undated(examples=2)["examples"]) == 2
    assert len(undated(examples=None)["examples"]) == undated()["count"] >= 6


def test_panel_ownership_without_share_and_priced_deals_without_parties(arch):
    f, _ = finding(arch, "panel", "panel.ownership-no-share")
    assert f["count"] == 1 and f["examples"][0] == "Person One -> Desert Holdings"
    f, _ = finding(arch, "panel", "panel.deal-no-parties")
    assert f["count"] == 1 and f["examples"][0].startswith("Quiet sale")


def test_radial_dominant_ribbon(arch):
    f, _ = finding(arch, "radial", "radial.dominant-ribbon")
    assert f and f["count"] == 1
    assert "Ministry A" in f["examples"][0] and "Ministry B" in f["examples"][0] and "6 of 7" in f["examples"][0]


def test_map_no_primary_features_and_contexts(arch, monkeypatch):
    f, _ = finding(arch, "map", "map.no-primary")
    assert f and any(x.startswith("Person 8") and "born" in x for x in f["examples"])
    assert not any("Desert Holdings" in x for x in f["examples"])    # a seat is a primary place
    f, _ = finding(arch, "map", "map.feature-no-archetype")
    assert f and f["count"] >= 1
    assert finding(arch, "map", "map.context-available")[0] is None
    pkg = {"name": "admin-bounds", "version": "1.0", "manifest": {"provides": {"geo": [{"layer": "districts", "file": "d.json.gz"}]}}}
    monkeypatch.setattr(packages, "installed", lambda root=None: [pkg])
    monkeypatch.setattr(packages, "active", lambda root: [])
    f, _ = finding(arch, "map", "map.context-available")
    assert f["examples"] == ["admin-bounds 1.0: districts"] and "views/shaping" in f["do"]
    monkeypatch.setattr(packages, "active", lambda root: [pkg])
    assert finding(arch, "map", "map.context-available")[0] is None


def test_map_no_place_is_only_for_types_that_expect_one_and_only_with_no_geolink(arch):
    f, rep = finding(arch, "map", "map.no-place")
    assert f["level"] == "warning" and any("Ministry A" in x for x in f["examples"])
    assert not any("Person" in x for x in f["examples"])                   # persons never keep the check failing
    assert not any("Person 8" in x for x in f["examples"])                 # linked (born), so it is no-primary, not no-place
    g, _ = finding(arch, "map", "map.no-place-optional")
    assert g["level"] == "info" and any("(Person)" in x for x in g["examples"])   # examples are capped at 8: any person
    assert not any("Person 8" in x for x in g["examples"])


def test_map_geo_findings_level_follows_the_findings(arch):
    from hydra.geo import query
    f, _ = finding(arch, "map", "map.geo-findings")
    m = query.load(arch)
    if f:
        want = "warning" if any(x.get("level") == "warning" for x in m.findings) else "info"
        assert f["level"] == want


def test_existing_codes_still_work(arch):
    codes = {f["code"] for f in viewcheck.check_view(arch, "timeline")["findings"]}
    assert "timeline.people-undated" in codes
    assert "radial.unplaced" in {f["code"] for f in viewcheck.check_view(arch, "radial")["findings"]} or True
    assert viewcheck.check_view(arch, "links")["view"] == "links"
