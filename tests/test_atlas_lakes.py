"""B59: Natural Earth's lakes in the Atlas: the register's `lakes` layer (hydra/geo/registerdata.py LAYERS, registerpack.py
pack_lakes reads the shapefiles in the zips, polygons with holes, a supplement's repeats left out) and the `lakes` layer of
the Atlas's tiles (hydra/geo/atlas.py), each lake from the zoom its `min_zoom` gives. A register without the layer has tiles
without lakes."""
import gzip
import io
import json
import struct
import zipfile

from hydra.geo import atlas, registerdata, registerpack

from test_atlas_layers import _gz, _read, _tile, fine  # noqa: F401  (the fixture)


def _shp(records) -> bytes:
    """A polygon shapefile: one record per entry (a list of rings, each a list of [lon, lat]; None: a null shape)."""
    body = b""
    for n, rings in enumerate(records, 1):
        if rings is None:
            rec = struct.pack("<i", 0)
        else:
            pts = [p for ring in rings for p in ring]
            starts, at = [], 0
            for ring in rings:
                starts.append(at)
                at += len(ring)
            rec = (struct.pack("<i4d2i", 5, min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts), len(rings), len(pts))
                   + struct.pack(f"<{len(starts)}i", *starts) + b"".join(struct.pack("<2d", *p) for p in pts))
        body += struct.pack(">2i", n, len(rec) // 2) + rec
    return struct.pack(">i20xi", 9994, (100 + len(body)) // 2) + struct.pack("<2i", 1000, 5) + b"\0" * 64 + body


def _dbf(rows) -> bytes:
    fields = [("name", 40), ("min_zoom", 10)]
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


def sq(x0, y0, x1, y1, hole=False):
    """A ring as Natural Earth writes it: clockwise for an outer ring, counter-clockwise for a hole."""
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    return ring if hole else ring[::-1]


MAIN = _zip("ne_10m_lakes", [([sq(1, 1, 5, 5), sq(2, 2, 3, 3, hole=True)], "Big Lake", "1.0"),
                             (None, "Nothing", "1.0"),
                             ([sq(10, 10, 11, 11), sq(20, 20, 21, 21)], "Twin", "5.7")])
EXTRA = _zip("ne_10m_lakes_europe", [([sq(1.001, 1, 5, 5.001)], "Big Lake", "7.0"),            # the same lake: left out
                                     ([sq(30, 30, 31, 31)], "Small Lake", "7.0")])


def test_the_lakes_pack_keeps_polygons_with_holes_and_leaves_out_a_supplements_repeats():
    doc = json.loads(gzip.decompress(registerpack.pack_lakes(MAIN, EXTRA)))
    got = [(f["geometry"]["type"], len(f["geometry"]["coordinates"]), f["properties"]) for f in doc["features"]]
    assert got == [("Polygon", 2, {"z": 1.0}), ("MultiPolygon", 2, {"z": 5.7}), ("Polygon", 1, {"z": 7.0})]
    assert len(doc["features"][0]["geometry"]["coordinates"][1]) == 5                      # the hole, as a ring of its own
    assert doc["licence"] == "public domain" and doc["attribution"] == "Made with Natural Earth" and doc["critical"] is False


def test_the_lakes_downloads_are_pinned_and_it_is_not_a_critical_layer(tmp_path):
    spec = registerdata.LAYERS["lakes"]
    assert not spec.get("critical") and spec["file"] == "lakes.json.gz"
    assert [n for n, _, _ in spec["raw"].values()] == ["ne_10m_lakes.zip", "ne_10m_lakes_north_america.zip", "ne_10m_lakes_europe.zip"]
    assert all(u.startswith("https://naciscdn.org/naturalearth/10m/physical/") and len(sha) == 64 for _, u, sha in spec["raw"].values())
    for part, blob in (("lakes", MAIN), ("north_america", EXTRA), ("europe", EXTRA)):         # packed from the downloads kept in raw/
        (tmp_path / registerdata.raw_name("lakes", part)).write_bytes(blob)
    assert json.loads(gzip.decompress(registerdata.pack_layer("lakes", tmp_path)))["features"]


def _lakes(home, *lakes):
    """Lakes as the register packs them: (min_zoom, [rings of [lon, lat]]) each."""
    _gz(home / "lakes.json.gz", {"type": "FeatureCollection", "layer": "lakes", "features": [
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": rings}, "properties": {"z": z}} for z, rings in lakes]})


def _area(ring):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:])) / 2


def test_a_lake_is_drawn_from_its_zoom_with_its_holes_wound_the_other_way(fine):
    _lakes(fine.home, (1.0, [sq(1, 1, 9, 9), sq(4, 4, 6, 6, hole=True)]), (7.0, [sq(2, 8, 3, 9)]))
    z3 = _read(fine, *_tile(5, 5, 3))
    assert [f[0] for f in z3["lakes"]] == ["polygon"]                                           # the great lake, from the first zoom; the small one not yet
    z7 = _read(fine, *_tile(5, 5, 7))["lakes"]
    assert len(z7) == 1 and len(z7[0][1]) == 2
    outer, hole = z7[0][1]
    assert outer[0] == outer[-1] and _area(outer) > 0 > _area(hole)                             # an MVT outer ring is positive, a hole negative
    assert len(_read(fine, *_tile(2.5, 8.5, 5))["lakes"]) == 1 and len(_read(fine, *_tile(2.5, 8.5, 6))["lakes"]) == 2
    for _, rings, _ in z7:                                                                      # rings stay near the tile
        assert all(-atlas.BUFFER <= c <= atlas.EXTENT + atlas.BUFFER for r in rings for pt in r for c in pt)
    assert _read(fine, *_tile(30, 30, 6)).get("lakes") is None                                  # no lake there


def test_the_first_zoom_comes_from_natural_earths_min_zoom():
    assert [atlas.lake_from(z) for z in (1.0, 3.0, 4.0, 4.7, 5.7, 6.0, 6.7, 7.0)] == [3, 3, 3, 4, 5, 5, 6, 6]


def test_a_register_without_the_lakes_layer_has_tiles_without_lakes_and_a_new_one_makes_its_tiles_again(fine):
    assert "lakes" not in _read(fine, *_tile(5, 5, 6))
    _lakes(fine.home, (1.0, [sq(1, 1, 9, 9)]))
    assert "lakes" in _read(fine, *_tile(5, 5, 6))                                              # the tile kept without lakes is not served
    before = {p.name for p in fine.home.glob("cache/atlas-*/tiles*")}
    _lakes(fine.home, (1.0, [sq(1, 1, 9, 9)]), (1.0, [sq(2, 2, 3, 3)]))
    assert len(_read(fine, *_tile(5, 5, 6))["lakes"]) == 2
    assert {p.name for p in fine.home.glob("cache/atlas-*/tiles*")}.isdisjoint(before) and len(before) == 1


def test_the_lakes_are_cut_once_kept_beside_the_tiles_and_found_by_cell(fine):
    _lakes(fine.home, (1.0, [sq(1, 1, 9, 9), sq(4, 4, 6, 6, hole=True)]))
    a = atlas.of(fine)
    L = a.lakes()
    assert set(L) == set(atlas.LAKE_BANDS)
    lake = next(v[0] for v in L[10].values())
    assert len(lake[4]) == 2 and lake[5] == 3 and all(isinstance(k, tuple) for k in L[10])
    assert len(list(a.dir.glob("lakes-*.pkl"))) == 1
    b = atlas.Atlas(a.home, "again")                                                            # a new start reads the kept cut
    b.dir = a.dir
    assert b.lakes() == L


def test_a_ring_is_clipped_to_the_square_and_kept_wound():
    big = [(-50, -50), (150, -50), (150, 150), (-50, 150)]                                     # clockwise on a y-down screen: positive
    got = atlas._clip_ring(big, 0, 100)
    assert sorted(map(tuple, got[:-1])) == [(0, 0), (0, 100), (100, 0), (100, 100)] and got[0] == got[-1] and _area(got) > 0
    assert atlas._clip_ring([(200, 0), (300, 0), (300, 50)], 0, 100) == []                      # out of the square
