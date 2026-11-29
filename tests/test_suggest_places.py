"""Suggestions, Enrich: the places the Labels Geography tab detects in an entry's kept sources, offered to pick."""
import pytest

from hydra.enrich import suggest
from hydra.wiki.labels import labgeo, suggestview
from test_labgeo import _make, body  # noqa: F401
from hydra_mcp import core


@pytest.fixture
def arch(built, monkeypatch):
    root = core.open_archive(str(built("labgeo", _make, "geo")))
    labgeo._CACHE.clear()
    suggest._CACHE.clear()
    real = labgeo.leads
    monkeypatch.setattr(labgeo, "leads", lambda wiki, p, held, wait=False: real(wiki, p, held, True))
    return root


def _places(root, title):
    b = body(root, title)
    return b, [s for s in suggest.suggestions(root, b, True) if s["rule"] == "places"]


def test_a_detected_place_the_entry_lacks_is_offered_with_its_level(arch):
    b, rows = _places(arch, "Ann Lee")
    names = {s["label"]: s for s in rows}
    assert "Saudi Arabia" in names and names["Saudi Arabia"]["tab"] == "enrich" and names["Saudi Arabia"]["kind"] == "place"
    assert suggestview.note(names["Saudi Arabia"]) == "Country"
    assert names["Saudi Arabia"]["preview"]["src"] and "Saudi Arabia" in names["Saudi Arabia"]["preview"]["quote"]
    assert len(rows) == len({s["id"] for s in rows}) <= suggest.MAX_PLACES        # one row per place


def test_a_place_the_entry_already_holds_is_not_offered(arch):
    _b, rows = _places(arch, "Vale Holdings")
    assert "Saudi Arabia" not in {s["label"] for s in rows}


def test_the_fields_are_those_the_type_takes(arch):
    _b, ann = _places(arch, "Ann Lee")
    _b, vale = _places(arch, "Vale Holdings")
    f = {x["k"] for x in next(s for s in ann if s["label"] == "Saudi Arabia")["preview"]["fields"]}
    assert {"role:home", "prop:birthCountry"} <= f and "role:born" not in f      # a country: not a birth place of fine level
    assert "prop:nationality" not in f                                    # Ann holds one (gb) and it takes one
    assert all("role:work" not in {x["k"] for x in s["preview"]["fields"]} for s in vale)


def test_apply_writes_the_token_labels_writes_with_its_source(arch):
    b, rows = _places(arch, "Ann Lee")
    s = next(x for x in rows if x["label"] == "Saudi Arabia")
    plan = suggest.apply(arch, b, s["id"], {"field": "role:home"})
    assert plan["tool"] == "labels.apply" and plan["args"]["tokens"] == ["place:home@iso3166:SA"]
    assert plan["args"]["source"] == s["preview"]["src"]
    out = suggestview.apply(arch, b, s["id"], {"field": "role:home"})
    assert out["written"]
    labgeo._CACHE.clear()
    suggest._CACHE.clear()
    d = labgeo.data(__import__("hydra.wiki.site", fromlist=["x"]).Wiki(arch), None, b, wait=True)
    assert any(v["key"] == "iso3166:SA" for f in d["fields"] if f["k"] == "role:home" for v in f["values"])
    assert "Saudi Arabia" not in {x["label"] for x in _places(arch, "Ann Lee")[1]}


def test_a_country_goes_to_a_country_field_by_its_code(arch):
    b, rows = _places(arch, "Ann Lee")
    s = next(x for x in rows if x["label"] == "Italy")
    plan = suggest.apply(arch, b, s["id"], {"field": "prop:birthCountry"})
    assert plan["args"]["tokens"] == ["country:birthCountry@IT"]
    with pytest.raises(SystemExit):
        suggest.apply(arch, b, s["id"], {"field": "role:work"})


def test_the_cast_shows_the_field_place_and_quote(arch):
    b, rows = _places(arch, "Ann Lee")
    s = next(x for x in rows if x["label"] == "Italy")
    v = suggestview.view(arch, b, s["id"])
    assert "<select" in v["html"] and "Home" in v["html"] and "Italy" in v["html"] and "Country" in v["html"] and v["apply"]["enabled"]


def test_dismiss_hides_it_and_reset_brings_it_back(arch):
    from hydra.enrich import enrichlog
    b, rows = _places(arch, "Ann Lee")
    s = rows[0]
    out = suggestview.dismiss(arch, b, s["id"])
    assert out["key"].startswith("sug-")
    assert s["id"] not in {x["id"] for x in _places(arch, "Ann Lee")[1]}
    enrichlog.reset(arch, b)
    suggest._CACHE.clear()
    assert s["id"] in {x["id"] for x in _places(arch, "Ann Lee")[1]}


def test_nothing_is_offered_while_the_detection_is_cold(arch, monkeypatch):
    monkeypatch.setattr(labgeo, "leads", lambda wiki, p, held, wait=False: ([], [], True))
    b = body(arch, "Ann Lee")
    assert [s for s in suggest.suggestions(arch, b, True) if s["rule"] == "places"] == []
    monkeypatch.undo()


def test_a_plain_walk_of_the_entries_never_reads_the_places(arch, monkeypatch):
    monkeypatch.setattr(labgeo, "leads", lambda *a, **k: pytest.fail("the register was read"))
    assert [s for s in suggest.suggestions(arch, body(arch, "Ann Lee")) if s["rule"] == "places"] == []


def test_an_entry_with_no_location_is_offered_no_places(arch, monkeypatch):
    b = body(arch, "Ann Lee")
    real = labgeo.detected
    monkeypatch.setattr(labgeo, "detected", lambda w, bd, wait=False: {**real(w, bd, wait), "filled": {}})
    assert [s for s in suggest.suggestions(arch, b, True) if s["rule"] == "places"] == []
