"""The register (hydra.geo.register): boundary layers kept on this machine, packed from pinned downloads, and the
three questions asked of them locally — which places hold a point, a place's outline, and a name's candidates."""
import gzip
import hashlib
import io
import json

import pytest

from hydra.geo import register, registerdata


def box(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def ne(name, a3, iso2, iso3, wd, geom, at, **more):
    return {"type": "Feature", "geometry": geom,
            "properties": {"NAME": name, "NAME_EN": name, "ADM0_A3": a3, "ISO_A2_EH": iso2, "ISO_A3_EH": iso3,
                           "WIKIDATAID": wd, "LABEL_X": at[0], "LABEL_Y": at[1], **more}}


RAW = json.dumps({"type": "FeatureCollection", "features": [
    ne("Westland", "WST", "WL", "WST", "Q1", box(0, 0, 10, 10), [5, 5], FORMAL_EN="Kingdom of Westland",
       NAME_DE="Westlandien"),
    ne("Westland Islets", "WSI", "WL", "WST", "Q2", box(20, 0, 21, 1), [20.5, 0.5]),      # a dependency: no WL
    ne("North Westland", "NWS", "-99", "-99", "Q3", box(0, 10, 10, 20), [5, 15]),          # no ISO code
    ne("Eastland", "EST", "EL", "EST", "Q4", box(10, 0, 20, 10), [15, 5], NAME_ALT="East Republic"),
    ne("Nowhere", "NOW", "-99", "-99", "-99", box(50, 50, 51, 51), [50.5, 50.5]),          # no id at all: left out
]}).encode()


@pytest.fixture
def store(tmp_path):
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "adm0.json.gz").write_bytes(registerdata.pack_adm0(RAW))
    return register.Store(tmp_path / "store", packaged=tmp_path / "none")


def test_packing_gives_an_iso_code_to_the_country_itself_and_keeps_label_points():
    doc = json.loads(gzip.decompress(registerdata.pack_adm0(RAW)))
    got = {f["properties"]["name"]: f["properties"] for f in doc["features"]}
    assert set(got) == {"Westland", "Westland Islets", "North Westland", "Eastland"}
    assert got["Westland"]["keys"] == ["iso3166:WL", "wikidata:Q1"] and got["Westland"]["codes"] == ["WL", "WST"]
    assert got["Westland Islets"]["keys"] == ["wikidata:Q2"] and got["Westland Islets"]["codes"] == []
    assert got["North Westland"]["key"] == "wikidata:Q3"
    assert got["Westland"]["at"] == [5, 5] and got["Westland"]["adminLevel"] == 2
    assert {"Kingdom of Westland", "Westlandien"} <= set(got["Westland"]["alt"])
    assert doc["licence"] == "public domain" and registerdata.pack_adm0(RAW) == registerdata.pack_adm0(RAW)


def test_a_download_that_does_not_match_its_pin_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(registerdata.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"not natural earth"))
    with pytest.raises(RuntimeError, match="sha256"):
        registerdata.fetch("adm0", tmp_path)
    assert not list(tmp_path.iterdir())
    raws = {n: (n, u, hashlib.sha256(RAW).hexdigest()) for n, (_, u, _) in registerdata.LAYERS["adm0"]["raw"].items()}
    monkeypatch.setitem(registerdata.LAYERS["adm0"], "raw", raws)
    monkeypatch.setattr(registerdata.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(RAW))
    monkeypatch.setattr(registerdata, "pack_layer", lambda layer, raw: registerdata.pack_adm0(RAW))
    assert registerdata.fetch("adm0", tmp_path).name == "adm0.json.gz"


def test_every_download_is_pinned_and_the_critical_layers_say_so():
    for name, spec in registerdata.LAYERS.items():
        for part, (_, url, sha) in spec["raw"].items():
            assert url.startswith("https://") and (sha is None) == (name == "settlements"), (name, part)
        assert spec["licence"] and spec["attribution"]
    assert {n for n, s in registerdata.LAYERS.items() if s.get("critical")} == {"adm0", "admin1", "cities", "places", "transport"}


def test_contains_gives_the_place_holding_a_point_and_the_nearest_just_off_a_coast(store):
    assert [c["key"] for c in store.contains([2, 3])] == ["iso3166:WL"]
    assert [c["key"] for c in store.contains([15, 5])] == ["iso3166:EL"]
    assert store.contains([5, 15])[0]["key"] == "wikidata:Q3"
    off = store.contains([-0.1, 5])                                  # about 11 km off Westland's coast
    assert off[0]["key"] == "iso3166:WL" and 10 < off[0]["km"] < 12
    assert store.contains([-5, 5]) == [] and store.contains([50.5, 50.5]) == []


def test_shape_is_found_by_any_key_in_any_case_and_simplified_on_request(store):
    assert store.shape("iso3166:wl") == box(0, 0, 10, 10) == store.shape("wikidata:q1")
    assert store.shape("iso3166:ZZ") is None and store.entry("iso3166:EL")["name"] == "Eastland"
    assert store.shape("iso3166:WL", 1000)["type"] == "Polygon"


def test_match_returns_at_most_three_candidates_best_first(store):
    assert [(c["key"], c["score"]) for c in store.match("Westland")][0] == ("iso3166:WL", 1.0)
    assert store.match("westlandien")[0]["key"] == "iso3166:WL"          # another language, any case
    assert store.match("WST")[0]["key"] == "iso3166:WL"                  # a code
    assert store.match("East Republic")[0]["key"] == "iso3166:EL"
    assert store.match("Westlnd")[0]["key"] == "iso3166:WL"              # a slip
    assert len(store.match("Westland")) <= register.MAX_MATCHES
    assert store.match("Atlantis") == [] and store.match("  ") == []
    assert [c["key"] for c in store.match("Westland", scope="iso3166:EL")] == []


def test_a_place_finer_than_a_country_needs_a_scope(store):
    with pytest.raises(register.RegisterError, match="scope"):
        store.match("Riyadh", level="adm1")
    with pytest.raises(register.RegisterError, match="holds nothing"):
        store.match("Riyadh", scope="iso3166:SA", level="adm1")
    with pytest.raises(register.RegisterError, match="boundaries layer"):
        store.match("Riyadh", scope="iso3166:WL", level="adm1")
    with pytest.raises(register.RegisterError, match="no register level"):
        store.match("Riyadh", scope="iso3166:WL", level="adm9")


def test_the_store_copy_comes_before_the_packed_one_and_remove_leaves_the_packed(tmp_path):
    packed = tmp_path / "pkg"
    packed.mkdir()
    (packed / "adm0.json.gz").write_bytes(registerdata.pack_adm0(RAW))
    s = register.Store(tmp_path / "store", packaged=packed)
    assert s.status()["layers"]["adm0"]["packaged"] and not s.status()["layers"]["adm0"]["installed"]
    assert s.layer("adm0").packaged and s.contains([2, 3])
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "adm0.json.gz").write_bytes(registerdata.pack_adm0(json.dumps(
        {"type": "FeatureCollection", "features": [ne("Other", "OTH", "OT", "OTH", "Q9", box(0, 0, 10, 10), [5, 5])]}).encode()))
    assert s.contains([2, 3])[0]["key"] == "iso3166:OT"
    assert s.remove("adm0") and not s.remove("adm0")
    assert s.contains([2, 3])[0]["key"] == "iso3166:WL"
    assert register.Store(tmp_path / "x", packaged=tmp_path / "y").contains([2, 3]) == []


def test_the_cli_says_what_is_kept(tmp_path, monkeypatch, capsys):
    from hydra.cli import geo
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    out = []
    assert geo.main(["register", "status"], say=out.append) == 0
    assert str(tmp_path / "reg") in out[0] and out[1].split()[0] == "adm0"
    with pytest.raises(SystemExit, match="layers: adm0"):
        geo.main(["register", "install"], say=out.append)
    assert geo.main(["register", "remove", "adm0"], say=out.append) == 0 and "not installed" in out[-1]


UNITS = json.dumps({"type": "FeatureCollection", "features": [
    ne("Alpha", "BRL", "BL", "BRL", "-99", box(0, 0, 4, 10), [2, 5], TYPE="Geo unit", ADMIN="Britland", SOVEREIGNT="Britland",
       SU_A3="ALP"),
    ne("Beta", "BRL", "BL", "BRL", "-99", box(4, 0, 8, 10), [6, 5], TYPE="Geo unit", ADMIN="Britland", SOVEREIGNT="Britland",
       SU_A3="BET"),
    ne("Far Isle", "BRL", "BL", "BRL", "Q50", box(30, 0, 31, 1), [30.5, 0.5], TYPE="Dependency", ADMIN="Britland",
       SOVEREIGNT="Britland", SU_A3="FAR"),                                                   # shares BL, is not Britland
    ne("Coralia", "COR", "CR", "COR", "Q60", box(40, 0, 41, 1), [40.5, 0.5], TYPE="Dependency", ADMIN="Britland",
       SOVEREIGNT="Britland", SU_A3="COR"),                                                   # its own code, Britland's
    ne("Contested", "CON", "-99", "-99", "Q23681", box(10, 0, 14, 4), [12, 2], TYPE="Sovereign country", SU_A3="CON"),
    ne("Ruritania", "RUR", "RR", "RUR", "Q70", {"type": "MultiPolygon", "coordinates": [
        box(50, 50, 60, 60)["coordinates"], box(34.0, 44.9, 34.2, 45.0)["coordinates"]]}, [55, 55],
       TYPE="Sovereign country", SU_A3="RUS"),
]}).encode()



def test_one_iso_unit_one_source_merges_a_countrys_units_and_keeps_dependencies_apart():
    doc = json.loads(gzip.decompress(registerdata.pack_adm0(UNITS)))
    got = {f["properties"]["key"]: f for f in doc["features"]}
    bl = got["iso3166:BL"]
    assert bl["geometry"]["type"] == "MultiPolygon" and len(bl["geometry"]["coordinates"]) == 2      # Alpha and Beta, not Far Isle
    assert bl["properties"]["name"] == "Alpha" and "parent" not in bl["properties"]
    far = got["wikidata:Q50"]["properties"]                       # a dependency sharing its sovereign's ISO code
    assert far["parent"] == "iso3166:BL" and far["name"] == "Far Isle" and not far.get("disputed")
    assert got["iso3166:CR"]["properties"]["parent"] == "iso3166:BL"
    assert not [k for k in got if k.endswith(":None")]


def test_a_disputed_area_is_its_own_place_marked_disputed_and_crimea_is_cut_out_of_its_holder():
    raw = UNITS
    doc = json.loads(gzip.decompress(registerdata.pack_adm0(raw)))
    got = {f["properties"]["key"]: f for f in doc["features"]}
    cont = got["wikidata:Q23681"]["properties"]
    assert cont["disputed"] is True and cont["claimedBy"] == ["iso3166:CY"] and "parent" not in cont
    crimea = got["wikidata:Q7835"]
    assert crimea["properties"]["disputed"] and crimea["properties"]["claimedBy"] == ["iso3166:UA", "iso3166:RU"]
    assert crimea["geometry"]["coordinates"][0][0] == [34.0, 44.9]
    rr = got["iso3166:RR"]["geometry"]
    assert rr["type"] == "Polygon" or len(rr["coordinates"]) == 1                              # the peninsula left it
    assert "disputed" not in got["iso3166:RR"]["properties"] and "disputed" not in got["iso3166:BL"]["properties"]


def test_a_country_key_is_its_own_unit_never_a_sovereign_with_its_dependencies(tmp_path):
    (tmp_path / "adm0.json.gz").write_bytes(registerdata.pack_adm0(UNITS))
    s = register.Store(tmp_path, packaged=tmp_path / "none")
    assert s.shape("iso3166:BL")["type"] == "MultiPolygon" and s.entry("iso3166:BL")["at"] == [2, 5]
    assert s.contains([30.5, 0.5])[0]["key"] == "wikidata:Q50" and s.entry("wikidata:Q50")["parent"] == "iso3166:BL"
    assert s.contains([12, 2])[0]["disputed"] is True
    shown = json.loads(gzip.decompress(s.display("adm0", 1000)))["features"]
    assert {f["properties"]["k"] for f in shown if f["properties"].get("d")} == {"wikidata:Q23681", "wikidata:Q7835"}


def test_a_pin_is_the_label_point_else_the_largest_part_never_all_parts():
    from hydra.geo import located
    two = {"type": "MultiPolygon", "coordinates": [box(0, 0, 10, 10)["coordinates"], box(100, 0, 101, 1)["coordinates"]]}
    assert located._pin({"via": "register", "at": [3, 4]}, two) == [3, 4]
    assert located._pin({"via": "register"}, two) == [5, 5]
    assert located._pin({"via": "osm"}, two) != [5, 5]
