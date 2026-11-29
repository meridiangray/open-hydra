"""relief.py — the Atlas's shaded relief, cut on this machine from Natural Earth's raster: no GDAL, no Pillow, no network.

Natural Earth II with Shaded Relief (1:50m, public domain) is one uncompressed equirectangular TIFF, 10800 x 5400,
about 3.7 km a pixel, with the sea left flat white (251, 251, 251). It is cut here into Web Mercator PNG tiles, the
sea transparent, so the Atlas lays them over its land and under its water, roads and borders (wiki/assets/geomap.js):

    relief/relief.json            what was cut (form, zooms, tile count): written last, it marks the layer installed
    relief/<z>/<x>/<y>.png        a tile, RGBA, 256 pixels; a tile of sea only is not written

Tiles go to MAXZ = 5 (a pixel of the source is a pixel there); the map draws them larger beyond. A tile is read from the
source pyramid at the level whose pixel is no finer than the tile's (each level a box average of the one below, the
sea left out of the colour so a coast is not washed white); the source's rows and columns are picked, not blended.

    cut(zip_path, dest, say)   cut every tile; -> the number written
    tile(dest, z, x, y)        -> the PNG's bytes, or b"" when there is none
    tile_png(levels, z, x, y)  -> a tile cut from the pyramid (levels), or b""
"""
from __future__ import annotations

import json
import math
import re
import struct
import tempfile
import zipfile
import zlib
from operator import itemgetter
from pathlib import Path

FORM = 2                                    # raise it when the cutting changes, so a kept cut is made again
MAXZ = 5
SIZE = 256
SEA = b"\xfb\xfb\xfb"                       # the source's flat sea


def _tags(f, e: str) -> dict:
    f.seek(4)
    f.seek(struct.unpack(e + "I", f.read(4))[0])
    out = {}
    for _ in range(struct.unpack(e + "H", f.read(2))[0]):
        tag, typ, n, val = struct.unpack(e + "HHI4s", f.read(12))
        size = {3: 2, 4: 4}.get(typ)
        if size is None:
            continue
        code = "H" if typ == 3 else "I"
        if size * n <= 4:
            out[tag] = struct.unpack(e + code * n, val[:size * n])
        else:
            here = f.tell()
            f.seek(struct.unpack(e + "I", val)[0])
            out[tag] = struct.unpack(e + code * n, f.read(size * n))
            f.seek(here)
    return out


def read_rows(path):
    """An uncompressed 8-bit RGB TIFF -> (width, height, an iterator of its rows' bytes, RGBRGB…)."""
    f = open(path, "rb")
    e = "<" if f.read(2) == b"II" else ">"
    t = _tags(f, e)
    w, h = t[256][0], t[257][0]
    if (t.get(259, (1,))[0] != 1 or t.get(277, (1,))[0] != 3 or t.get(284, (1,))[0] != 1
            or set(t.get(258, (8,))) != {8}):
        f.close()
        raise RuntimeError("the relief is not an uncompressed 8-bit RGB TIFF")
    per = t.get(278, (h,))[0]

    def rows():
        with f:
            for i, off in enumerate(t[273]):
                n = min(per, h - i * per)
                f.seek(off)
                block = f.read(n * w * 3)
                for r in range(n):
                    yield block[r * w * 3:(r + 1) * w * 3]
    return w, h, rows()


_IS_SEA = bytes(1 if v == SEA[0] else 0 for v in range(256))
_CLEAR = bytes(0 if v else 255 for v in range(256))
_RUNS = re.compile(b"\x01+")


def sea_mask(row: bytes) -> int:
    """One source row -> its sea as an integer, one byte (0 or 1) to a pixel."""
    a = [int.from_bytes(row[c::3].translate(_IS_SEA), "little") for c in range(3)]
    return a[0] & a[1] & a[2]


def planar(row: bytes, near: tuple = (0, 0, 0)) -> tuple:
    """One source row -> (r, g, b, a) bytes. The sea and the pixel on every side of it (the coast's blend with the sea's white)
    are alpha 0 and take the colour of the land beside them, so a coast is not washed white when the levels are averaged.
    `near` is the sea masks of the row above, this row and the row below."""
    w = len(row) // 3
    up, here, down = near
    mask = (here | up | down | (here << 8) | (here >> 8)) & int.from_bytes(b"\x01" * w, "little")
    plane = mask.to_bytes(w, "little")
    r, g, b = bytearray(row[0::3]), bytearray(row[1::3]), bytearray(row[2::3])
    for m in _RUNS.finditer(plane):
        p, q = m.start(), m.end()
        at = p - 1 if p else q if q < w else None
        if at is not None:
            for c in (r, g, b):
                c[p:q] = bytes([c[at]]) * (q - p)
    return bytes(r), bytes(g), bytes(b), plane.translate(_CLEAR)


def planes(rows):
    """The source's rows -> their planar rows (planar), each knowing the sea of the rows beside it."""
    masks = [sea_mask(r) for r in rows]
    for i, row in enumerate(rows):
        yield planar(row, (masks[i - 1] if i else 0, masks[i], masks[i + 1] if i + 1 < len(rows) else 0))


def _avg(x: bytes, y: bytes) -> bytes:
    """The floor of the mean of two byte strings, byte by byte."""
    n = len(x)
    mask = int.from_bytes(b"\x7f" * n, "little")
    a, b = int.from_bytes(x, "little"), int.from_bytes(y, "little")
    return ((a & b) + (((a ^ b) >> 1) & mask)).to_bytes(n, "little")


def _half(rows: list) -> list:
    """A level's rows -> the level above: each 2 x 2 block one pixel (an odd last row or column is dropped)."""
    out = []
    for i in range(0, len(rows) - 1, 2):
        ch = []
        for c in range(4):
            a, b = rows[i][c], rows[i + 1][c]
            n = len(a) // 2
            ch.append(_avg(_avg(a[0:2 * n:2], a[1:2 * n:2]), _avg(b[0:2 * n:2], b[1:2 * n:2])))
        out.append(tuple(ch))
    return out


def pyramid(rows) -> list:
    """The source's rows (planar) -> its levels, each half the size of the one before, down to a world 256 pixels wide or less."""
    levels = [list(rows)]
    while len(levels[-1][0][0]) > SIZE:
        levels.append(_half(levels[-1]))
    return levels


def _png(rgba_rows: list) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + r for r in rgba_rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def source_row(lat_rad_y: float, height: int) -> int:
    """The row of an equirectangular image `height` rows high that holds a Web Mercator y (0 at the top, 1 at the bottom)."""
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * lat_rad_y))))
    return min(height - 1, max(0, int((90 - lat) / 180 * height)))


def tile_png(levels: list, z: int, x: int, y: int) -> bytes:
    """One tile from the pyramid, or b"" when it holds no land."""
    world = SIZE << z
    L = min(len(levels) - 1, max(0, int(math.log2(len(levels[0][0][0]) / world))))
    rows, w, h = levels[L], len(levels[L][0][0]), len(levels[L])
    cols = itemgetter(*[min(w - 1, int((x * SIZE + k + .5) / world * w)) for k in range(SIZE)])
    made, out, land = {}, [], False
    for r in range(SIZE):
        sy = source_row((y * SIZE + r + .5) / world, h)
        if sy not in made:
            ch = [bytes(cols(p)) for p in rows[sy]]
            land = land or any(ch[3])
            line = bytearray(SIZE * 4)
            for c in range(4):
                line[c::4] = ch[c]
            made[sy] = bytes(line)
        out.append(made[sy])
    return _png(out) if land else b""


def cut(zip_path, dest, say=print) -> int:
    """Cut every tile of the zipped relief into dest; -> the number written. The marker is written last."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    marker = dest / "relief.json"
    marker.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp, zipfile.ZipFile(zip_path) as z:
        name = next((n for n in z.namelist() if n.lower().endswith(".tif")), None)
        if name is None:
            raise RuntimeError("the relief download holds no TIFF")
        tif = Path(tmp) / "relief.tif"
        with z.open(name) as src, open(tif, "wb") as out:
            while block := src.read(1 << 22):
                out.write(block)
        say("  reading the relief")
        w, h, rows = read_rows(tif)
        levels = pyramid(planes(list(rows)))
    n = 0
    for zoom in range(MAXZ + 1):
        say(f"  cutting zoom {zoom}")
        for x in range(1 << zoom):
            for y in range(1 << zoom):
                png = tile_png(levels, zoom, x, y)
                if png:
                    f = dest / str(zoom) / str(x) / f"{y}.png"
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(png)
                    n += 1
    marker.write_text(json.dumps({"form": FORM, "maxzoom": MAXZ, "tiles": n, "source": [w, h]}), encoding="utf-8")
    return n


def tile(dest, z: int, x: int, y: int) -> bytes:
    """A cut tile's PNG, or b"" when there is none (not cut, or sea)."""
    if not (0 <= z <= MAXZ and 0 <= x < 1 << z and 0 <= y < 1 << z):
        return b""
    f = Path(dest) / str(z) / str(x) / f"{y}.png"
    return f.read_bytes() if f.is_file() else b""


# -- clipping to the land: the tiles' own coast is the source's 3.7 km mask, which runs past the state shapes the map draws --

SUB = 4                                     # sub-rows to a pixel when a shape is filled (the edge's coverage is the alpha)
_RINGS: dict = {}                           # the countries' bytes (by identity) -> their outer rings, in the unit square of Web Mercator
_CLIPPED: dict = {}                         # (countries' id, z, x, y) -> the clipped PNG, the newest last


def rings(countries: bytes) -> list:
    """The countries (their gzipped GeoJSON, as the register serves it) -> [(west, north, east, south, points)] of every outer ring,
    the points as (x, y) in the unit square of Web Mercator. Kept for the last countries asked."""
    if _RINGS.get("for") is not countries:
        import gzip
        doc = json.loads(gzip.decompress(countries) if countries[:2] == b"\x1f\x8b" else countries)
        out = []
        for f in doc.get("features", []):
            g = f.get("geometry") or {}
            polys = [g["coordinates"]] if g.get("type") == "Polygon" else g["coordinates"] if g.get("type") == "MultiPolygon" else []
            for poly in polys:
                pts = [((lon + 180) / 360, .5 - math.log(math.tan(math.pi / 4 + math.radians(max(-85.0511, min(85.0511, lat))) / 2)) / (2 * math.pi))
                       for lon, lat in poly[0]]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                out.append((min(xs), min(ys), max(xs), max(ys), pts))
        _RINGS.clear()
        _RINGS.update({"for": countries, "rings": out})
        _CLIPPED.clear()
    return _RINGS["rings"]


def land_cover(rs: list, z: int, x: int, y: int) -> list:
    """The share of each pixel of a tile that the rings hold, 256 rows of 256 floats 0..1, or None when none does."""
    world = SIZE << z
    n = SIZE * SUB
    runs = [[] for _ in range(n)]                       # per sub-row, the intervals of land (the rings' union)
    hit = False
    for west, north, east, south, pts in rs:
        if east * world < x * SIZE or west * world > (x + 1) * SIZE or south * world < y * SIZE or north * world > (y + 1) * SIZE:
            continue
        hit = True
        cross = {}
        px = [(a * world - x * SIZE, b * world - y * SIZE) for a, b in pts]
        for (ax, ay), (bx, by) in zip(px, px[1:]):
            if ay == by:
                continue
            lo, hi = (ay, by) if ay < by else (by, ay)
            k0, k1 = max(0, math.ceil(lo * SUB - .5)), min(n - 1, math.ceil(hi * SUB - .5) - 1)
            slope = (bx - ax) / (by - ay)
            for k in range(k0, k1 + 1):
                cross.setdefault(k, []).append(ax + ((k + .5) / SUB - ay) * slope)
        for k, xs in cross.items():
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                runs[k].append((xs[i], xs[i + 1]))
    if not hit:
        return None
    rows, any_land = [], False
    for r in range(SIZE):
        part, diff = [0.] * (SIZE + 1), [0.] * (SIZE + 2)
        for k in range(r * SUB, (r + 1) * SUB):
            end = -1.
            for a, b in sorted(runs[k]):
                a, b = max(a, end, 0.), min(b, float(SIZE))
                if b <= a:
                    continue
                end = b
                ia, ib = int(a), int(b)
                if ia == ib:
                    part[ia] += b - a
                else:
                    part[ia] += ia + 1 - a
                    diff[ia + 1] += 1
                    diff[ib] -= 1
                    part[ib] += b - ib
        run, row = 0., []
        for c in range(SIZE):
            run += diff[c]
            row.append(min(1., (part[c] + run) / SUB))
        any_land = any_land or any(row)
        rows.append(row)
    return rows if any_land else None


def clip(png: bytes, countries: bytes, z: int, x: int, y: int) -> bytes:
    """A cut tile with its alpha held to the countries' land (an edge pixel by the share of it that is land), or b"" when none is
    left. The tile is one this module wrote (8-bit RGBA, every scanline unfiltered); anything else is returned as it came."""
    if not png:
        return png
    key = (id(countries), z, x, y)
    if key in _CLIPPED:
        return _CLIPPED[key]
    rs = rings(countries)
    cover = land_cover(rs, z, x, y)
    out = b""
    if cover is not None:
        try:
            raw = zlib.decompress(b"".join(png[i + 8:i + 8 + struct.unpack(">I", png[i:i + 4])[0]] for i in _idat(png)))
        except (zlib.error, struct.error):
            return png
        stride = SIZE * 4 + 1
        if len(raw) != stride * SIZE or any(raw[r * stride] for r in range(SIZE)):
            return png
        made = []
        for r in range(SIZE):
            line = bytearray(raw[r * stride + 1:(r + 1) * stride])
            row = cover[r]
            if min(row) < 1:
                line[3::4] = bytes(int(a * c + .5) for a, c in zip(line[3::4], row))
            made.append(bytes(line))
        out = _png(made)
    _CLIPPED[key] = out
    while len(_CLIPPED) > 2048:
        _CLIPPED.pop(next(iter(_CLIPPED)))
    return out


def _idat(png: bytes):
    """The offsets of a PNG's IDAT chunks (each the offset of its length field)."""
    i = 8
    while i + 8 <= len(png):
        n = struct.unpack(">I", png[i:i + 4])[0]
        if png[i + 4:i + 8] == b"IDAT":
            yield i
        i += 12 + n
