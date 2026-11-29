"""B110: the Atlas's shaded relief: the register's `relief` layer (hydra/geo/registerdata.py), cut into Web Mercator tiles
(hydra/geo/relief.py) from an uncompressed equirectangular TIFF with a flat white sea, the sea left transparent."""
import json
import struct
import zipfile
import zlib

from hydra.geo import registerdata, relief
from hydra.wiki.pages import uiprefs

SEA = (251, 251, 251)
LAND = (120, 180, 110)


def _tif(path, w, h, pixel):
    """An uncompressed 8-bit RGB TIFF, one row to a strip; pixel(x, y) -> (r, g, b)."""
    rows = [b"".join(bytes(pixel(x, y)) for x in range(w)) for y in range(h)]
    n = 10
    ifd_at = 8
    extra = ifd_at + 2 + 12 * n + 4
    bits_at, offs_at = extra, extra + 6
    data_at = offs_at + 4 * h
    tags = [(256, 3, 1, struct.pack("<HH", w, 0)), (257, 3, 1, struct.pack("<HH", h, 0)), (258, 3, 3, struct.pack("<I", bits_at)),
            (259, 3, 1, struct.pack("<HH", 1, 0)), (262, 3, 1, struct.pack("<HH", 2, 0)), (273, 4, h, struct.pack("<I", offs_at)),
            (277, 3, 1, struct.pack("<HH", 3, 0)), (278, 3, 1, struct.pack("<HH", 1, 0)), (279, 4, h, struct.pack("<I", offs_at)),
            (284, 3, 1, struct.pack("<HH", 1, 0))]
    body = b"II*\0" + struct.pack("<I", ifd_at) + struct.pack("<H", n)
    body += b"".join(struct.pack("<HHI", t, ty, c) + v for t, ty, c, v in tags) + struct.pack("<I", 0)
    body += struct.pack("<HHH", 8, 8, 8) + b"".join(struct.pack("<I", data_at + i * w * 3) for i in range(h)) + b"".join(rows)
    path.write_bytes(body)


def _world(tmp_path, w=512, h=256):
    """Land in the northern hemisphere's west quarter only; the rest sea."""
    tif = tmp_path / "w.tif"
    _tif(tif, w, h, lambda x, y: LAND if x < w // 4 and y < h // 2 else SEA)
    return tif


def test_the_layer_is_pinned_public_domain_and_not_critical():
    spec = registerdata.LAYERS["relief"]
    name, url, sha = spec["raw"]["relief"]
    assert url.startswith("https://") and len(sha) == 64 and spec["licence"] == "public domain"
    assert not spec.get("critical") and spec["dir"] == "relief" and spec["index"] == "relief.json"


def test_rows_read_back_from_an_uncompressed_tiff(tmp_path):
    w, h, rows = relief.read_rows(_world(tmp_path))
    rows = list(rows)
    assert (w, h, len(rows)) == (512, 256, 256)
    assert rows[0][:3] == bytes(LAND) and rows[0][-3:] == bytes(SEA) and rows[200][:3] == bytes(SEA)


def test_the_sea_goes_transparent_and_takes_the_colour_of_the_land_beside_it(tmp_path):
    _, _, rows = relief.read_rows(_world(tmp_path))
    r, g, b, a = next(relief.planes(list(rows)))
    assert a[:127] == b"\xff" * 127 and a[127:] == bytes(385)       # the pixel beside the sea goes too: the coast blends with the sea's white
    assert (r[200], g[200], b[200]) == LAND                 # the sea's colour is the nearest land's, so a coast is not washed white


def test_the_pyramid_halves_down_to_a_world_of_one_tile(tmp_path):
    _, _, rows = relief.read_rows(_world(tmp_path))
    levels = relief.pyramid(relief.planes(list(rows)))
    assert [len(x[0][0]) for x in levels] == [512, 256] and [len(x) for x in levels] == [256, 128]
    assert levels[1][0][3][:63] == b"\xff" * 63 and levels[1][0][3][64:] == bytes(192)


def test_mercator_rows_follow_the_latitude():
    assert relief.source_row(.5, 1000) == 500                       # the equator is the middle row
    assert 0 < relief.source_row(0, 1000) < 40 and 960 < relief.source_row(1, 1000) < 999     # Mercator ends at 85 degrees
    assert relief.source_row(.25, 1000) < 500 < relief.source_row(.75, 1000)


def _png_pixels(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    head, at = None, 8
    idat = b""
    while at < len(png):
        n, kind = struct.unpack(">I4s", png[at:at + 8])
        data = png[at + 8:at + 8 + n]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", data)
        elif kind == b"IDAT":
            idat += data
        at += 12 + n
    raw = zlib.decompress(idat)
    assert head[:2] == (256, 256) and head[2:4] == (8, 6)
    stride = 1 + 256 * 4
    return [raw[y * stride + 1:(y + 1) * stride] for y in range(256)]


def test_a_tile_is_cut_where_there_is_land_and_none_where_there_is_sea(tmp_path):
    _, _, rows = relief.read_rows(_world(tmp_path))
    levels = relief.pyramid(relief.planes(list(rows)))
    px = _png_pixels(relief.tile_png(levels, 0, 0, 0))
    assert px[10][:4] == bytes(LAND) + b"\xff" and px[10][-1] == 0 and px[250][3] == 0     # land top left, sea the rest
    assert relief.tile_png(levels, 2, 3, 3) == b""                  # the south-east: sea only
    assert relief.tile_png(levels, 2, 0, 0) != b""


def test_cut_writes_the_tiles_and_the_marker_last_and_tile_reads_them(tmp_path):
    z = tmp_path / "r.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(_world(tmp_path), "NE/w.tif")
    dest = tmp_path / "relief"
    n = relief.cut(z, dest, say=lambda *_: None)
    doc = json.loads((dest / "relief.json").read_text())
    assert doc["tiles"] == n > 0 and doc["maxzoom"] == relief.MAXZ and doc["form"] == relief.FORM
    assert relief.tile(dest, 0, 0, 0)[:4] == b"\x89PNG" and relief.tile(dest, 2, 3, 3) == b"" and relief.tile(dest, 9, 0, 0) == b""
    assert not list(dest.glob("tmp*"))                              # the unpacked TIFF is gone


def test_the_settings_bubble_keeps_its_choices_per_machine():
    for key in ("hydra-map-shade", "hydra-map-relief", "hydra-map-basemap"):
        assert uiprefs.scope(key) == "machine", key


def test_the_atlas_offers_the_relief_only_once_it_is_installed(tmp_path, monkeypatch):
    from hydra.wiki import site  # noqa: F401  (the views import in site's order)
    from hydra.wiki.views import geomap
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path))
    assert geomap.relief_tiles() is None
    (tmp_path / "relief").mkdir()
    (tmp_path / "relief" / "relief.json").write_text(json.dumps({"form": 1, "maxzoom": 5, "tiles": 7}))
    got = geomap.relief_tiles()
    assert got["tiles"] == "/geo/relief/{z}/{x}/{y}.png?v=1-7" and got["maxzoom"] == 5 and got["attribution"]


def _all_land_tile():
    """A z0 tile of opaque land, as relief.py writes one."""
    return relief._png([bytes(LAND + (255,)) * relief.SIZE for _ in range(relief.SIZE)])


def _alpha(png):
    raw = zlib.decompress(png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8])
    stride = relief.SIZE * 4 + 1
    return [raw[r * stride + 1:(r + 1) * stride][3::4] for r in range(relief.SIZE)]


def test_the_relief_is_clipped_to_the_state_shapes():
    """The tile's own land runs past the coast; the countries' shapes hold it: land inside stays, the sea is clear, an edge is partial."""
    square = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
              "geometry": {"type": "Polygon", "coordinates": [[[-90, -40], [0, -40], [0, 40], [-90, 40], [-90, -40]]]}}]}
    countries = json.dumps(square).encode()
    a = _alpha(relief.clip(_all_land_tile(), countries, 0, 0, 0))
    assert a[128][64] == 255 and a[128][192] == 0 and a[5][64] == 0
    assert relief.clip(_all_land_tile(), json.dumps({"type": "FeatureCollection", "features": []}).encode(), 0, 0, 0) == b""
