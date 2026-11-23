"""L1: the Atlas's Layers tab: archive layers (hydra/geo/layers.py and its routes) and the register's fine levels,
fetched per view (register.Store.reference, /geo/ref/<level>.json)."""
import gzip
import json
import math
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from hydra import history, layout
from hydra.cli import init as hinit
from hydra.geo import crs, layers, register, registerdata
from hydra.wiki import geomap, site

from test_geo import P, make
from test_register import RAW, box

R = 6378137.0


def merc(lon, lat):
    return [math.radians(lon) * R, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R]


def fc(*geoms, **more):
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"n": i}, "geometry": g}
                                                       for i, g in enumerate(geoms)], **more}


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "arch"
    hinit.create(r, name="arch", prefix="a")
    return r


def test_a_web_mercator_layer_lands_where_it_belongs_and_invalid_features_are_dropped(root):
    ring = [merc(46.6, 24.6), merc(46.8, 24.6), merc(46.8, 24.8), merc(46.6, 24.8), merc(46.6, 24.6)]
    doc = fc({"type": "Polygon", "coordinates": [ring]}, {"type": "LineString", "coordinates": [merc(46.7, 24.7)]},
             {"type": "Point", "coordinates": merc(46.7, 24.7)},
             crs={"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::3857"}})
    got = layers.add(root, json.dumps(doc), "Survey block", "Me", "CC BY 4.0")
    assert got["dropped"] == 1 and got["count"] == 2 and "Web Mercator" in got["note"] and got["id"] == "survey-block"
    w, s, e, n = got["bbox"]
    assert all(abs(x - y) < 1e-4 for x, y in zip((w, s, e, n), (46.6, 24.6, 46.8, 24.8)))
    stored = layers.read(root, "survey-block")
    assert stored["attribution"] == "Me" and stored["licence"] == "CC BY 4.0" and "crs" not in stored
    assert (Path(root) / layers.LAYERS_DIR / "survey-block.geojson").is_file()
    assert [x["name"] for x in layers.listing(root)] == ["Survey block"]


def test_a_projection_hydra_cannot_convert_or_an_empty_result_is_refused_with_the_reason(root):
    lambert = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:2154"}},
               "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [652000, 6862000]}}]}
    with pytest.raises(layers.Refused, match="EPSG 2154"):
        layers.add(root, lambert, "Lambert")
    metres = fc({"type": "Point", "coordinates": [652000, 6862000]})            # metres, no crs: every feature fails
    with pytest.raises(layers.Refused, match="out of range"):
        layers.add(root, metres, "Metres")
    with pytest.raises(layers.Refused, match="not JSON"):
        layers.add(root, "{nope", "Text")
    with pytest.raises(layers.Refused, match="name"):
        layers.add(root, fc({"type": "Point", "coordinates": [1, 2]}), "  ")
    assert layers.listing(root) == []
    assert issubclass(crs.CRSError, ValueError)


def test_a_layer_is_a_history_step_and_removing_it_is_another(root):
    layers.add(root, fc({"type": "Point", "coordinates": [1, 2]}), "Wells")
    layers.add(root, fc({"type": "Point", "coordinates": [3, 4]}), "Wells 2")
    with pytest.raises(layers.Refused, match="already"):
        layers.add(root, fc({"type": "Point", "coordinates": [3, 4]}), "wells")
    msgs = [s["message"] for s in history.log(root, limit=4)]
    assert msgs[:2] == ["Layer added: Wells 2", "Layer added: Wells"]
    assert layers.remove(root, "wells") == "Wells"
    assert history.log(root, limit=1)[0]["message"] == "Layer removed: Wells"
    assert [x["id"] for x in layers.listing(root)] == ["wells-2"] and layers.read(root, "wells") is None
    with pytest.raises(layers.Refused):
        layers.remove(root, "../hydra")


# ---- the register's fine levels -----------------------------------------------------------------

def _gz(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(doc).encode()))


@pytest.fixture
def fine(tmp_path, monkeypatch):
    """A register with countries (Westland WL, Eastland EL), Westland's regions and districts and its towns."""
    home = tmp_path / "reg"
    _gz(home / "adm0.json.gz", json.loads(gzip.decompress(registerdata.pack_adm0(RAW))))
    feats = [{"lv": "adm1", "key": "iso3166:WL-A", "keys": ["iso3166:WL-A"], "name": "Alpha", "alt": [], "placeType": "region", "within": ["iso3166:WL"], "g": box(0, 0, 5, 10)},
             {"lv": "adm1", "key": "iso3166:WL-B", "keys": ["iso3166:WL-B"], "name": "Beta", "alt": [], "placeType": "region", "within": ["iso3166:WL"], "g": box(5, 0, 10, 10)},
             {"lv": "adm2", "key": "geoboundaries:d1", "keys": ["geoboundaries:d1"], "name": "District One", "alt": [], "placeType": "district", "within": ["iso3166:WL"], "g": box(0, 0, 2, 2)}]
    _gz(home / "boundaries" / "WST.json.gz", {"iso3": "WST", "iso2": "WL", "features": feats})
    _gz(home / "boundaries" / "index.json.gz", {"units": [[f["key"], f["keys"], "WST", f["lv"], f["name"], [], [0, 0, 10, 10], f["within"]] for f in feats]
                                                 + [["iso3166:WL", ["iso3166:WL"], "WST", "adm0", "Westland", [], [0, 0, 10, 10], []]]})
    _gz(home / "settlements" / "WL.json.gz", {"cc": "WL", "rows": [[1, "Big Town", [], 3.0, 3.0, "PPLA", 90000], [2, "Far Town", [], 9.0, 9.0, "PPL", 1500]]})
    _gz(home / "settlements" / "index.json.gz", {"1": "WL", "2": "WL"})
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(home))
    monkeypatch.setattr(registerdata, "PACKAGED", tmp_path / "nothing-packed")
    return register.Store(home, packaged=tmp_path / "nothing-packed")


def test_reference_levels_are_those_the_data_has_and_a_view_reads_its_countries_only(fine):
    assert fine.reference_levels() == ["adm1", "adm2", "settlement"]
    got = fine.reference("adm1", [1, 1, 4, 4], 6)
    assert [f["properties"]["n"] for f in got["features"]] == ["Alpha"]                     # Beta lies outside the view
    assert fine.reference("adm2", [1, 1, 4, 4], 6)["features"][0]["properties"] == {"n": "District One", "l": "adm2"}
    towns = fine.reference("settlement", [0, 0, 10, 10], 8)
    assert [f["properties"]["n"] for f in towns["features"]] == ["Big Town", "Far Town"]       # the most populous first
    assert fine.reference("adm1", [1, 1, 4, 4], 2)["features"] == []                        # below the level's least zoom
    assert fine.reference("adm1", [30, 30, 31, 31], 6)["features"] == []                    # no country there
    assert fine.reference("adm1", [-1, -1, 25, 25], 6)["features"]                          # two countries, one with regions


def test_a_view_over_too_many_countries_is_refused_and_a_missing_level_is_none(fine, tmp_path):
    many = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": box(i * 3, 40, i * 3 + 2, 42),
         "properties": {"key": f"iso3166:X{chr(65 + i)}", "keys": [f"iso3166:X{chr(65 + i)}"], "name": f"C{i}", "level": "adm0", "at": [i * 3 + 1, 41]}}
        for i in range(8)]}
    _gz(fine.home / "adm0.json.gz", many)
    with pytest.raises(register.RegisterError, match="Zoom in"):
        fine.reference("adm1", [0, 40, 30, 42], 6)
    bare = register.Store(tmp_path / "bare", packaged=tmp_path / "none")
    assert bare.reference_levels() == [] and bare.reference("adm1", [0, 0, 1, 1], 6) is None


def test_the_atlas_lists_the_levels_and_serves_them_and_the_archive_layers(tmp_path, fine):
    root = make(tmp_path, [P("a", "Company", name="Acme", country="wl")])
    layers.add(root, fc({"type": "Point", "coordinates": [3, 4]}), "Wells", "Me")
    httpd, wiki = site.serve(root, port=0, writable=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def get(path):
        try:
            with urllib.request.urlopen(base + path, timeout=20) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    def post(path, data, header=True):
        req = urllib.request.Request(base + path, json.dumps(data).encode(), {"X-Hydra-Review": "1"} if header else {})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        page = urllib.request.urlopen(base + "/atlas", timeout=20).read().decode()
        data = json.loads(page.split("id=geomap-data>")[1].split("</script>")[0])
        assert [r["id"] for r in data["reference"]] == ["adm1", "adm2", "settlement"] and data["reference"][0]["label"] == "Regions"
        assert data["layers"][0]["url"] == "/geo/layers/wells.json" and data["layers"][0]["attribution"] == "Me"
        assert get("/geo/layers/wells.json")[1]["features"][0]["geometry"]["coordinates"] == [3, 4]
        assert get("/geo/layers/nope.json")[0] == 404 and get("/geo/layers/..%2Fx.json")[0] == 404
        assert len(get("/geo/ref/adm1.json?bbox=1,1,4,4&z=6")[1]["features"]) == 1
        assert get("/geo/ref/adm1.json?bbox=1,1&z=6")[0] == 404 and get("/geo/ref/adm9.json?bbox=1,1,4,4&z=6")[0] == 404
        assert post("/geo/layer/add", {"geojson": "{}", "name": "x"}, header=False)[0] == 403
        code, out = post("/geo/layer/add", {"geojson": json.dumps(fc({"type": "Point", "coordinates": [5, 5]})), "name": "Second"})
        assert code == 200 and out["id"] == "second" and out["dropped"] == 0
        code, out = post("/geo/layer/add", {"geojson": json.dumps({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:2154"}}, "features": []}), "name": "L"})
        assert code == 400 and "EPSG 2154" in out["error"]
        assert post("/geo/layer/remove", {"id": "second"})[1]["removed"] == "Second" and get("/geo/layers/second.json")[0] == 404
        assert post("/geo/layer/remove", {"id": "second"})[0] == 400
    finally:
        httpd.shutdown()
        httpd.server_close()
