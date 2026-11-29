"""Domains (wiki/facets.py, wiki/domainspage.py): the entries by facets, from the pages' own data."""
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import facets
from tests.test_wiki import dynasty  # noqa: F401


def test_facets_read_only_what_pages_state(tmp_path):
    w = site.Wiki(dynasty(tmp_path))
    got = facets.compute(w)
    assert len(got["entities"]) == len([b for b in w.listed if b in w.pages])
    keys = {f["key"] for f in got["facets"]}
    assert "type" in keys and keys <= set(facets.FACETS)
    for e in got["entities"]:
        assert all(vs for vs in e["f"].values())                                  # a facet with no value is left out
    people = [e for e in got["entities"] if w.pages[e["b"]]["schema"] == "Person"]
    assert all(set(e["f"].get("status", [])) <= {"In office", "Deceased", "Living"} for e in people)


def test_the_page_renders_and_the_rail_links_it(tmp_path):
    w = site.Wiki(dynasty(tmp_path))
    L = Links(static=False)
    html = w.render_domains(L)
    assert "id=dm-data" in html and "dm-wrap" in html and "href='/domains'" in html
    assert "<h1>Rolodex</h1>" in html and "Rolodex" in html.split("<nav", 1)[-1] and ">Domains<" not in html
    rail = html[html.index("Notebook"):html.index("Charts", html.index("Notebook"))]
    assert "Rolodex" in rail                       # in Notebook, not Charts


def test_family_lines_start_where_a_recorded_family_splits():
    """A made-up family: one founder, one heir, then two sons with children of their own: lines start at the heir."""
    from collections import defaultdict

    class A(facets.Archive):
        def __init__(self, parents):
            self.pages = {b: {"title": b.title(), "body": b} for b in {x for kv in parents.items() for x in (kv[0], *kv[1])}}
            self.parents, self.children = defaultdict(list), defaultdict(list)
            for child, ps in parents.items():
                for p in ps:
                    self.parents[child].append(p)
                    self.children[p].append(child)
            self._up, self._below, self._head = {}, {}, {}
    a = A({"heir": ["founder"], "abe": ["heir"], "ben": ["heir"], "abe1": ["abe"], "ben1": ["ben"], "ben2": ["ben"]})
    assert a.head("founder") == "heir"                               # the founder has one child: not a split
    assert a.lineage("ben2") == ("heir", "ben", 2) and a.lineage("abe") == ("heir", "abe", 1)
    assert a.lineage("founder") is None and a.lineage("heir") is None
    lop = A({"main": ["root"], "side": ["root"], "m1": ["main"], "s1": ["side"], "m2a": ["m2"], "m3a": ["m3"],
             **{f"m{i}": ["m1"] for i in range(2, 40)}})
    assert lop.head("root") == "m1"                                  # one line holding over 90% is no split: go down it


def test_the_action_button_carries_an_entry_and_finds_one(tmp_path):
    from hydra.wiki.pages import actdata
    w = site.Wiki(dynasty(tmp_path))
    L = Links(static=False)
    b = next(b for b in w.listed if b in w.pages)
    got = actdata.entry(w, L, b)
    assert got["t"] == w.title(b) and all(a["svg"] and a["href"] for a in got["acts"])
    assert not any(a["href"] == L.page(b) or a["href"] == L.radial(b) for a in got["acts"])     # the charts are the page's, not the ring's
    assert f"href='{L.chart(b)}'".replace("&", "&amp;") in actdata.charts(w, L, b) and "In the Radial" not in actdata.charts(w, L, b) and "e-charts" in w.render_page(L, b)
    hits = actdata.find(w, L, w.title(b)[:4])
    assert hits and all(set(h) == {"b", "t", "k", "s", "on"} for h in hits) and actdata.find(w, L, "x") == []
    assert "id=act-entry" in w.render_page(L, b)
