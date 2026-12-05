"""The register's fine layers (regions, districts, towns), packed from small stand-ins for geoBoundaries CGAZ, Natural
Earth 1:10m Admin 1 and GeoNames cities1000; and how an archive uses them: a Place known by key draws the register's
outline, and `site` puts an entity at a register place (making the Place when the archive has none)."""
import gzip
import io
import json
import zipfile

import pytest

from hydra.geo import bind, query, register, registerdata, registerpack
from hydra.geo.query import GeoError

from test_geo import P, make
from test_register import RAW, box, ne


def cgaz(level, units):
    """CGAZ's layout: a FeatureCollection with one feature per line."""
    lines = [json.dumps({"type": "Feature", "properties": {"shapeName": n, "shapeID": i, "shapeGroup": "WST",
                                                            "shapeType": level}, "geometry": g}) for n, i, g in units]
    return '{\n"type": "FeatureCollection",\n"features": [\n' + ",\n".join(lines) + "\n]\n}\n"


def ne_region(code, name, alt, at):
    return {"type": "Feature", "geometry": box(at[0] - 0.1, at[1] - 0.1, at[0] + 0.1, at[1] + 0.1),
            "properties": {"iso_3166_2": code, "iso_a2": "WL", "name": name, "name_en": f"{name} Region",
                           "name_alt": alt, "type_en": "Region", "wikidataid": "", "longitude": at[0], "latitude": at[1]}}


TOWNS = [  # geonameid, name, ascii, alternates, lat, lon, class, code, cc, ..., population (column 15)
    (1, "Westville", "Westville", "Westvil,WV", 7.5, 2.5, "P", "PPLC", "WL", 500000),
    (2, "Twin", "Twin", "", 7.5, 7.5, "P", "PPL", "WL", 2000),
    (3, "Twin", "Twin", "", 2.0, 5.0, "P", "PPL", "WL", 1500),
    (4, "Eastburg", "Eastburg", "", 5.0, 15.0, "P", "PPLC", "EL", 90000),
]


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "register"
    raw = h / "raw"
    raw.mkdir(parents=True)
    names = registerdata.LAYERS["boundaries"]["raw"]
    (raw / names["ADM0"][0]).write_text(cgaz("ADM0", [("Westland", "w0", box(0, 0, 10, 10))]), encoding="utf-8")
    (raw / names["ADM1"][0]).write_text(cgaz("ADM1", [("Nordia", "w1n", box(0, 5, 10, 10)),
                                                      ("Sudia", "w1s", box(0, 0, 10, 5))]), encoding="utf-8")
    (raw / names["ADM2"][0]).write_text(cgaz("ADM2", [("Westmark", "w2a", box(0, 5, 5, 10)),
                                                      ("Eastmark", "w2b", box(5, 5, 10, 10)),
                                                      ("Southmark", "w2c", box(0, 0, 10, 5))]), encoding="utf-8")
    (raw / names["ne_adm1"][0]).write_text(json.dumps({"type": "FeatureCollection", "features": [
        ne_region("WL-01", "North", "Nordia|Nord", [5, 7.5]), ne_region("WL-02", "South", "", [5, 2.5])]}),
        encoding="utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cities1000.txt", "".join(
            "\t".join(map(str, [i, n, a, alt, lat, lon, cl, code, cc, "", "", "", "", "", pop, "", "", "", ""])) + "\n"
            for i, n, a, alt, lat, lon, cl, code, cc, pop in TOWNS))
    (raw / registerdata.raw_name("settlements", "cities")).write_bytes(buf.getvalue())
    (h / "adm0.json.gz").write_bytes(registerdata.pack_adm0(RAW))
    registerpack.pack_boundaries(raw, h / "boundaries", registerdata.pack_adm0(RAW), say=lambda *_: None)
    registerpack.pack_settlements(raw, h / "settlements", say=lambda *_: None)
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(h))
    monkeypatch.setattr(registerdata, "PACKAGED", tmp_path / "nothing-packed")
    return h


def test_packing_keys_regions_by_iso_code_and_districts_by_the_region_holding_them(home):
    s = register.Store(home)
    north = s.entry("iso3166:WL-01")
    assert north["name"] == "North Region" and north["level"] == "adm1" and north["placeType"] == "region"
    assert north["keys"] == ["iso3166:WL-01", "geoboundaries:w1n"] and s.entry("geoboundaries:w1n")["key"] == "iso3166:WL-01"
    west = s.entry("geoboundaries:w2a")
    assert west["level"] == "adm2" and west["within"] == ["iso3166:WL", "iso3166:WL-01"]
    assert s.entry("geonames:1")["name"] == "Westville" and s.shape("geonames:1") == {"type": "Point", "coordinates": [2.5, 7.5]}
    assert s.shape("iso3166:WL-02") == box(0, 0, 10, 5)
    st = s.status()["layers"]
    assert st["boundaries"]["installed"] and st["settlements"]["installed"] and st["boundaries"]["raw_kb"] >= 0


def test_contains_walks_country_region_district_then_the_town_reaching_it(home):
    s = register.Store(home)
    chain = s.contains([2.52, 7.48])
    assert [c["level"] for c in chain] == ["adm0", "adm1", "adm2", "settlement"]
    assert [c["key"] for c in chain] == ["iso3166:WL", "iso3166:WL-01", "geoboundaries:w2a", "geonames:1"]
    assert [c["level"] for c in s.contains([9, 1])] == ["adm0", "adm1", "adm2"]          # no town reaches it
    assert s.contains([-30, -30]) == []


def test_match_keeps_a_city_and_a_region_apart_and_narrows_by_scope(home):
    s = register.Store(home)
    got = s.match("Nordia", scope="iso3166:WL")
    assert got[0]["key"] == "iso3166:WL-01" and got[0]["level"] == "adm1"
    twins = s.match("Twin", scope="iso3166:WL")
    assert [t["key"] for t in twins] == ["geonames:2", "geonames:3"]                    # the larger first
    assert [t["key"] for t in s.match("Twin", scope="iso3166:WL-02")] == ["geonames:3"]  # inside the south only
    assert [t["key"] for t in s.match("Westmark", scope="iso3166:WL-01", level="adm2")] == ["geoboundaries:w2a"]
    assert s.match("Westmark", scope="iso3166:WL-02", level="adm2") == []
    assert s.match("WV", scope="iso3166:WL", level="settlement")[0]["key"] == "geonames:1"
    assert len(s.match("mark", scope="iso3166:WL")) <= register.MAX_MATCHES


def test_remove_drops_the_packed_layer_and_its_downloads(home):
    s = register.Store(home)
    assert s.remove("settlements") and not (home / "settlements").exists()
    assert not (home / "raw" / "cities1000.zip").exists() and not s.remove("settlements")
    assert [c["level"] for c in s.contains([2.52, 7.48])] == ["adm0", "adm1", "adm2"]


def test_a_place_known_by_key_is_drawn_by_the_registers_outline(home, tmp_path):
    root = make(tmp_path, [P("north", "Place", name="North", upstream="iso3166:WL-01"),
                           P("town", "Place", name="Westville", upstream="geonames:1"),
                           P("co", "Company", name="Acme")])
    register.store().keep(root, ["iso3166:WL-01", "geonames:1"])        # what binding the Places kept beside them
    m = query.load(root)
    north = m.resolve("North", "place")
    assert m.rows[north]["own"]["via"] == "register" and m.rows[north]["own"]["key"] == "iso3166:WL-01"
    assert [g for _, g in m.geometries(north)] == [box(0, 5, 10, 10)]
    town = m.rows[m.resolve("Westville", "place")]["own"]
    assert town["shape"] == "point" and town["precision"] == "approximate" and town["radius"] > 1500


def test_site_puts_an_entity_at_a_register_place_and_makes_the_place_once(home, tmp_path):
    root = make(tmp_path, [P("co", "Company", name="Acme"), P("wl", "Place", name="Westland", upstream="iso3166:WL")])
    plan = bind.site(root, [{"entity": "Acme", "role": "seat",
                             "location": {"register": {"point": [2.52, 7.48], "level": "settlement"}}}])
    row = plan["geolinks"][0]
    assert not plan["errors"] and row["register"]["key"] == "geonames:1" and row["place"]["new"]
    place = next(r for r in plan["records"] if r["schema"] == "Place")
    assert place["properties"]["upstream"] == ["geonames:1"] and place["properties"]["country"] == ["wl"]
    assert place["properties"]["placeType"] == ["city"] and place["properties"]["parent"]          # within Westland
    bind.site(root, [{"entity": "Acme", "role": "seat", "location": {"register": "geonames:1"}}], confirm=True)
    again = bind.site(root, [{"entity": "Acme", "role": "seat", "location": {"register": "geonames:1"}}])
    assert "place" not in again["geolinks"][0] and again["geolinks"][0]["location"]["title"] == "Westville"
    m = query.load(root)
    assert m.rows[m.resolve("Acme", "entity")]["primary"]


def test_site_refuses_a_name_that_fits_two_places_and_says_which(home, tmp_path):
    root = make(tmp_path, [P("co", "Company", name="Acme")])
    out = bind.site(root, [{"entity": "Acme", "location": {"register": {"name": "Twin", "scope": "iso3166:WL"}}}])
    assert "geonames:2" in out["errors"][0]["error"] and "geonames:3" in out["errors"][0]["error"]
    out = bind.site(root, [{"entity": "Acme", "location": {"register": {"point": [2.52, 7.48]}}}])
    assert "say which level" in out["errors"][0]["error"]
    out = bind.site(root, [{"entity": "Acme", "location": {"register": {"point": [9, 1], "level": "settlement"}}}])
    assert "no settlement holds" in out["errors"][0]["error"]


def test_resolve_lists_the_chain_and_the_places_the_archive_holds(home, tmp_path):
    root = make(tmp_path, [P("wl", "Place", name="Westland", upstream="iso3166:WL")])
    out = bind.resolve(root, point=[2.52, 7.48])
    assert [c["level"] for c in out["chain"]] == ["adm0", "adm1", "adm2", "settlement"]
    assert out["chain"][0]["place"]["title"] == "Westland" and "place" not in out["chain"][1]
    out = bind.resolve(root, name="Twin", scope="iso3166:WL")
    assert len(out["candidates"]) == 2 and out["layers"]["boundaries"]
    with pytest.raises(GeoError, match="give a point"):
        bind.resolve(root)


def test_an_unidentified_cgaz_country_gets_its_code_and_no_none_keys():
    """CGAZ ADM0 has no shapeID: Kosovo was keyed geoboundaries:None, which every such lookup then resolved to."""
    assert register._fix_keys("XKX", "geoboundaries:None", ["geoboundaries:None"]) == ("iso3166:XK", ["iso3166:XK"])
    assert register._fix_keys("ZWE", "iso3166:ZW", ["iso3166:ZW", "geoboundaries:None"]) == ("iso3166:ZW", ["iso3166:ZW"])
    assert register._fix_keys("CYP", "geoboundaries:1", ["geoboundaries:1"]) == ("geoboundaries:1", ["geoboundaries:1"])


def test_pack_never_writes_a_none_key_and_fine_lookups_do_not_fall_to_cgaz_countries(home):
    idx = json.loads(gzip.decompress((home / "boundaries" / "index.json.gz").read_bytes()))
    assert not [k for u in idx["units"] for k in [u[0], *u[1]] if k.endswith(":None")]
    assert [u[0] for u in idx["units"] if u[3] == "adm0"] == ["iso3166:WL"]
    s = register.Store(home)
    assert s.entry("geoboundaries:None") is None
    (home / "adm0.json.gz").write_bytes(registerdata.pack_adm0(json.dumps({"type": "FeatureCollection", "features": [
        ne("Elsewhere", "ELS", "EL", "ELS", "Q4", box(10, 0, 20, 10), [15, 5])]}).encode()))
    s = register.Store(home)
    assert s.entry("iso3166:WL") is None                     # CGAZ's ADM0 is not served once the ISO units are here
    assert s.entry("iso3166:WL-01")["level"] == "adm1"
