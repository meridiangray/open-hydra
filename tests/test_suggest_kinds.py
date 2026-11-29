"""B97: the Wikidata search filter and the picture property follow the kind of entry. Wikidata is faked throughout."""
import io
import json

import pytest

from hydra.enrich import suggest
from hydra.wikidata import api


@pytest.mark.parametrize("schema_name,expect", [
    ("Person", "P31=Q5"), ("Company", "P31=Q4830453"), ("PublicBody", "P31=Q327333"), ("Organization", "P31=Q43229"),
    ("Place", "P31=Q515"), ("Vessel", "P31=Q11446"), ("Airplane", "P31=Q197"), ("Event", "P31=Q1190554")])
def test_each_main_kind_has_its_own_statement_filter(schema_name, expect):
    flt = suggest._search_filter(schema_name)
    assert flt.startswith("haswbstatement:") and expect in flt.split(":", 1)[1].split("|")


def test_alternatives_are_or_joined_and_unknown_kinds_stay_unfiltered():
    assert suggest._search_filter("Company").count("|") == 3
    assert suggest._search_filter("Document") == "" and suggest._search_filter(None) == ""
    assert suggest._search_filter("PublicBody") != suggest._search_filter("Organization")      # the specific row wins


def _snak(v):
    return {"mainsnak": {"snaktype": "value", "datavalue": {"type": "string", "value": v}}}


def _read(monkeypatch, schema_name, claims):
    monkeypatch.setattr(api, "fetch", lambda qids, cache, refs=True: {"Q1": {"claims": claims}})
    monkeypatch.setattr(suggest, "_qid", lambda page: "Q1")
    meta = {"query": {"pages": {"1": {"imageinfo": [{"extmetadata": {"LicenseShortName": {"value": "CC0"}}}]}}}}
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=30: io.BytesIO(json.dumps(meta).encode()))
    return suggest._src_p18({"schema": schema_name}, {"root": "."})


def test_a_company_gets_its_logo_as_a_logo(monkeypatch):
    raw = _read(monkeypatch, "Company", {"P154": [_snak("Acme logo.svg")], "P18": [_snak("HQ.jpg")]})
    assert (raw["file"], raw["prop"], raw["role"], raw["licence"]) == ("Acme logo.svg", "P154", "logo", "CC0")
    assert suggest._map_p18(None, {}, raw)["role"] == "logo"


def test_a_person_gets_p18_as_a_portrait_and_ignores_a_logo(monkeypatch):
    raw = _read(monkeypatch, "Person", {"P154": [_snak("x.svg")], "P18": [_snak("Ann.jpg")]})
    assert (raw["prop"], raw["role"]) == ("P18", "portrait")


def test_a_public_body_falls_back_to_arms_then_flag_and_a_place_to_a_map(monkeypatch):
    raw = _read(monkeypatch, "PublicBody", {"P41": [_snak("flag.svg")], "P94": [_snak("arms.svg")]})
    assert (raw["file"], raw["role"]) == ("arms.svg", "thumb")
    raw = _read(monkeypatch, "Place", {"P242": [_snak("map.png")], "P41": [_snak("flag.svg")]})
    assert (raw["file"], raw["prop"]) == ("map.png", "P242")


def test_no_image_property_held_gives_no_file(monkeypatch):
    raw = _read(monkeypatch, "Vessel", {})
    assert raw["file"] is None and suggest._map_p18(None, {}, raw) == {"file": None}
