"""L1: the Atlas's Layers tab: archive layers (hydra/geo/layers.py and its routes); the register's fine levels as the
basemap's vector tiles (hydra/geo/atlas.py, /geo/atlas/<z>/<x>/<y>.mvt) and the labels' glyphs (/geo/glyphs)."""
import gzip
import json
import math
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from hydra.archive.history import store as history
from hydra.cli import init as hinit
from hydra.geo import atlas, crs, layers, mvt, register, registerdata
from hydra.wiki import site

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


def _tile(lon, lat, z):
    n, r = 1 << z, math.radians(lat)
    return z, int((lon + 180) / 360 * n), int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n)


def _read(store, z, x, y):
    got = atlas.tile(store, z, x, y)
    return mvt.decode(gzip.decompress(got)) if got else {}


def test_an_mvt_round_trips_points_lines_and_properties():
    raw = mvt.encode([("a", [("point", [[1, 2], [3, 4]], {"n": "One", "pop": 12}), ("line", [[[0, 0], [10, 5], [-3, 7]]], {})]),
                      ("empty", [])])
    assert mvt.decode(raw) == {"a": [("point", [[1, 2], [3, 4]], {"n": "One", "pop": 12}), ("line", [[[0, 0], [10, 5], [-3, 7]]], {})]}


def test_the_reference_levels_are_those_the_data_has(fine, tmp_path):
    assert fine.reference_levels() == ["adm1", "adm2", "settlement"]
    assert register.Store(tmp_path / "bare", packaged=tmp_path / "none").reference_levels() == []


def test_tiles_carry_each_level_from_its_zoom_and_towns_by_tier(fine):
    assert _read(fine, *_tile(3, 3, 2)) == {}                                               # below the first zoom
    z3 = _read(fine, *_tile(3, 3, 3))
    assert set(z3) == {"adm1"}                                                              # regions; no town of a million
    z5 = _read(fine, *_tile(3, 3, 5))
    assert {f[2]["n"] for f in z5["adm1lbl"]} <= {"Alpha", "Beta"} and "adm2" not in z5
    z9 = _read(fine, *_tile(3, 3, 9))
    assert [f[2] for f in z9["towns"]] == [{"n": "Big Town", "t": "c"}]                        # every town from tier d's zoom
    edge = _read(fine, *_tile(2, 1, 9))                                                     # on District One's east edge
    assert edge["adm2"]
    assert _read(fine, *_tile(9, 9, 7)).get("towns") is None                                 # Far Town is under tier c
    assert _read(fine, *_tile(9, 9, 9))["towns"][0][2] == {"n": "Far Town", "t": "d"}
    for lv in ("adm1", "adm2"):                                                             # lines stay near the tile
        for _, parts, _ in edge.get(lv, ()):
            assert all(-atlas.BUFFER <= c <= atlas.EXTENT + atlas.BUFFER for p in parts for pt in p for c in pt)
    assert _read(fine, *_tile(30, 30, 6)) == {}                                              # no country there
    kept = list((fine.home / "cache").glob("atlas-*/tiles/9/*/*.mvt.gz"))
    assert kept and list((fine.home / "cache").glob("atlas-*/cut/WST/adm2.10.json.gz"))      # tiles and cuts are kept


def test_a_new_register_install_is_cut_afresh(fine):
    _read(fine, *_tile(3, 3, 5))
    old = {p.name for p in (fine.home / "cache").glob("atlas-*")}
    _gz(fine.home / "settlements" / "index.json.gz", {"1": "WL", "2": "WL", "3": "WL"})
    _read(fine, *_tile(3, 3, 5))
    assert old and {p.name for p in (fine.home / "cache").glob("atlas-*")}.isdisjoint(old)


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
        assert data["layers"][0]["url"] == "/geo/layers/wells.json" and data["layers"][0]["attribution"] == "Me"
        assert get("/geo/layers/wells.json")[1]["features"][0]["geometry"]["coordinates"] == [3, 4]
        assert get("/geo/layers/nope.json")[0] == 404 and get("/geo/layers/..%2Fx.json")[0] == 404
        z, x, y = _tile(3, 3, 9)
        with urllib.request.urlopen(f"{base}/geo/atlas/{z}/{x}/{y}.mvt", timeout=20) as r:
            assert r.status == 200 and "Big Town" in str(mvt.decode(r.read()))
        with urllib.request.urlopen(f"{base}/geo/atlas/2/0/0.mvt", timeout=20) as r:
            assert r.status == 204
        assert get("/geo/atlas/9/x/1.mvt")[0] == 404
        with urllib.request.urlopen(base + "/geo/glyphs/Noto%20Sans%20Regular/0-255.pbf", timeout=20) as r:
            assert r.status == 200 and len(r.read()) > 1000
        with urllib.request.urlopen(base + "/geo/glyphs/Noto%20Sans%20Regular/19968-20223.pbf", timeout=20) as r:
            assert r.status == 200 and r.read() == b""                       # not shipped: an empty range, never the network
        assert get("/geo/glyphs/..%2F..%2Fx/0-255.pbf")[0] in (200, 404) and not get("/geo/glyphs/..%2F..%2Fx/0-255.pbf")[1]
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
