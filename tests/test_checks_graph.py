"""checks.graph: the relationship graph's shape, over entities by H id; read only, never builds."""
from _checks_archive import P, make, make_stale, tree

from hydra.checks import graph


def _star(n=7, extra=None):
    recs = [P("hub", "Person", name="Pat Hub")]
    for i in range(n):
        recs += [P(f"s{i}", "Person", name=f"Spoke {chr(65 + i)}son", **({"notes": extra[i]} if extra and i in extra else {})),
                 P(f"a{i}", "Associate", notes=f"Spoke {chr(65 + i)}son knew Pat Hub.", person="hub", associate=f"s{i}")]
    return recs


def _events():
    return [P("p1", "Person", name="Ann Early"), P("p2", "Person", name="Bob Later"), P("p3", "Organization", name="Acme Works"),
            P("lone", "Person", name="Lone Wolf"),
            P("e1", "Event", name="Meeting", involved=["p1", "p2"], organizer="p3"),
            P("e2", "Event", name="Nobody came"),
            P("pl", "Place", name="Springfield"), P("g1", "GeoLink", entity="p1", location="pl", role="residence")]


def test_a_shape_alone_is_never_a_finding(tmp_path):
    root = make(tmp_path, _star())
    r = graph.graph_metrics(root)
    assert not r["stale"] and r["findings"] == []
    top = r["shape"]["hub"][0]
    assert top["title"] == "Pat Hub" and top["ties"] == 7 and top["share"] == 1.0
    assert r["shape"]["stars"][0]["degree"] == 7 and r["shape"]["core"]["k"] == 1
    assert r["shape"]["brokers"]["count"] == 1 and r["shape"]["bridges"]["count"] == 7
    assert r["counted"]["entities"] == 8 and r["counted"]["edges"] == 7
    node = r["snapshot"]["nodes"][top["entity"]]
    assert top["entity"].startswith("H-") and node["degree"] == 7 and node["hub"] == 1.0 and node["component"] == 0


def test_star_with_a_sentence_naming_two_spokes(tmp_path):
    root = make(tmp_path, _star(extra={0: "Spoke Ason met Spoke Bson in Cairo."}))
    f = graph.graph_metrics(root)["findings"]
    assert [x["measure"] for x in f] == ["spokes-named-together"]
    assert f[0]["entity"].startswith("H-") and f[0]["check"] == "graph" and f[0]["records"] == ["s0"]
    nodes = graph.graph_metrics(root)["snapshot"]["nodes"]
    assert f[0]["entities"][0] == f[0]["entity"]                      # the star first, then the two spokes
    assert [nodes[h]["title"] for h in f[0]["entities"]] == ["Pat Hub", "Spoke Ason", "Spoke Bson"]
    assert f[0]["entity_records"][f[0]["entities"][1]] == ["s0"]


def test_unlinked_centrals_need_a_sentence_naming_both(tmp_path):
    def build(note):
        recs = []
        for hub in ("h1", "h2"):
            recs.append(P(hub, "Person", name=f"Hub {hub} Person", **({"notes": note} if note and hub == "h1" else {})))
            for i in range(3):
                recs += [P(f"{hub}s{i}", "Person", name=f"Spoke {hub} {chr(65 + i)}"),
                         P(f"{hub}a{i}", "Associate", person=hub, associate=f"{hub}s{i}")]
        return recs
    assert graph.graph_metrics(make(tmp_path / "a", build(None)))["findings"] == []
    got = graph.graph_metrics(make(tmp_path / "b", build("Hub h1 Person met Hub h2 Person in Rome.")))["findings"]
    assert {f["measure"] for f in got} == {"central-unlinked"} and got[0]["records"] == ["h1"]
    assert len(got[0]["entities"]) == 2 and all(h.startswith("H-") for h in got[0]["entities"])
    assert sorted(r for rs in got[0]["entity_records"].values() for r in rs) == ["h1", "h2"]


def test_island_is_a_finding_only_with_a_sentence(tmp_path):
    bare = _star(3) + [P("x", "Person", name="Xavier Alone")]
    assert graph.graph_metrics(make(tmp_path / "a", bare))["findings"] == []
    r = graph.graph_metrics(make(tmp_path / "b", _star(3) + [P("x", "Person", name="Xavier Alone", notes="Xavier Alone dined with Yves Alone."),
                                                              P("y", "Person", name="Yves Alone", notes="Yves Alone dined with Xavier Alone.")]))
    isl = r["findings"][0]
    assert isl["measure"] == "island-named-with" and "Xavier Alone" in isl["what"] and isl["records"] == ["x", "y"]
    assert isl["entities"][0] == isl["entity"] and sorted(isl["entity_records"][h][0] for h in isl["entities"]) == ["x", "y"]
    assert r["shape"]["islands"]["legal"] == 2


def test_nodes_are_entities_and_merged_records_are_one(tmp_path):
    recs = _star(6) + [P("hub2", "Person", name="Pat Hub", idNumber="X1"), P("hub", "Person", name="Pat Hub", idNumber="X1")][1:]
    r = graph.graph_metrics(make(tmp_path, recs))
    assert all(h.startswith("H-") for h in r["snapshot"]["nodes"])
    assert r["counted"]["entities"] == 7


def test_events_connect_their_participants(tmp_path):
    root = make(tmp_path, _events())
    r = graph.graph_metrics(root)
    c = r["counted"]
    assert c["mode"] == "events" and c["connectors"] == "project"
    assert c["events_without_participants"] == 1 and r["findings"] == []
    assert r["shape"]["events"] == {"with_participants": 1, "without_participants": 1, "as_nodes": 0}
    assert c["edges"] == 3                                     # 3 participant pairs through e1; the Place is context
    assert c["geolinks"] == 0 and c["geolinks_to_context_places"] == 1
    assert c["connected_share_relations_only"] == 0.0 and c["connected_share"] == 0.75
    assert "Meeting" not in {n["title"] for n in r["snapshot"]["nodes"].values()}
    assert r["snapshot"]["edge_records"] == ["e1"]
    old = graph.graph_metrics(root, mode="relations")
    assert old["counted"]["edges"] == 0 and old["counted"]["connected_share"] == 0.0 and old["counted"]["mode"] == "relations"


def test_bipartite_keeps_events_as_connector_nodes(tmp_path):
    r = graph.graph_metrics(make(tmp_path, _events()), connectors="bipartite")
    nodes = r["snapshot"]["nodes"]
    ev = [n for n in nodes.values() if n["kind"] == "event"]
    assert [n["title"] for n in ev] == ["Meeting"] and ev[0]["degree"] == 3
    assert r["counted"]["entities"] == 4 and r["snapshot"]["edges"] == 3      # 3 event-participant edges


def test_scope_limits_the_flags_not_the_metrics(tmp_path):
    root = make(tmp_path, _star(extra={0: "Spoke Ason met Spoke Bson."}) + [P("lone", "Person", name="Lone Wolf")])
    whole = graph.graph_metrics(root)
    only = graph.graph_metrics(root, scope=["lone"])
    assert [f["measure"] for f in whole["findings"]] == ["spokes-named-together"] and only["findings"] == []
    assert only["snapshot"]["nodes"] == whole["snapshot"]["nodes"]
    assert graph.graph_metrics(root, scope=["a0"])["findings"] and not graph.graph_metrics(root, scope=[])["findings"]


def test_delta_entities_added_without_edges(tmp_path):
    root = make(tmp_path, _star(3))
    before = graph.graph_metrics(root)["snapshot"]
    recs = _star(3) + [P("n1", "Person", name="Nina New"), P("n2", "Person", name="Nils New")]
    (root / "collections" / "chk.json").write_text(__import__("json").dumps(recs), encoding="utf-8")
    from hydra.universe import build
    build.build(root)
    d = graph.graph_delta(root, before)
    assert not d["stale"] and len(d["delta"]["entities_added"]) == 2 and d["delta"]["edge_records_added"] == []
    assert [f["measure"] for f in d["findings"]] == ["added-without-ties"]
    assert d["findings"][0]["entities"] == d["delta"]["entities_added"]


def test_stale_universe_is_reported_and_nothing_is_written(tmp_path):
    root = make(tmp_path, _star())
    make_stale(root)
    before = tree(root)
    r = graph.graph_metrics(root)
    d = graph.graph_delta(root, {"entities": [], "edges": 0, "edge_records": []})
    assert r["stale"] and r["findings"] == [] and r["shape"] is None and d["stale"]
    assert tree(root) == before


def test_no_universe_layer_is_stale(tmp_path):
    root = make(tmp_path, _star(2), built=False)
    assert graph.graph_metrics(root)["stale"]


def test_geolink_ties_an_entity_to_a_place_in_scope(tmp_path):
    root = make(tmp_path, _events())
    (root / ".hydra" / "rules" / "scope.yaml").write_text("context: []\n", encoding="utf-8")
    from hydra.universe import build
    build.build(root)
    r = graph.graph_metrics(root)
    assert r["counted"]["geolinks_to_context_places"] == 0 and r["counted"]["edges"] == 4 and any(x.endswith("g1") for x in r["snapshot"]["edge_records"])


def test_a_shared_event_is_not_a_stated_tie(tmp_path):
    recs = []
    for hub in ("h1", "h2"):
        recs.append(P(hub, "Person", name=f"Hub {hub} Person", **({"notes": "Hub h1 Person met Hub h2 Person in Rome."} if hub == "h1" else {})))
        for i in range(3):
            recs += [P(f"{hub}s{i}", "Person", name=f"Spoke {hub} {chr(65 + i)}"),
                     P(f"{hub}a{i}", "Associate", person=hub, associate=f"{hub}s{i}")]
    recs.append(P("ev", "Event", name="Rome meeting", involved=["h1", "h2"]))
    root = make(tmp_path, recs)
    assert [f["measure"] for f in graph.graph_metrics(root)["findings"]] == ["central-unlinked"]


def test_island_is_never_named_with_the_top_hub(tmp_path):
    root = make(tmp_path, _star(3) + [P("x", "Person", name="Xavier Alone", notes="Xavier Alone dined with Pat Hub.")])
    assert graph.graph_metrics(root)["findings"] == []


def test_islands_named_together_are_flagged_and_capped_at_three(tmp_path):
    names = ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]
    recs = _star(3) + [P(f"i{i}", "Person", name=f"{n} Person", notes=f"{n} Person and Zulu Person dined.") for i, n in enumerate(names)]
    recs.append(P("z", "Person", name="Zulu Person", notes="Zulu Person dined."))
    f = graph.graph_metrics(make(tmp_path, recs))["findings"]
    assert [x["measure"] for x in f] == ["island-named-with"] * 3 and all(x["records"] for x in f)
