"""atlas.py — the Atlas's own basemap, cut on this machine from the register: no tile server, no network.

What the Atlas draws under the archive's entries (wiki/assets/geomap.js `style`, after the geo-tools design):

    land and country lines   the register's adm0 layer, one simplified file (register.Store.display, /geo/register/adm0.json)
    regions, districts and towns   vector tiles cut here from the register's shards (/geo/atlas/<z>/<x>/<y>.mvt):
        adm1     region outlines, as lines, in tiles from zoom 3
        adm2     district outlines, as lines, from zoom 6
        adm1lbl  a region's name, at the middle of its largest part, zooms 4 to 7
        towns    GeoNames towns, each with its tier `t` (TIERS: by population, each from its own zoom)
        roads    Natural Earth's roads (the register's `roads` layer, when it holds it), each with its class `c`: "a" major
                 highways from zoom 3, "b" the other roads from zoom 6

        lakes    Natural Earth's lakes (the register's `lakes` layer, when it holds it), polygons with holes, each from the
                 zoom its `min_zoom` gives (lake_from): the great lakes from zoom 3, the small ones as the map comes closer
        rivers   Natural Earth's rivers (the register's `rivers` layer, when it holds it), lines, each from the zoom its
                 `min_zoom` gives (river_from): the great rivers from zoom 3, the small ones as the map comes closer; each
                 with its class `c`: "a" a great river (first zoom 3 or 4), "b" any other

Tiles stop at zoom 10 (the map draws them larger beyond). Each country's outlines are first cut once into bands of
detail, one per range of tile zooms, in Web Mercator units; a tile then reads the bands of the countries it touches.
Both are kept in the register's cache folder, named by the register's files and FORM, so a new install or a new way
of cutting is never served from an old one:

    cache/atlas-<tag>/cut/<ISO3>/<part>.json.gz   a country's PARTS: each band of each level, its region labels
    cache/atlas-<tag>/towns.json.gz               every town of TOWN_KEEP people or more, and each country's box
    cache/atlas-<tag>/tiles/<z>/<x>/<y>.mvt.gz    a tile, gzipped (an empty file: nothing there); with roads, lakes or rivers,
                                                  in tiles-<their files' tag>/, so a new file makes its tiles again

The shards are read as registerpack.py writes them (boundaries/<ISO3>.json.gz, its index, settlements/<ISO2>.json.gz).

    tile(store, z, x, y)   -> the tile, gzipped MVT, or b"" when nothing is there
    warm(store, say)       cut every country now (after an install), so no first view waits
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import pickle
import shutil
import threading
from collections import OrderedDict
from pathlib import Path

from hydra.geo import mvt

FORM = 2                                 # raise it when the cutting changes, so kept cuts and tiles are made again
MINZ, MAXZ = 3, 10
EXTENT, BUFFER = 4096, 64                # tile units; a line runs on this far past the tile's edge
GRID = 1 << (MAXZ + 12)                  # the world in tile units at MAXZ: the cut outlines' integer grid
BANDS = {"adm1": (5, 8, 10), "adm2": (8, 10)}       # a band serves the tile zooms up to its number
FROM = {"adm1": 3, "adm2": 6}            # the first tile zoom carrying each level
LABELS = (4, 7)                          # the tile zooms carrying region names
TIERS = (("a", 1_000_000, 3), ("b", 150_000, 5), ("c", 20_000, 7), ("d", 0, 9))   # tier, least population, first tile zoom
TOWN_KEEP = 20_000                       # towns below this come from their country's shard, from tier d's zoom
CUTS_KEPT = 256                          # parts of country cuts kept in memory
PARTS = [f"{lv}.{b}" for lv, bands in BANDS.items() for b in bands] + ["lbl"]
ROAD_BANDS = {"a": (4, 6, 8, 10), "b": (6, 8, 10)}   # each road class's bands, as BANDS (the major roads reach out to zoom 3)
ROAD_FROM = {"a": 3, "b": 6}             # the first tile zoom carrying each road class
ROAD_CELL = GRID >> 5                    # the roads are indexed on a grid of cells this wide (the world is 32 across)
LAKE_BANDS = (4, 6, 8, 10)               # the lakes' bands, as BANDS (a lake of the first zoom 3 is drawn from the band of zoom 4)
LAKE_ZOOMS = (3, 6)                      # the first tile zooms a lake can have
RIVER_BANDS = (4, 6, 8, 10)              # the rivers' bands, as BANDS
RIVER_ZOOMS = (3, 7)                     # the first tile zooms a river can have
GREAT_RIVER = 4.7                        # a river shown from this `min_zoom` or sooner is class "a"


def lake_from(min_zoom: float) -> int:
    """The first tile zoom of a lake, from Natural Earth's `min_zoom` (the zoom of a 256-pixel map: one tile zoom less here)."""
    return max(LAKE_ZOOMS[0], min(LAKE_ZOOMS[1], math.ceil(min_zoom) - 1))


def river_from(min_zoom: float) -> int:
    """The first tile zoom of a river, from Natural Earth's `min_zoom` (as lake_from)."""
    return max(RIVER_ZOOMS[0], min(RIVER_ZOOMS[1], math.ceil(min_zoom) - 1))


def group(name: str) -> list:
    """The parts cut together with this one: those of the same band (region names go with the coarsest). A tile reads
    one band, so a country is cut no finer than the zooms in view ask (the coarse band for many countries at once)."""
    band = name.split(".")[1] if "." in name else str(min(min(b) for b in BANDS.values()))
    return [p for p in PARTS if p.endswith("." + band)] + (["lbl"] if band == str(min(min(b) for b in BANDS.values())) else [])


def merc(lon: float, lat: float) -> tuple[int, int]:
    """[lon, lat] on the GRID (Web Mercator, y down)."""
    lat = max(-85.05112878, min(85.05112878, lat))
    s = math.sin(math.radians(lat))
    return round((lon + 180) / 360 * GRID), round((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * GRID)


def _ring(r: list, q: int) -> list:
    """A ring's [lon, lat] points on the GRID (merc, a ring at a time), snapped to q, repeats dropped."""
    sin, log, k, lim = math.sin, math.log, math.pi / 180, 85.05112878
    kx, ky, h = GRID / 360 / q, GRID / (4 * math.pi) / q, GRID / 2 / q
    out, last = [], None
    for p in r:
        s = sin(max(-lim, min(lim, p[1])) * k)
        pt = (round((p[0] + 180) * kx) * q, round(h - log((1 + s) / (1 - s)) * ky) * q)
        if pt != last:
            out.append(pt)
            last = pt
    return out


def _thin(pts: list, tol: float) -> list:
    """Fewer points in one pass: a point goes when it lies within tol of the line from the last point kept to the next."""
    if len(pts) < 3:
        return pts
    out, t2 = [pts[0]], tol * tol
    for i in range(1, len(pts) - 1):
        ax, ay = out[-1]
        px, py = pts[i]
        bx, by = pts[i + 1]
        dx, dy = bx - ax, by - ay
        c = (px - ax) * dy - (py - ay) * dx
        if c * c > t2 * (dx * dx + dy * dy) or (not dx and not dy):
            out.append(pts[i])
    out.append(pts[-1])
    return out


def _snap(line: list, q: int) -> list:
    out, last = [], None
    for x, y in line:
        p = (round(x / q) * q, round(y / q) * q)
        if p != last:
            out.append(p)
            last = p
    return out


def _split(line: list) -> list:
    """A line split where it crosses the antimeridian."""
    out, run = [], []
    for p in line:
        if run and abs(p[0] - run[-1][0]) > GRID // 2:
            out.append(run)
            run = []
        run.append(p)
    out.append(run)
    return [r for r in out if len(r) >= 2]


def _bands(line: list, bands) -> dict:
    """A ring's line, already snapped to the finest of these bands, at each band's detail, each from the one before:
    snapped to half a pixel at the band's zoom (a pixel is 8 tile units) and, below MAXZ, thinned to within it. A line
    under a pixel across at a band is left out of it and of every coarser one."""
    xs, ys = [p[0] for p in line], [p[1] for p in line]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    out = {}
    for i, b in enumerate(sorted(bands, reverse=True)):
        q = 4 << (MAXZ - b)
        if span < 2 * q:
            break
        if i:
            line = _snap(line, q)
        if b < MAXZ:
            line = _thin(line, q)
        out[b] = line
    return out


def _pack(line: list) -> list:
    xs, ys = [p[0] for p in line], [p[1] for p in line]
    return [min(xs), min(ys), max(xs), max(ys), [c for p in line for c in p]]


def _area(ring: list) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:])) / 2


def cut(path: Path, parts=PARTS) -> dict:
    """These of a country's PARTS from its boundaries shard: each band of each level, lines as [x0, y0, x1, y1,
    [x, y, ...]] (their box first), and "lbl", its regions' names [[x, y, name]], each at the vertex mean of the
    region's largest part."""
    doc = json.loads(gzip.decompress(Path(path).read_bytes()))
    want = {lv: tuple(b for b in bands if f"{lv}.{b}" in parts) for lv, bands in BANDS.items()}
    out = {p: [] for p in parts}
    for u in doc.get("features") or ():
        lv, g = u.get("lv"), u.get("g") or {}
        if not want.get(lv) and not (lv == "adm1" and "lbl" in parts):
            continue
        polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates") or [] if g.get("type") == "MultiPolygon" else []
        if want.get(lv):
            q = 4 << (MAXZ - max(want[lv]))
            for poly in polys:
                for r in poly:
                    for part in _split(_ring(r, q)):
                        for b, line in _bands(part, want[lv]).items():
                            if len(line) >= 2:
                                out[f"{lv}.{b}"].append(_pack(line))
        if lv == "adm1" and "lbl" in parts and polys and u.get("name"):
            ring = max((p[0] for p in polys if p and p[0]), key=lambda r: abs(_area(r)), default=None)
            if ring:
                pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
                out["lbl"].append([*merc(sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)), u["name"]])
    return out


def _clip(pts: list, lo: float, hi: float) -> list:
    """A line in tile units, clipped to the square [lo, hi] (Liang-Barsky, segment by segment), rounded, as runs."""
    out, run = [], []
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        t0, t1, dx, dy = 0.0, 1.0, bx - ax, by - ay
        ok = True
        for p, q in ((-dx, ax - lo), (dx, hi - ax), (-dy, ay - lo), (dy, hi - ay)):
            if p == 0:
                if q < 0:
                    ok = False
                    break
                continue
            r = q / p
            if p < 0:
                if r > t1:
                    ok = False
                    break
                t0 = max(t0, r)
            else:
                if r < t0:
                    ok = False
                    break
                t1 = min(t1, r)
        if not ok:
            if len(run) > 1:
                out.append(run)
            run = []
            continue
        c = (round(ax + t0 * dx), round(ay + t0 * dy))
        d = (round(ax + t1 * dx), round(ay + t1 * dy))
        if not run or run[-1] != c:
            if len(run) > 1:
                out.append(run)
            run = [c]
        if d != run[-1]:
            run.append(d)
    if len(run) > 1:
        out.append(run)
    return out


def _clip_ring(pts: list, lo: float, hi: float) -> list:
    """A ring in tile units, clipped to the square [lo, hi] (Sutherland-Hodgman), rounded and closed; [] when no area is
    left. The winding is kept."""
    for axis, edge, keep in ((0, lo, 1), (0, hi, -1), (1, lo, 1), (1, hi, -1)):
        out = []
        for i, p in enumerate(pts):
            q = pts[i - 1]
            pin, qin = (p[axis] - edge) * keep >= 0, (q[axis] - edge) * keep >= 0
            if pin != qin:
                t = (edge - q[axis]) / (p[axis] - q[axis])
                out.append((q[0] + t * (p[0] - q[0]), q[1] + t * (p[1] - q[1])))
            if pin:
                out.append(p)
        pts = out
        if len(pts) < 3:
            return []
    ring = []
    for x, y in pts:
        c = [round(x), round(y)]
        if not ring or ring[-1] != c:
            ring.append(c)
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    if len(ring) < 3 or abs(_area(ring + ring[:1])) < 1:
        return []
    return ring + ring[:1]


def _hits(a, b) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _gz_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    tmp.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode(), 5, mtime=0))
    os.replace(tmp, path)


def _read_json(path: Path):
    try:
        return json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, ValueError, EOFError):
        return None


class Atlas:
    """The tiles of one register (its home) as its files are now."""

    def __init__(self, home: Path, tag: str):
        self.home, self.dir = home, home / "cache" / f"atlas-{tag}"
        self._lock, self._towns_lock = threading.Lock(), threading.Lock()
        self._building: dict[str, threading.Lock] = {}
        self._cuts: OrderedDict = OrderedDict()
        self._towns_of: OrderedDict = OrderedDict()
        self._boxes = None
        self._towns = None
        self._kept: dict = {}                            # name -> (stamp, cut) of the roads, the lakes and the rivers
        self._kept_lock = threading.Lock()
        self._made: dict = {}

    # ---- what lies where -------------------------------------------------------------------------
    def boxes(self) -> dict:
        """ISO3 -> the grid boxes of its regions (of its districts, for a country without regions)."""
        if self._boxes is None:
            idx = _read_json(self.home / "boundaries" / "index.json.gz") or {}
            by: dict[str, dict] = {}
            for u in idx.get("units") or ():
                iso3, lv, (w, s, e, n) = u[2], u[3], u[6]
                if lv in BANDS:
                    (x0, y1), (x1, y0) = merc(w, s), merc(e, n)
                    by.setdefault(iso3, {}).setdefault(lv, []).append((x0, y0, x1, y1))
            self._boxes = {iso3: lv.get("adm1") or lv.get("adm2") for iso3, lv in by.items()}
        return self._boxes

    def towns(self) -> dict:
        """{"keep": [[x, y, name, population]] of TOWN_KEEP or more, "box": {ISO2: grid box}}, made once and kept."""
        with self._towns_lock:
            if self._towns is None:
                self._towns = self._make_towns()
        return self._towns

    def _make_towns(self) -> dict:
        f = self.dir / "towns.json.gz"
        got = _read_json(f) if f.is_file() else None
        if got is not None:
            return got
        got = {"keep": [], "box": {}}
        for p in sorted((self.home / "settlements").glob("*.json.gz")):
            if p.name == "index.json.gz":
                continue
            rows = (_read_json(p) or {}).get("rows") or ()
            pts = [(merc(r[3], r[4]), r) for r in rows]
            if not pts:
                continue
            xs, ys = [q[0] for q, _ in pts], [q[1] for q, _ in pts]
            got["box"][p.name.split(".")[0]] = [min(xs), min(ys), max(xs), max(ys)]
            got["keep"] += [[q[0], q[1], r[1], r[6]] for q, r in pts if (r[6] or 0) >= TOWN_KEEP]
        try:
            _gz_json(f, got)
        except OSError:
            pass                                                # a register this user cannot write: made each run
        return got

    def _all_towns(self, cc: str) -> list:
        with self._lock:
            got = self._towns_of.pop(cc, None)
        if got is None:
            rows = (_read_json(self.home / "settlements" / f"{cc}.json.gz") or {}).get("rows") or ()
            got = [[*merc(r[3], r[4]), r[1], r[6] or 0] for r in rows]
        with self._lock:
            self._towns_of[cc] = got
            while len(self._towns_of) > 16:
                self._towns_of.popitem(last=False)
        return got

    # ---- the roads (the register's roads layer; none: no roads in the tiles) ---------------------------
    def _roads_file(self) -> Path | None:
        f = self.home / "roads.json.gz"
        return f if f.is_file() else None

    def roads(self) -> dict:
        """{class: {band: {cell: [line]}}} of the roads file, each line [x0, y0, x1, y1, [x, y, ...]] on the GRID, cut once
        per file (a band keeps what a pixel at its zoom can show), indexed by the ROAD_CELL cells its box touches, and kept
        beside the tiles so a new start reads it, not cuts it; {} without the file."""
        return self._cut_once("roads", self._roads_file(), self._cut_roads)

    def lakes(self) -> dict:
        """{band: {cell: [lake]}} of the lakes file, each lake [x0, y0, x1, y1, [ring, ...], first zoom] (a ring flat, x y x y,
        the outer ring first and wound as an MVT outer ring, the holes the other way), cut and kept as the roads are; {}
        without the file."""
        return self._cut_once("lakes", self._lakes_file(), self._cut_lakes)

    def rivers(self) -> dict:
        """{band: {cell: [river]}} of the rivers file, each river [x0, y0, x1, y1, [x, y, ...], first zoom, class] on the
        GRID, cut and kept as the roads are (a band holds the rivers drawn at its zooms); {} without the file."""
        return self._cut_once("rivers", self._rivers_file(), self._cut_rivers)

    def _cut_once(self, name: str, f: Path | None, cut) -> dict:
        if f is None:
            return {}
        st = f.stat()
        stamp = (st.st_size, st.st_mtime_ns)
        with self._kept_lock:
            got = self._kept.get(name)
            if got is None or got[0] != stamp:
                kept = self.dir / f"{name}-{hashlib.blake2b(f'{stamp}|{FORM}'.encode(), digest_size=4).hexdigest()}.pkl"
                out = None
                try:
                    out = pickle.loads(kept.read_bytes())
                except (OSError, pickle.PickleError, EOFError, AttributeError, ValueError):
                    pass
                if out is None:
                    out = cut(f)
                    try:
                        for old in self.dir.glob(f"{name}-*.pkl"):
                            old.unlink(missing_ok=True)
                        kept.parent.mkdir(parents=True, exist_ok=True)
                        tmp = kept.with_name(f"{kept.name}.{os.getpid()}.part")
                        tmp.write_bytes(pickle.dumps(out, protocol=5))
                        os.replace(tmp, kept)
                    except OSError:
                        pass
                got = self._kept[name] = (stamp, out)
            return got[1]

    @staticmethod
    def _cut_roads(f: Path) -> dict:
        out: dict = {c: {b: {} for b in bs} for c, bs in ROAD_BANDS.items()}
        q = 4
        for x in (_read_json(f) or {}).get("features") or ():
            g, c = x["geometry"], x["properties"].get("c")
            if c not in out:
                continue
            for part in [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]:
                for run in _split(_ring(part, q)):
                    for b, line in _bands(run, ROAD_BANDS[c]).items():
                        if len(line) >= 2:
                            p = _pack(line)
                            for cx in range(p[0] // ROAD_CELL, p[2] // ROAD_CELL + 1):
                                for cy in range(p[1] // ROAD_CELL, p[3] // ROAD_CELL + 1):
                                    out[c][b].setdefault((cx, cy), []).append(p)
        return out

    def _lakes_file(self) -> Path | None:
        f = self.home / "lakes.json.gz"
        return f if f.is_file() else None

    @staticmethod
    def _cut_lakes(f: Path) -> dict:
        out: dict = {b: {} for b in LAKE_BANDS}
        q = 4
        for x in (_read_json(f) or {}).get("features") or ():
            g = x["geometry"]
            first = lake_from(x["properties"].get("z", 7.0))
            for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
                rings = []                                      # each ring's lines by band
                for i, r in enumerate(poly):
                    line = _ring(r, q)
                    if len(line) < 4:
                        if i == 0:
                            break                               # no outer ring, no lake
                        continue
                    if (_area(line) > 0) != (i == 0):           # an outer ring winds one way, a hole the other
                        line.reverse()
                    rings.append(_bands(line, LAKE_BANDS))
                for b in LAKE_BANDS:
                    lines = [r[b] for r in rings if len(r.get(b, ())) >= 4]
                    if not rings or len(rings[0].get(b, ())) < 4:
                        continue                                # the outer ring is under a pixel at this band
                    p = _pack(lines[0])
                    item = [*p[:4], [[c for pt in ln for c in pt] for ln in lines], first]
                    for cx in range(p[0] // ROAD_CELL, p[2] // ROAD_CELL + 1):
                        for cy in range(p[1] // ROAD_CELL, p[3] // ROAD_CELL + 1):
                            out[b].setdefault((cx, cy), []).append(item)
        return out

    def _rivers_file(self) -> Path | None:
        f = self.home / "rivers.json.gz"
        return f if f.is_file() else None

    @staticmethod
    def _cut_rivers(f: Path) -> dict:
        out: dict = {b: {} for b in RIVER_BANDS}
        q = 4
        for x in (_read_json(f) or {}).get("features") or ():
            g, z = x["geometry"], x["properties"].get("z", 7.0)
            first, c = river_from(z), "a" if z <= GREAT_RIVER else "b"
            for part in [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]:
                for run in _split(_ring(part, q)):
                    for b, line in _bands(run, [b for b in RIVER_BANDS if b >= first]).items():
                        if len(line) >= 2:
                            p = [*_pack(line), first, c]
                            for cx in range(p[0] // ROAD_CELL, p[2] // ROAD_CELL + 1):
                                for cy in range(p[1] // ROAD_CELL, p[3] // ROAD_CELL + 1):
                                    out[b].setdefault((cx, cy), []).append(p)
        return out

    def _tiles_dir(self) -> Path:
        files = [f for f in (self._roads_file(), self._lakes_file(), self._rivers_file()) if f is not None]
        if not files:
            return self.dir / "tiles"
        tag = "|".join(f"{st.st_size}|{st.st_mtime_ns}" for st in (f.stat() for f in files))
        if self._lakes_file() is not None:
            tag += "|lakes"
        if self._rivers_file() is not None:
            tag += "|rivers"
        d = self.dir / f"tiles-{hashlib.blake2b(f'{tag}|{FORM}'.encode(), digest_size=4).hexdigest()}"
        if self._made.get("tiles") != d:                       # the tiles of an older roads or lakes file, or from before them, go
            for old in self.dir.glob("tiles*") if self.dir.is_dir() else ():
                if old != d:
                    shutil.rmtree(old, ignore_errors=True)
            self._made["tiles"] = d
        return d

    def part(self, iso3: str, name: str) -> list:
        """One of a country's PARTS: from memory, from the cache, else cut from its shard and kept, once, whoever asks
        first, with the other parts of its group."""
        key = (iso3, name)
        with self._lock:
            got = self._cuts.get(key)
            if got is not None:
                self._cuts.move_to_end(key)
                return got
            lock = self._building.setdefault(iso3, threading.Lock())
        with lock:
            f = self.dir / "cut" / iso3 / f"{name}.json.gz"
            got = _read_json(f) if f.is_file() else None
            if got is None:
                src = self.home / "boundaries" / f"{iso3}.json.gz"
                parts = group(name)
                parts = cut(src, parts) if src.is_file() else {p: [] for p in parts}
                for p, v in parts.items():
                    try:
                        _gz_json(self.dir / "cut" / iso3 / f"{p}.json.gz", v)
                    except OSError:
                        pass                                    # a register this user cannot write: cut each run
                got = parts[name]
            with self._lock:
                self._cuts[key] = got
                while len(self._cuts) > CUTS_KEPT:
                    self._cuts.popitem(last=False)
        return got

    # ---- a tile ----------------------------------------------------------------------------------------
    def tile(self, z: int, x: int, y: int) -> bytes:
        f = self._tiles_dir() / str(z) / str(x) / f"{y}.mvt.gz"
        try:
            return f.read_bytes()
        except OSError:
            pass
        raw = self.make(z, x, y)
        got = gzip.compress(raw, 6, mtime=0) if raw else b""
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f"{f.name}.{threading.get_ident()}.part")
            tmp.write_bytes(got)
            os.replace(tmp, f)
        except OSError:
            pass
        return got

    def make(self, z: int, x: int, y: int) -> bytes:
        """The tile's MVT, uncompressed (b"" when nothing is there)."""
        size = GRID >> z
        x0, y0 = x * size, y * size
        pad = size * BUFFER // EXTENT
        box = (x0 - pad, y0 - pad, x0 + size + pad, y0 + size + pad)
        own = (x0, y0, x0 + size, y0 + size)
        k = EXTENT / size
        here = [c for c, bs in self.boxes().items() if any(_hits(b, box) for b in bs)]
        layers = [("lakes", self._lake_polygons(z, box, x0, y0, k)), ("rivers", self._river_lines(z, box, x0, y0, k))]
        for lv in ("adm2", "adm1"):
            if z < FROM[lv]:
                continue
            band = next(b for b in BANDS[lv] if b >= z)
            feats = []
            for iso3 in here:
                parts = []
                for line in self.part(iso3, f"{lv}.{band}"):
                    if not _hits(line, box):
                        continue
                    c = line[4]
                    pts = [((c[i] - x0) * k, (c[i + 1] - y0) * k) for i in range(0, len(c), 2)]
                    parts += _clip(pts, -BUFFER, EXTENT + BUFFER)
                if parts:
                    feats.append(("line", parts, {}))
            layers.append((lv, feats))
        if LABELS[0] <= z <= LABELS[1]:
            pts = [("point", [[round((lx - x0) * k), round((ly - y0) * k)]], {"n": n})
                   for iso3 in here for lx, ly, n in self.part(iso3, "lbl")
                   if own[0] <= lx < own[2] and own[1] <= ly < own[3]]
            layers.append(("adm1lbl", pts))
        layers.append(("towns", self._town_points(z, own, k)))
        layers.append(("roads", self._road_lines(z, box, x0, y0, k)))
        return mvt.encode(layers, EXTENT)

    def _road_lines(self, z: int, box, x0: int, y0: int, k: float) -> list:
        R = self.roads()
        feats = []
        for c, first in ROAD_FROM.items():
            if z < first or c not in R:
                continue
            bands = ROAD_BANDS[c]
            band = next((b for b in bands if b >= z), bands[-1])
            cells, seen, parts = R[c][band], set(), []
            for cx in range(max(box[0], 0) // ROAD_CELL, min(box[2], GRID - 1) // ROAD_CELL + 1):
                for cy in range(max(box[1], 0) // ROAD_CELL, min(box[3], GRID - 1) // ROAD_CELL + 1):
                    for line in cells.get((cx, cy), ()):
                        if id(line) not in seen and _hits(line, box):
                            seen.add(id(line))
                            cs = line[4]
                            parts += _clip([((cs[i] - x0) * k, (cs[i + 1] - y0) * k) for i in range(0, len(cs), 2)], -BUFFER, EXTENT + BUFFER)
            if parts:
                feats.append(("line", parts, {"c": c}))
        return feats

    def _river_lines(self, z: int, box, x0: int, y0: int, k: float) -> list:
        R = self.rivers()
        if z < RIVER_ZOOMS[0] or not R:
            return []
        cells, seen, parts = R[next((b for b in RIVER_BANDS if b >= z), RIVER_BANDS[-1])], set(), {"a": [], "b": []}
        for cx in range(max(box[0], 0) // ROAD_CELL, min(box[2], GRID - 1) // ROAD_CELL + 1):
            for cy in range(max(box[1], 0) // ROAD_CELL, min(box[3], GRID - 1) // ROAD_CELL + 1):
                for r in cells.get((cx, cy), ()):
                    if id(r) not in seen and r[5] <= z and _hits(r, box):
                        seen.add(id(r))
                        cs = r[4]
                        parts[r[6]] += _clip([((cs[i] - x0) * k, (cs[i + 1] - y0) * k) for i in range(0, len(cs), 2)], -BUFFER, EXTENT + BUFFER)
        return [("line", p, {"c": c}) for c, p in parts.items() if p]

    def _lake_polygons(self, z: int, box, x0: int, y0: int, k: float) -> list:
        L = self.lakes()
        if z < LAKE_ZOOMS[0] or not L:
            return []
        cells, seen, feats = L[next((b for b in LAKE_BANDS if b >= z), LAKE_BANDS[-1])], set(), []
        for cx in range(max(box[0], 0) // ROAD_CELL, min(box[2], GRID - 1) // ROAD_CELL + 1):
            for cy in range(max(box[1], 0) // ROAD_CELL, min(box[3], GRID - 1) // ROAD_CELL + 1):
                for lake in cells.get((cx, cy), ()):
                    if id(lake) in seen or lake[5] > z or not _hits(lake, box):
                        continue
                    seen.add(id(lake))
                    rings = []
                    for i, cs in enumerate(lake[4]):
                        ring = _clip_ring([((cs[j] - x0) * k, (cs[j + 1] - y0) * k) for j in range(0, len(cs), 2)], -BUFFER, EXTENT + BUFFER)
                        if ring:
                            rings.append(ring)
                        elif i == 0:
                            break                               # the lake is out of the tile, and so are its holes
                    if rings:
                        feats.append(("polygon", rings, {}))
        return feats

    def _town_points(self, z: int, own, k: float) -> list:
        least = min((pop for _, pop, fz in TIERS if fz <= z), default=None)
        if least is None:
            return []
        T = self.towns()
        if least >= TOWN_KEEP:
            rows = T["keep"]
        else:
            rows = [r for cc, b in T["box"].items() if _hits(b, own) for r in self._all_towns(cc)]
        out = []
        for tx, ty, n, pop in rows:
            if pop >= least and own[0] <= tx < own[2] and own[1] <= ty < own[3]:
                tier = next(t for t, p, _ in TIERS if pop >= p)
                out.append((pop, ("point", [[round((tx - own[0]) * k), round((ty - own[1]) * k)]], {"n": n, "t": tier})))
        out.sort(key=lambda t: -t[0])                           # the biggest first: they win where labels collide
        return [f for _, f in out]


_ATLASES: dict[tuple, Atlas] = {}
_LOCK = threading.Lock()


def _tag(home: Path) -> str | None:
    parts = []
    for f in (home / "boundaries" / "index.json.gz", home / "settlements" / "index.json.gz"):
        try:
            st = f.stat()
            parts.append(f"{f.parent.name}|{st.st_size}|{st.st_mtime_ns}")
        except OSError:
            parts.append("")
    if not any(parts):
        return None
    return hashlib.blake2b(f"{'|'.join(parts)}|{FORM}".encode(), digest_size=8).hexdigest()


def of(store) -> Atlas | None:
    """The tiles of this register (register.Store) as its files are now; None when it holds no regions nor towns.
    A new tag clears the cuts and tiles of the old one."""
    home = Path(store.home)
    tag = _tag(home)
    if tag is None:
        return None
    with _LOCK:
        a = _ATLASES.get((home, tag))
        if a is None:
            for old in (home / "cache").glob("atlas-*") if (home / "cache").is_dir() else ():
                if old.name != f"atlas-{tag}":
                    shutil.rmtree(old, ignore_errors=True)
            a = _ATLASES[(home, tag)] = Atlas(home, tag)
            for cutter in (a.roads, a.lakes, a.rivers):                # the roads, lakes and rivers are cut or read now, not on the first tile
                threading.Thread(target=cutter, daemon=True).start()
    return a


def tile(store, z: int, x: int, y: int) -> bytes:
    """The tile at z/x/y, gzipped MVT; b"" when nothing is there (off the zooms, or no data)."""
    if not (MINZ <= z <= MAXZ and 0 <= x < 1 << z and 0 <= y < 1 << z):
        return b""
    a = of(store)
    return a.tile(z, x, y) if a else b""


def warm(store, say=print) -> int:
    """Cut every country's parts and the towns now, so no first view waits on them (`register install` calls it after
    packing boundaries or settlements); -> how many countries were cut."""
    a = of(store)
    if a is None:
        return 0
    a.towns()
    a.roads()
    a.lakes()
    a.rivers()
    done = 0
    for i, iso3 in enumerate(sorted(a.boxes())):
        for p in PARTS:
            a.part(iso3, p)
        done += 1
        if i % 25 == 0:
            say(f"  the Atlas's tiles: {i}/{len(a.boxes())} countries cut")
    return done
