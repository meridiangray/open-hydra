"""The Labels Geography tab's data (LV5-G): the fields an entry has, the + Field catalog with Wikidata codes, places named in the
entry's sources found in the local register by their exact name, and the tokens a pick stages going through the preview."""
import json

import pytest

from hydra.enrich import labels
from hydra.schema import wdprops
from hydra.cli import init as hinit
from hydra.geo import conf as gconf, register
from hydra.universe import build as ubuild
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.labels import labelling, labgeo
from hydra_mcp import core

P = lambda s, **p: {"schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
TEXT = ("Vale Holdings runs its business from Saudi Arabia. In March the board met at the Ritz-Carlton Italy to plan the year. "
        "Ann Lee flew to Italy twice and Saudi Arabia once.")


def _make(root):
    hinit.create(root, name="geo", prefix="geo", universe=True)
    root = core.open_archive(str(root))
    out = core.ingest(root, [P("Person", name="Ann Lee", nationality="gb", notes="In March the board met at the Ritz-Carlton Italy to plan the year."),
                             P("Company", name="Vale Holdings", country="sa")],
                      {"text": TEXT, "title": "A note"}, "base")
    assert out["saved"], out
    ubuild.build(root)
    return root


@pytest.fixture
def arch(built):
    return core.open_archive(str(built("labgeo", _make, "geo")))


def body(root, title):
    return next(b for b, p in labels._pages(root).items() if p["title"] == title)


def test_the_shipped_geo_roles_have_work_and_detention_with_their_wikidata_codes(arch):
    roles = gconf.load(arch)["roles"]
    assert roles["work"]["label"] == "Work location" and roles["detention"]["label"] == "Place of detention"
    assert wdprops.code("GeoLink.work") == "P937" and wdprops.code("GeoLink.detention") == "P2632"


def test_data_lists_what_a_person_has_filled_and_what_the_menu_offers(arch):
    w = site.Wiki(arch)
    d = labgeo.data(w, Links(static=False), body(arch, "Ann Lee"), wait=True)
    nat = next(f for f in d["fields"] if f["k"] == "prop:nationality")
    assert nat["code"] == "P27" and nat["fits"] == ["adm0"] and nat["values"][0]["level"] == "adm0" and nat["values"][0]["cc"] == "gb"
    assert nat["values"][0]["token"].startswith("drop:nationality@")
    by = {f["k"]: f for f in d["catalog"]}
    assert by["role:born"]["group"] == "Suggested" and by["role:born"]["code"] == "P19"
    assert by["role:detention"]["group"] == "Wikidata" and by["role:detention"]["code"] == "P2632"
    assert by["prop:citizenship"]["group"] == "Schema" and by["prop:citizenship"]["one"] is False
    assert "adm0" not in by["role:born"]["fits"] and "point" in by["role:born"]["fits"]
    json.dumps(d)                                                       # the route sends it as it is


def test_a_company_is_not_offered_a_work_location(arch):
    d = labgeo.data(site.Wiki(arch), Links(static=False), body(arch, "Vale Holdings"), wait=True)
    assert "role:work" not in {f["k"] for f in d["catalog"]}


def test_places_named_in_the_text_are_found_by_their_exact_name(arch):
    d = labgeo.data(site.Wiki(arch), Links(static=False), body(arch, "Ann Lee"), wait=True)
    names = {s["name"]: s for s in d["sources"]}
    assert "Italy" in names and names["Italy"]["levels"][0]["level"] == "adm0" and names["Italy"]["levels"][0]["key"] == "iso3166:IT"
    assert names["Italy"]["count"] >= 2 and "Italy" in names["Italy"]["quote"]
    assert "Saudi Arabia" in names                                      # not the entry's own country: Ann's is gb
    assert all(l["key"] != "iso3166:GB" for s in d["sources"] for l in s["levels"])


def test_a_phrase_that_holds_a_place_and_more_is_a_new_lead(arch):
    d = labgeo.data(site.Wiki(arch), Links(static=False), body(arch, "Ann Lee"), wait=True)
    assert [n["name"] for n in d["news"]] == ["Ritz-Carlton Italy"]
    assert "Ritz-Carlton Italy" in d["news"][0]["quote"]


def test_a_place_the_entry_already_holds_is_not_a_lead(arch):
    d = labgeo.data(site.Wiki(arch), Links(static=False), body(arch, "Vale Holdings"), wait=True)
    assert "Saudi Arabia" not in {s["name"] for s in d["sources"]}      # its country field says so


def test_levels_of_the_register(arch):
    register.store().keep(arch, ["iso3166:SA"])
    assert labgeo._level_of(arch, "iso3166:SA") == "adm0"
    assert labgeo._level_of(arch, "") == ""
    assert labgeo._big({"level": "adm0", "pop": 0}) and not labgeo._big({"level": "settlement", "pop": 900})


def test_the_pending_answer_comes_first_and_the_read_is_kept(arch):
    w, b = site.Wiki(arch), body(arch, "Ann Lee")
    labgeo._CACHE.clear()
    labgeo.data(w, Links(static=False), b)
    while labgeo._WORK:
        pass
    again = labgeo.data(w, Links(static=False), b)
    assert not again.get("pending") and again["sources"]


def test_an_unknown_entry_is_a_label_error(arch):
    with pytest.raises(labels.LabelError):
        labgeo.data(site.Wiki(arch), Links(static=False), "nobody")


def test_what_a_pick_stages_goes_through_the_preview(arch):
    ann = body(arch, "Ann Lee")
    got = labelling.preview(arch, {"entries": [ann], "tokens": "place:residence@iso3166:IT"})
    row = got["entries"][0]["rows"][0]
    assert row["ok"] and row["wd"] == "P551"
    got = labelling.preview(arch, {"entries": [ann], "tokens": "place:detention@iso3166:IT"})
    assert got["entries"][0]["rows"][0]["ok"] and got["entries"][0]["rows"][0]["wd"] == "P2632"
    src = next(s["id"] for s in labels.sources_of(arch, list(labels._pages(arch).values())) if s["title"] == "A note")
    got = labelling.preview(arch, {"entries": [ann], "tokens": "country:citizenship@IT", "source": src})
    assert got["entries"][0]["rows"][0]["ok"] and got["entries"][0]["rows"][0]["wd"] == "P27"
