"""B44: Natural Earth's roads in the Atlas: the register's `roads` layer (hydra/geo/registerdata.py LAYERS, registerpack.py
pack_roads reads the shapefile in its zip) and the `roads` layer of the Atlas's tiles (hydra/geo/atlas.py), a class `c` each:
"a" major highways from zoom 3, "b" the other roads from zoom 6. A register without the layer has tiles without roads."""
import gzip
import io
import json
import struct
import zipfile

from hydra.geo import atlas, registerdata, registerpack

from test_atlas_layers import _gz, _read, _tile, fine  # noqa: F401  (the fixture)


def _shp(lines_by_record) -> bytes:
    """A polyline shapefile: one record per entry (a list of parts, each a list of [lon, lat]; None: a null shape)."""
    body = b""
    for n, parts in enumerate(lines_by_record, 1):
        if parts is None:
            rec = struct.pack("<i", 0)
        else:
            pts = [p for part in parts for p in part]
            starts, at = [], 0
            for part in parts:
                starts.append(at)
                at += len(part)
            rec = (struct.pack("<i4d2i", 3, min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts), len(parts), len(pts))
                   + struct.pack(f"<{len(starts)}i", *starts) + b"".join(struct.pack("<2d", *p) for p in pts))
        body += struct.pack(">2i", n, len(rec) // 2) + rec
    return struct.pack(">i20xi", 9994, (100 + len(body)) // 2) + struct.pack("<2i", 1000, 3) + b"\0" * 64 + body


def _dbf(rows) -> bytes:
    fields = [("featurecla", 30), ("type", 50)]
    size = 1 + sum(n for _, n in fields)
    head = struct.pack("<4xIHH20x", len(rows), 32 + 32 * len(fields) + 1, size)
    desc = b"".join(name.encode().ljust(11, b"\0") + b"C" + b"\0" * 4 + bytes([n]) + b"\0" * 15 for name, n in fields)
    return b"\x03" + head[1:] + desc + b"\r" + b"".join(b" " + b"".join(v.encode().ljust(n) for v, (_, n) in zip(r, fields)) for r in rows)


def _zip(records) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("ne_10m_roads.shp", _shp([r[0] for r in records]))
        z.writestr("ne_10m_roads.dbf", _dbf([r[1:] for r in records]))
    return out.getvalue()


ZIP = _zip([([[[1.0004, 2.0], [3.0, 4.0]]], "Road", "Major Highway"),
            ([[[5.0, 5.0], [6.0, 6.0]], [[7.0, 7.0], [8.0, 8.0]]], "Road", "Secondary Highway"),
            ([[[1.0, 1.0], [2.0, 2.0]]], "Ferry", "Ferry Route"),
            (None, "Road", "Road"),
            ([[[2.0, 2.0], [2.5, 2.5]]], "Road", "Unknown")])


def test_the_roads_pack_keeps_roads_by_class_and_leaves_out_ferries_and_null_shapes():
    doc = json.loads(gzip.decompress(registerpack.pack_roads(ZIP)))
    got = [(f["properties"]["c"], f["geometry"]["type"], f["geometry"]["coordinates"]) for f in doc["features"]]
    assert got == [("a", "LineString", [[1.0, 2.0], [3.0, 4.0]]),                       # 3 decimals
                   ("b", "MultiLineString", [[[5.0, 5.0], [6.0, 6.0]], [[7.0, 7.0], [8.0, 8.0]]]),
                   ("b", "LineString", [[2.0, 2.0], [2.5, 2.5]])]
    assert doc["licence"] == "public domain" and doc["attribution"] == "Made with Natural Earth" and doc["critical"] is False


def test_the_roads_download_is_pinned_and_is_not_a_critical_layer(tmp_path):
    name, url, sha = registerdata.LAYERS["roads"]["raw"]["roads"]
    assert url == "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_roads.zip" and len(sha) == 64
    assert not registerdata.LAYERS["roads"].get("critical")
    (tmp_path / name).write_bytes(ZIP)                                                  # packed from the download kept in raw/
    assert json.loads(gzip.decompress(registerdata.pack_layer("roads", tmp_path)))["features"]


def _roads(home, *features):
    _gz(home / "roads.json.gz", {"type": "FeatureCollection", "layer": "roads", "features": [
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": c}, "properties": {"c": k}} for k, c in features]})


def test_tiles_carry_major_highways_from_zoom_3_and_the_other_roads_from_zoom_6(fine):
    _roads(fine.home, ("a", [[0.5, 5.0], [9.5, 5.0]]), ("b", [[0.5, 4.5], [9.5, 4.5]]))
    z3 = _read(fine, *_tile(3, 5, 3))
    assert [f[2] for f in z3["roads"]] == [{"c": "a"}]                                   # the major highways reach the first zoom
    z4, z5, z6 = (_read(fine, *_tile(3, 5, z)) for z in (4, 5, 6))
    assert [f[2] for f in z4["roads"]] == [{"c": "a"}] and [f[2] for f in z5["roads"]] == [{"c": "a"}]
    assert {f[2]["c"] for f in z6["roads"]} == {"a", "b"}
    for _, parts, _ in z6["roads"]:                                                     # lines stay near the tile
        assert all(-atlas.BUFFER <= c <= atlas.EXTENT + atlas.BUFFER for p in parts for pt in p for c in pt)
    assert _read(fine, *_tile(30, 30, 6)).get("roads") is None                          # no road there


def test_a_register_without_the_roads_layer_has_tiles_without_roads_and_a_new_one_makes_its_tiles_again(fine):
    assert "roads" not in _read(fine, *_tile(3, 5, 6))
    _roads(fine.home, ("a", [[0.5, 5.0], [9.5, 5.0]]))
    assert "roads" in _read(fine, *_tile(3, 5, 6))                                      # the tile kept without roads is not served
    before = {p.name for p in fine.home.glob("cache/atlas-*/tiles*")}
    _roads(fine.home, ("a", [[0.5, 5.0], [9.5, 5.0]]), ("b", [[0.5, 3.0], [9.5, 3.0]]))
    assert {f[2]["c"] for f in _read(fine, *_tile(3, 5, 6))["roads"]} == {"a", "b"}
    assert {p.name for p in fine.home.glob("cache/atlas-*/tiles*")}.isdisjoint(before) and len(before) == 1


def test_the_roads_are_cut_once_kept_beside_the_tiles_and_found_by_cell(fine):
    _roads(fine.home, ("a", [[0.5, 5.0], [9.5, 5.0]]), ("b", [[0.5, 4.5], [9.5, 4.5]]))
    a = atlas.of(fine)
    R = a.roads()
    assert set(R["a"]) == {4, 6, 8, 10} and set(R["b"]) == {6, 8, 10}              # the major roads have a band for zoom 3 and 4
    assert all(isinstance(k, tuple) for k in R["a"][10]) and any(R["a"][10].values())
    assert len(list(a.dir.glob("roads-*.pkl"))) == 1
    b = atlas.Atlas(a.home, "again")                                                # a new start reads the kept cut
    b.dir = a.dir
    assert b.roads() == R
