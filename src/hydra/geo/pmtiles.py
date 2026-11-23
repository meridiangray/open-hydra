"""pmtiles.py — reading a PMTiles v3 archive (https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md),
from a local file or a remote URL by HTTP range requests. No dependency.

An archive is one file: a 127-byte header, a root directory, metadata, leaf directories and the tiles.
A tile's id is its position on a Hilbert curve, counted across zoom levels; a directory maps runs of ids
to byte ranges, or (run length 0) to a leaf directory holding the next level of detail.

    Reader(source)            source: a path, or a URL (read by ranges), or any read(offset, length)
    Reader.header             {root_offset, ..., tile_compression, tile_type, min_zoom, max_zoom, bounds}
    Reader.tile(z, x, y)      -> the tile's bytes as stored (gzip-compressed for Protomaps), or None
    zxy_to_id(z, x, y), id_to_zxy(tile_id)

Directories are cached (in memory, and on disk when `cache_dir` is given: a remote archive's directories
are fetched once). Tile bytes are not cached here: hydra/geo/basemap.py keeps the tiles.
"""
from __future__ import annotations

import gzip
import struct
import threading
import urllib.request
from pathlib import Path

UA = "hydra (https://github.com/meridiangray/open-hydra)"
COMPRESSION = {0: "unknown", 1: "none", 2: "gzip", 3: "brotli", 4: "zstd"}
TILE_TYPE = {0: "unknown", 1: "mvt", 2: "png", 3: "jpeg", 4: "webp", 5: "avif"}


class PMTilesError(ValueError):
    pass


# ---- tile ids ------------------------------------------------------------------------------------

def _rotate(n, x, y, rx, ry):
    if ry == 0:
        if rx == 1:
            x, y = n - 1 - x, n - 1 - y
        x, y = y, x
    return x, y


def zxy_to_id(z: int, x: int, y: int) -> int:
    if z > 31 or not (0 <= x < 1 << z and 0 <= y < 1 << z):
        raise PMTilesError(f"no tile {z}/{x}/{y}")
    acc = ((1 << (2 * z)) - 1) // 3                 # the tiles of every lower zoom
    d, s = 0, (1 << z) >> 1
    while s > 0:
        rx = 1 if x & s else 0
        ry = 1 if y & s else 0
        d += s * s * ((3 * rx) ^ ry)
        x, y = _rotate(s, x, y, rx, ry)
        s >>= 1
    return acc + d


def id_to_zxy(tile_id: int) -> tuple[int, int, int]:
    acc, z = 0, 0
    while True:
        n = 1 << (2 * z)
        if tile_id < acc + n:
            break
        acc += n
        z += 1
    t, x, y, s = tile_id - acc, 0, 0, 1
    while s < 1 << z:
        rx = 1 & (t // 2)
        ry = 1 & (t ^ rx)
        x, y = _rotate(s, x, y, rx, ry)
        x, y = x + s * rx, y + s * ry
        t //= 4
        s <<= 1
    return z, x, y


# ---- reading ---------------------------------------------------------------------------------------

def _varint(b: bytes, i: int) -> tuple[int, int]:
    out, shift = 0, 0
    while True:
        c = b[i]
        i += 1
        out |= (c & 0x7F) << shift
        if c < 0x80:
            return out, i
        shift += 7


def parse_directory(b: bytes) -> list[tuple[int, int, int, int]]:
    """[(tile_id, offset, length, run_length)]; run_length 0: a leaf directory."""
    n, i = _varint(b, 0)
    ids, runs, lens, offs = [], [], [], []
    last = 0
    for _ in range(n):
        v, i = _varint(b, i)
        last += v
        ids.append(last)
    for _ in range(n):
        v, i = _varint(b, i)
        runs.append(v)
    for _ in range(n):
        v, i = _varint(b, i)
        lens.append(v)
    for k in range(n):
        v, i = _varint(b, i)
        offs.append(offs[k - 1] + lens[k - 1] if v == 0 and k > 0 else v - 1)
    return list(zip(ids, offs, lens, runs))


def _find(entries, tile_id):
    lo, hi = 0, len(entries) - 1
    while lo <= hi:
        mid = (lo + hi) >> 1
        c = tile_id - entries[mid][0]
        if c > 0:
            lo = mid + 1
        elif c < 0:
            hi = mid - 1
        else:
            return entries[mid]
    if hi >= 0:
        e = entries[hi]
        if e[3] == 0 or tile_id - e[0] < e[3]:
            return e
    return None


def parse_header(b: bytes) -> dict:
    if len(b) < 127 or b[:7] != b"PMTiles":
        raise PMTilesError("not a PMTiles archive")
    if b[7] != 3:
        raise PMTilesError(f"PMTiles version {b[7]}; hydra reads version 3")
    f = struct.unpack("<11Q", b[8:96])
    w, s, e, n = (x / 1e7 for x in struct.unpack("<4i", b[102:118]))
    return {"root_offset": f[0], "root_length": f[1], "metadata_offset": f[2], "metadata_length": f[3],
            "leaf_offset": f[4], "leaf_length": f[5], "data_offset": f[6], "data_length": f[7],
            "addressed_tiles": f[8], "tile_entries": f[9], "tile_contents": f[10], "clustered": bool(b[96]),
            "internal_compression": COMPRESSION.get(b[97], "unknown"), "tile_compression": COMPRESSION.get(b[98], "unknown"),
            "tile_type": TILE_TYPE.get(b[99], "unknown"), "min_zoom": b[100], "max_zoom": b[101],
            "bounds": [w, s, e, n], "center_zoom": b[118]}


class Source:
    """read(offset, length) over a local file or a URL."""

    def __init__(self, where: str | Path, timeout: float = 30):
        self.where, self.timeout = str(where), timeout
        self.remote = self.where.startswith(("http://", "https://"))
        self._lock = threading.Lock()
        self._fh = None

    def read(self, offset: int, length: int) -> bytes:
        if length <= 0:
            return b""
        if self.remote:
            req = urllib.request.Request(self.where, headers={"User-Agent": UA,
                                                              "Range": f"bytes={offset}-{offset + length - 1}"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                if r.status != 206:
                    raise PMTilesError(f"{self.where} does not answer range requests ({r.status})")
                return r.read()
        with self._lock:
            if self._fh is None:
                self._fh = open(self.where, "rb")
            self._fh.seek(offset)
            return self._fh.read(length)

    def close(self):
        if self._fh:
            self._fh.close()
            self._fh = None


class Reader:
    def __init__(self, source, cache_dir: str | Path | None = None, header_bytes: bytes | None = None):
        self.src = source if hasattr(source, "read") else Source(source)
        self.cache_dir = Path(cache_dir) if cache_dir else None
        head = header_bytes or self._cached("header", 0, 16384)
        self.header = parse_header(head)
        self._root_head = head
        self._dirs: dict[tuple[int, int], list] = {}
        self._lock = threading.Lock()

    def _cached(self, kind: str, offset: int, length: int) -> bytes:
        f = self.cache_dir / f"{kind}-{offset}-{length}.bin" if self.cache_dir else None
        if f and f.is_file():
            return f.read_bytes()
        b = self.src.read(offset, length)
        if f:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".part")
            tmp.write_bytes(b)
            tmp.replace(f)
        return b

    def _decompress(self, b: bytes, how: str) -> bytes:
        if how == "gzip":
            return gzip.decompress(b)
        if how in ("none", "unknown"):
            return b
        raise PMTilesError(f"{how} compression is not read here")

    def _directory(self, offset: int, length: int) -> list:
        key = (offset, length)
        with self._lock:
            if key in self._dirs:
                return self._dirs[key]
        h = self.header
        if offset == h["root_offset"] and offset + length <= len(self._root_head):
            raw = self._root_head[offset:offset + length]
        else:
            raw = self._cached("dir", offset, length)
        entries = parse_directory(self._decompress(raw, h["internal_compression"]))
        with self._lock:
            if len(self._dirs) > 4096:
                self._dirs.clear()
            self._dirs[key] = entries
        return entries

    def locate(self, z: int, x: int, y: int) -> tuple[int, int] | None:
        """(absolute offset, length) of a tile's bytes, or None when the archive has no such tile."""
        h = self.header
        if not h["min_zoom"] <= z <= h["max_zoom"]:
            return None
        tid = zxy_to_id(z, x, y)
        off, length = h["root_offset"], h["root_length"]
        for _ in range(4):                          # the spec allows at most three levels of leaves
            e = _find(self._directory(off, length), tid)
            if e is None:
                return None
            if e[3] > 0:
                return h["data_offset"] + e[1], e[2]
            off, length = h["leaf_offset"] + e[1], e[2]
        raise PMTilesError("directories nest deeper than the spec allows")

    def tile(self, z: int, x: int, y: int) -> bytes | None:
        at = self.locate(z, x, y)
        return self.src.read(*at) if at else None

    def close(self) -> None:
        if hasattr(self.src, "close"):
            self.src.close()

    def metadata(self) -> dict:
        import json
        h = self.header
        raw = self._cached("metadata", h["metadata_offset"], h["metadata_length"])
        return json.loads(self._decompress(raw, h["internal_compression"]) or b"{}")
