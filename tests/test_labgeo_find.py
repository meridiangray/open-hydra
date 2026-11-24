"""The Labels Browse filter's server half: Store.search (ranking, scope, cap, ISO jump, accents) and GET /geo/find's wrapper.
A small register of its own (Saudi Arabia: two regions, a district, towns) over the packaged countries."""
import gzip
import json

import pytest

from hydra.geo import register
from hydra.wiki.labels import labgeo

BOX = lambda a, b, c, d: {"type": "Polygon", "coordinates": [[[a, b], [c, b], [c, d], [a, d], [a, b]]]}


def _gz(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(doc).encode()))


@pytest.fixture
def reg(tmp_path):
    units = [["iso3166:SA", ["iso3166:SA"], "SAU", "adm0", "Saudi Arabia", [], None, []],
             ["iso3166:SA-01", ["iso3166:SA-01"], "SAU", "adm1", "Riyadh", ["Riyadh Region", "Ar Riyad"], None, ["iso3166:SA"]],
             ["iso3166:SA-02", ["iso3166:SA-02"], "SAU", "adm1", "Makkah", ["Mecca", "Mekka"], None, ["iso3166:SA"]],
             ["geoboundaries:d1", ["geoboundaries:d1"], "SAU", "adm2", "Ad Diriyah", [], None, ["iso3166:SA-01"]],
             ["geoboundaries:d2", ["geoboundaries:d2"], "SAU", "adm2", "Jeddah District", [], None, ["iso3166:SA-02"]]]
    _gz(tmp_path / "boundaries" / "index.json.gz", {"units": units})
    feats = [{"key": u[0], "keys": u[1], "lv": u[3], "name": u[4], "g": BOX(*b)} for u, b in
             zip(units[1:], [(40, 20, 50, 30), (35, 18, 42, 24), (44, 24, 45, 25), (39, 21, 40, 22)])]
    _gz(tmp_path / "boundaries" / "SAU.json.gz", {"iso3": "SAU", "features": feats})
    towns = [[1, "Riyadh", ["Er Riad"], 46.7, 24.7, "PPLC", 7000000], [2, "Jeddah", ["Jiddah", "Djeddah"], 39.2, 21.5, "PPLA", 4000000],
             [3, "Ríyāḑ Park", [], 46.9, 24.9, "PPL", 5000], [4, "Dariyah", [], 44.5, 24.5, "PPL", 20000],
             [5, "The Riad", [], 46.0, 25.0, "PPL", 100]] + [[10 + i, f"Town {i:03d}", [], 46 + i / 1000, 25, "PPL", 1000 + i] for i in range(120)]
    _gz(tmp_path / "settlements" / "SA.json.gz", {"rows": towns})
    return register.Store(home=tmp_path)


names = lambda r: [p["name"] for p in r["places"]]


def test_a_name_in_a_country_ranks_exact_then_prefix_then_contains(reg):
    got = reg.search("riyadh", "iso3166:SA")
    assert names(got)[:2] == ["Riyadh", "Riyadh"]                      # the region, then the town: exact, the coarser level first
    assert [p["level"] for p in got["places"][:2]] == ["adm1", "settlement"]
    got = reg.search("riy", "iso3166:SA")
    assert names(got)[0] == "Riyadh" and "Ríyāḑ Park" in names(got)  # accents fold: Ríyāḑ is a prefix match of riy
    assert names(reg.search("riad", "iso3166:SA"))[0] == "The Riad"      # "the" is dropped: exact, ahead of the prefix and alternate matches


def test_an_alternate_name_counts_and_says_so(reg):
    got = reg.search("mekka", "iso3166:SA")
    assert names(got) == ["Makkah"] and got["places"][0]["via"] == "mekka"
    assert names(reg.search("DJEDDAH", "iso3166:SA")) == ["Jeddah"]      # case and an alternate name, a town


def test_the_scope_limits_the_places_to_those_inside(reg):
    inside = reg.search("a", "iso3166:SA-01")
    assert "Ad Diriyah" in names(inside) and "Jeddah District" not in names(inside) and "Jeddah" not in names(inside)
    assert "Dariyah" not in names(reg.search("dariyah", "iso3166:SA-02"))       # a town outside the region's outline
    assert names(reg.search("dariyah", "iso3166:SA-01")) == ["Dariyah"]


def test_the_cap_and_more(reg):
    first = reg.search("town", "iso3166:SA", limit=40)
    assert len(first["places"]) == 40 and first["more"]
    second = reg.search("town", "iso3166:SA", limit=40, skip=40)
    assert len(second["places"]) == 40 and not {p["key"] for p in first["places"]} & {p["key"] for p in second["places"]}
    last = reg.search("town", "iso3166:SA", limit=40, skip=80)
    assert len(last["places"]) == 40 and not last["more"]
    assert len(reg.search("", "iso3166:SA", limit=999)["places"]) <= 200


def test_an_empty_query_lists_one_level_in_order(reg):
    got = reg.search("", "iso3166:SA", level="adm1")
    assert names(got) == ["Makkah", "Riyadh"] and not got["more"]
    assert [p["level"] for p in reg.search("", "iso3166:SA", level="settlement")["places"]][:1] == ["settlement"]


def test_an_iso_code_jumps_to_its_place(reg):
    assert reg.jump("sa-01")["key"] == "iso3166:SA-01"
    got = reg.search("SA-01", "iso3166:SA")
    assert got["places"][0]["key"] == "iso3166:SA-01" and got["places"][0]["jump"]
    world = reg.search("SA")
    assert world["places"][0]["key"] == "iso3166:SA" and world["places"][0]["jump"]
    assert reg.jump("SAU")["key"] == "iso3166:SA" and reg.jump("riyadh") is None


def test_the_world_is_the_countries(reg):
    got = reg.search("saudi")
    assert names(got) == ["Saudi Arabia"] and all(p["level"] == "adm0" for p in got["places"])
    whole = reg.search("", limit=200)
    assert len(whole["places"]) == 200 and whole["more"] and "Saudi Arabia" in names(reg.search("", limit=200, skip=100))
    assert reg.search("zzzz")["places"] == []


def test_a_bad_level_or_scope_is_an_error(reg):
    with pytest.raises(register.RegisterError):
        reg.search("a", "iso3166:SA", level="planet")
    with pytest.raises(register.RegisterError):
        reg.search("a", "iso3166:ZZ")


def test_the_route_wrapper_trims_the_rows(monkeypatch, reg):
    monkeypatch.setattr(register, "store", lambda: reg)
    got = labgeo.find("iso3166:SA", "riyadh")
    assert set(got) == {"places", "more"} and "keys" not in got["places"][0]
    with pytest.raises(ValueError):
        labgeo.find("iso3166:ZZ", "a")
