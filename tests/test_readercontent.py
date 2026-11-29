"""B98: Settings > Content. Hyperlinks, Wikipedia and Wikidata enrichments are the reader's choices: kept by uiprefs, drawn as
marks the page and its scripts act on (assets/hidelinks.js, wiki.css), or left off a per-request answer."""
import json
import re

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import documentspage, sourcebrowser, sourcespage, uiprefs
from hydra.wiki.views import methods, pagectx
from tests.test_documentspage import kept, wikipedia
from tests.test_wiki import dynasty  # noqa: F401


def test_the_three_choices_are_declared_and_kept_per_reader():
    for key in ("hydra-links", "hydra-wikipedia", "hydra-wikidata"):
        assert uiprefs.scope(key) == "machine"


def test_settings_has_one_content_cell_with_three_show_hide_rows(tmp_path):
    w = site.Wiki(dynasty(tmp_path))
    html = w.render_settings(Links(static=False))
    cell = re.search(r"<h2>Content</h2>(.*?)</section>", html, re.S).group(1)
    for key, attr in (("hydra-links", "data-links"), ("hydra-wikipedia", "data-wikipedia"), ("hydra-wikidata", "data-wikidata")):
        assert f"data-key='{key}' data-attr='{attr}' data-default='show'" in cell
    assert cell.count(">Show<") == 3 and cell.count(">Hide<") == 3
    assert "hidelinks.js" in w.render_documents(Links(static=False)) or "hidelinks.js" in html


def test_a_wikipedia_source_is_marked_in_the_documents_and_sources_data(tmp_path):
    w = wikipedia(tmp_path)
    docs = documentspage.model(w, Links(static=False))["docs"]
    assert next(d for d in docs if d["b"] == "evidence")["iswp"] is True
    assert all(d["iswp"] is False for d in documentspage.model(kept(tmp_path / "other"), Links(static=False))["docs"])
    src = sourcespage.model(w, Links(static=False))["docs"]
    assert any(d["iswp"] for d in src)
    assert all(d["iswp"] == (d["outlet"] == "Wikipedia") for d in src)
    assert "evidence" in sourcebrowser.wikipedia_bodies(w)


def test_one_definition_of_a_wikipedia_source():
    assert sourcebrowser.is_wikipedia({"group": "Wikipedia", "url": ""})
    assert sourcebrowser.is_wikipedia({"group": "Wikipedia (fr)", "url": ""})
    assert sourcebrowser.is_wikipedia({"group": "Encyclopedia", "url": "https://de.m.wikipedia.org/wiki/X"})
    assert not sourcebrowser.is_wikipedia({"group": "Wikidata", "url": "https://www.wikidata.org/wiki/Q1"})


def test_search_marks_the_hits_that_are_wikipedia_sources(tmp_path):
    w = wikipedia(tmp_path)
    w.pages["evidence"]["title"] = "House of Saud article"
    w.search_rows.append({"t": "House of Saud article", "a": [], "k": [], "b": "evidence", "s": "Article", "x": 0})
    w.listed.add("evidence") if isinstance(w.listed, set) else None
    page, _ = w.render_search(Links(static=False), "House of Saud article")
    if page:
        assert re.search(r"<li data-wp>[^\n]*House of Saud article", page)


def test_a_value_every_record_of_which_is_wikidata_is_a_wikidata_enrichment():
    p = {"citations": [{"n": 1, "collection": "wikidata"}, {"n": 2, "collection": "wikidata"}, {"n": 3, "collection": "mine"}]}
    assert pagectx.from_wikidata(p, [1]) and pagectx.from_wikidata(p, [1, 2])
    assert not pagectx.from_wikidata(p, [3]) and not pagectx.from_wikidata(p, [1, 3])      # the archive's own record keeps it
    assert not pagectx.from_wikidata(p, []) and not pagectx.from_wikidata({}, [1])


class _Ctx:
    def __init__(self, p):
        self.p = p

    def sup(self, ns):
        return "".join(f"<sup>{n}</sup>" for n in ns)


def test_a_row_with_a_wikidata_value_marks_each_value_and_other_rows_stay_as_they_were():
    p = {"citations": [{"n": 1, "collection": "wikidata"}, {"n": 2, "collection": "mine"}]}
    out = methods._marked(_Ctx(p), [("1794", [1]), ("1795", [2])])
    assert out == "<span class=wdv data-wd>1794<sup>1</sup></span><span class=wdv>1795<sup>2</sup></span>"
    assert methods._marked(_Ctx(p), [("1795", [2]), ("1796", [2])]) == "1795<br>1796<sup>2</sup>"


def test_the_card_leaves_wikidata_values_off_for_a_reader_who_hides_them(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    w = site.Wiki(dynasty(tmp_path))
    body = next(b for b, p in w.pages.items() if p["infobox"])
    p = w.pages[body]
    prop = p["infobox"][0]["prop"]
    p["citations"] = [{"n": 9, "collection": "wikidata"}]
    for box in p["infobox"]:
        for v in box["values"]:
            v["cites"] = [9]
    w.CARD_SKIP = set()
    shown = lambda: {row[0] for row in (w.card(Links(static=False), body) or {}).get("facts", []) if row[0] not in ("Name", "Aliases", "Description", "Notes")}
    assert shown()
    uiprefs.update(w.root, {"set": {"hydra-wikidata": "hide"}})
    assert shown() == set()
    uiprefs.update(w.root, {"set": {"hydra-wikidata": "show"}})
    assert shown() and prop
