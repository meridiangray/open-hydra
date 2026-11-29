"""B79: Natural Earth's rivers in the Atlas: the register's `rivers` layer (hydra/geo/registerdata.py LAYERS, registerpack.py
pack_rivers reads the shapefiles in the zips: lines, a lake's centerline and canals left out) and the `rivers` layer of the
Atlas's tiles (hydra/geo/atlas.py), each river from the zoom its `min_zoom` gives, a class `c` ("a" great, "b" other)."""
import gzip
import io
import json
import struct
import zipfile

from hydra.geo import atlas, registerdata, registerpack

from test_atlas_layers import _gz, _read, _tile, fine  # noqa: F401  (the fixture)
from test_atlas_roads import _shp


def _dbf(rows) -> bytes:
    fields = [("featurecla", 30), ("min_zoom", 10)]
    size = 1 + sum(n for _, n in fields)
    head = struct.pack("<4xIHH20x", len(rows), 32 + 32 * len(fields) + 1, size)
    desc = b"".join(name.encode().ljust(11, b"\0") + b"C" + b"\0" * 4 + bytes([n]) + b"\0" * 15 for name, n in fields)
    return b"\x03" + head[1:] + desc + b"\r" + b"".join(b" " + b"".join(v.encode().ljust(n) for v, (_, n) in zip(r, fields)) for r in rows)


def _zip(name, records) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(f"{name}.shp", _shp([r[0] for r in records]))
        z.writestr(f"{name}.dbf", _dbf([r[1:] for r in records]))
    return out.getvalue()


MAIN = _zip("ne_10m_rivers_lake_centerlines", [([[[1.0004, 2.0], [3.0, 4.0]]], "River", "2.0"),
                                              ([[[1.0, 1.0], [2.0, 2.0]]], "Lake Centerline", "3.0"),
                                              (None, "River", "3.0"),
                                              ([[[5.0, 5.0], [6.0, 6.0]], [[7.0, 7.0], [8.0, 8.0]]], "River (Intermittent)", "7.1"),
                                              ([[[9.0, 9.0], [9.5, 9.5]]], "Canal", "6.0")])
EXTRA = _zip("ne_10m_rivers_europe", [([[[30.0, 30.0], [31.0, 31.0]]], "River", "6.7")])


def test_the_rivers_pack_keeps_river_lines_with_their_zoom_and_leaves_out_lake_centerlines_and_canals():
    doc = json.loads(gzip.decompress(registerpack.pack_rivers(MAIN, EXTRA)))
    got = [(f["geometry"]["type"], f["properties"]["z"]) for f in doc["features"]]
    assert got == [("LineString", 2.0), ("MultiLineString", 7.1), ("LineString", 6.7)]
    assert doc["features"][0]["geometry"]["coordinates"] == [[1.0, 2.0], [3.0, 4.0]]                 # 3 decimals
    assert doc["licence"] == "public domain" and doc["attribution"] == "Made with Natural Earth" and doc["critical"] is False


def test_the_rivers_downloads_are_pinned_and_it_is_not_a_critical_layer(tmp_path):
    spec = registerdata.LAYERS["rivers"]
    assert not spec.get("critical") and spec["file"] == "rivers.json.gz"
    assert [n for n, _, _ in spec["raw"].values()] == ["ne_10m_rivers_lake_centerlines.zip", "ne_10m_rivers_north_america.zip", "ne_10m_rivers_europe.zip"]
    assert all(u.startswith("https://naciscdn.org/naturalearth/10m/physical/") and len(sha) == 64 for _, u, sha in spec["raw"].values())
    for part, blob in (("rivers", MAIN), ("north_america", EXTRA), ("europe", EXTRA)):
        (tmp_path / registerdata.raw_name("rivers", part)).write_bytes(blob)
    assert json.loads(gzip.decompress(registerdata.pack_layer("rivers", tmp_path)))["features"]


def _rivers(home, *rivers):
    """Rivers as the register packs them: (min_zoom, [[lon, lat], ...]) each."""
    _gz(home / "rivers.json.gz", {"type": "FeatureCollection", "layer": "rivers", "features": [
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": c}, "properties": {"z": z}} for z, c in rivers]})


def test_the_first_zoom_comes_from_natural_earths_min_zoom():
    assert [atlas.river_from(z) for z in (2.0, 4.0, 4.7, 5.0, 6.0, 7.0, 7.2)] == [3, 3, 4, 4, 5, 6, 7]


def test_a_river_is_drawn_from_its_zoom_by_class(fine):
    _rivers(fine.home, (2.0, [[0.5, 5.0], [9.5, 5.0]]), (7.0, [[0.5, 4.5], [9.5, 4.5]]))
    z3 = _read(fine, *_tile(3, 5, 3))
    assert [f[2] for f in z3["rivers"]] == [{"c": "a"}]                                           # the great river, from the first zoom
    z6 = _read(fine, *_tile(3, 5, 6))
    assert {f[2]["c"] for f in z6["rivers"]} == {"a", "b"}                                        # the small one as the map comes closer
    for _, parts, _ in z6["rivers"]:
        assert all(-atlas.BUFFER <= c <= atlas.EXTENT + atlas.BUFFER for p in parts for pt in p for c in pt)
    assert _read(fine, *_tile(30, 30, 6)).get("rivers") is None


def test_a_register_without_the_rivers_layer_has_tiles_without_rivers_and_a_new_one_makes_its_tiles_again(fine):
    assert "rivers" not in _read(fine, *_tile(3, 5, 6))
    _rivers(fine.home, (2.0, [[0.5, 5.0], [9.5, 5.0]]))
    assert "rivers" in _read(fine, *_tile(3, 5, 6))                                               # the tile kept without rivers is not served
    before = {p.name for p in fine.home.glob("cache/atlas-*/tiles*")}
    _rivers(fine.home, (2.0, [[0.5, 5.0], [9.5, 5.0]]), (2.0, [[0.5, 3.0], [9.5, 3.0]]))
    assert len(_read(fine, *_tile(3, 5, 6))["rivers"][0][1]) == 2
    assert {p.name for p in fine.home.glob("cache/atlas-*/tiles*")}.isdisjoint(before) and len(before) == 1


def test_the_rivers_are_cut_once_kept_beside_the_tiles_and_found_by_cell(fine):
    _rivers(fine.home, (2.0, [[0.5, 5.0], [9.5, 5.0]]), (7.0, [[0.5, 4.5], [9.5, 4.5]]))
    a = atlas.of(fine)
    R = a.rivers()
    assert set(R) == set(atlas.RIVER_BANDS) and all(isinstance(k, tuple) for k in R[10])
    assert all(r[5] <= 4 for v in R[4].values() for r in v) and any(r[5] == 6 for v in R[10].values() for r in v)   # a band holds the rivers its zooms show
    assert len(list(a.dir.glob("rivers-*.pkl"))) == 1
    b = atlas.Atlas(a.home, "again")                                                              # a new start reads the kept cut
    b.dir = a.dir
    assert b.rivers() == R
