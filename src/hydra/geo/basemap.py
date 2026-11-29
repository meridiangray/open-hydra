"""basemap.py — the Atlas's optional online basemaps: Protomaps vector tiles and satellite imagery, kept on this machine;
and the label glyphs.

The Atlas draws its own basemap from the register (hydra/geo/atlas.py); the person picks another in the Layers tab
(Streets: Protomaps; Satellite: IMAGERY; Hybrid: both, roads and labels over the imagery), and nothing here is fetched
until then. The labels' glyphs (Noto Sans, a few ranges) ship with hydra
(geo/glyphs/): `glyph` reads them, and `Store.asset` serves them before any it keeps or fetches.

One store per machine (not per archive: every archive draws the same world), under
`%LOCALAPPDATA%\\Hydra\\basemap` on Windows, `$XDG_CACHE_HOME/hydra/basemap` (else ~/.cache) elsewhere,
or `$HYDRA_BASEMAP_DIR`:

    basemap.json                  what this machine draws from: the build, whether it may go online, and Local
                                  Geocaching (`keep`: on unless off; `cache_cap`: bytes, kept tiles beyond it are pruned)
    planet/<build>.pmtiles        a full offline install, when one is made (about 140 GB)
    tiles/<z>/<x>/<y>.mvt.gz      every tile fetched, kept as fetched (cache as you go, and region installs)
    imagery/<z>/<x>/<y>.jpg       every imagery tile fetched, kept as fetched
    pmtiles/<build>/              the remote build's header and directories, fetched once
    assets/fonts/…, assets/sprites/…   the style's glyphs and icons, kept as fetched

A tile is looked up in order: the installed planet, the kept tiles, then (when `online`) the remote
build by HTTP range requests, kept as it arrives. The remote is a Protomaps daily build
(build.protomaps.com, listed in build-metadata.protomaps.dev/builds.json); daily builds are kept there
for a while only, so the build is pinned here and moved on when it is gone. Requests carry hydra's
generic User-Agent and the tile address, nothing about an archive.

    Store(home=None)                  the machine's store
    Store.tile(z, x, y)               -> uncompressed MVT bytes, or None (no tile there, or offline and not kept)
    Store.imagery(z, x, y)            -> JPEG bytes of a satellite tile, or None (none there, or offline and not kept)
    Store.asset(path)                 -> (bytes, content type) of a font range or sprite file, or None
    Store.status()                    -> what is installed and kept, and its size
    Store.install_region(boxes, max_zoom, say)   keep every tile of these boxes (and the world to z6)
    Store.install_planet(say)         download the whole build (resumable; checked against its md5)
    Store.install_assets(say)         keep every font range and sprite the style uses
    Store.prune(max_bytes)            drop the oldest kept tiles and imagery beyond a size
    Store.configure(keep, cap_bytes)  Local Geocaching's setting; Store.clear() empties tiles/ and imagery/ only
    Store.cached()                    the outline of what is kept, per zoom band (the Atlas's Cached layer)
    tiles_for(box, z0, z1)            the tiles covering [west, south, east, north] at zooms z0..z1
    glyph(fontstack, rng)             -> a packaged glyph range ("0-255"), or b"" (a valid empty range) when not packaged
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import math
import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hydra.geo import pmtiles
from hydra.archive.safepath import safe_join

BUILDS = "https://build-metadata.protomaps.dev/builds.json"
REMOTE = "https://build.protomaps.com/{key}"
ASSETS = "https://protomaps.github.io/basemaps-assets/{path}"
FONTS = ("Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic")
SPRITES = ("light", "dark", "white", "grayscale", "black")
SCHEMA_MAJOR = "4"                       # the tile schema @protomaps/basemaps 5.x draws (builds' "version")
WORLD_ZOOM = 6                           # a region install also keeps the whole world to this zoom
CACHE_CAP = 4 * 1024 ** 3                # kept tiles and imagery beyond this are pruned, oldest first (4 GB; conf `cache_cap`)
KEEP_BANDS = ((8, 11), (12, 15))         # the Cached layer's zoom bands: the outline of the kept tiles of each
UA = pmtiles.UA
GLYPHS = Path(__file__).parent / "glyphs"       # Noto Sans ranges shipped with hydra (LICENSE-noto.md)
ATTRIBUTION = ("<a href='https://protomaps.com' target=_blank rel=noopener>Protomaps</a> © "
               "<a href='https://www.openstreetmap.org/copyright' target=_blank rel=noopener>OpenStreetMap</a>")


# The satellite imagery, one row: swapping the provider is changing this (url: {z}/{x}/{y} slippy-map tiles, JPEG).
# EOX Sentinel-2 cloudless, the 2016 layer: CC BY 4.0 (the later years are CC BY-NC-SA 4.0). Sentinel-2 is 10 m a pixel, so
# zoom 14 (8.6 m a pixel at 25 degrees north) is as sharp as it gets: the map stretches that tile beyond.
IMAGERY = {
    "name": "EOX Sentinel-2 cloudless 2016",
    "url": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg",
    "maxzoom": 14,
    "attribution": ("<a href='https://cloudless.eox.at' target=_blank rel=noopener>EOxCloudless</a> by EOX IT Services GmbH "
                    "(Contains modified Copernicus Sentinel data 2016), "
                    "<a href='https://creativecommons.org/licenses/by/4.0/' target=_blank rel=noopener>CC BY 4.0</a>"),
}


class BasemapError(RuntimeError):
    pass


def default_home() -> Path:
    if os.environ.get("HYDRA_BASEMAP_DIR"):
        return Path(os.environ["HYDRA_BASEMAP_DIR"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Hydra" / "basemap"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "hydra" / "basemap"


def _packaged_glyph(font: str, rng: str) -> Path | None:
    if not (rng.endswith(".pbf") and rng[:-4].replace("-", "").isdigit()) or "/" in font or "\\" in font or font.startswith("."):
        return None
    f = GLYPHS / font / rng
    return f if f.is_file() else None


def glyph(fontstack: str, rng: str) -> bytes:
    """A glyph range ("0-255.pbf") of the first font of a stack ("Noto Sans Regular,…") shipped with hydra; b"" (an
    empty range: the label draws without those letters, and nothing is asked of the network) when it is not shipped."""
    f = _packaged_glyph(fontstack.split(",")[0].strip(), rng)
    return f.read_bytes() if f else b""


def tiles_for(box, z0: int, z1: int):
    """Every (z, x, y) covering box [west, south, east, north] at zooms z0..z1 (Web Mercator)."""
    w, s, e, n = box
    s, n = max(s, -85.0511), min(n, 85.0511)
    for z in range(z0, z1 + 1):
        k = 1 << z

        def tx(lon):
            return min(k - 1, max(0, int((lon + 180) / 360 * k)))

        def ty(lat):
            r = math.radians(lat)
            return min(k - 1, max(0, int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * k)))
        for x in range(tx(w), tx(e) + 1):
            for y in range(ty(n), ty(s) + 1):
                yield z, x, y


def _outline(cells: set, z: int) -> list:
    """The outline of a set of (x, y) tiles at zoom z as closed rings of [lon, lat] (collinear points dropped)."""
    k = 1 << z

    def pt(x, y):
        return [round(x / k * 360 - 180, 5), round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / k)))), 5)]
    nxt: dict = {}
    for x, y in cells:                                 # each side with no kept tile beyond it, walked clockwise (y grows south)
        if (x, y - 1) not in cells:
            nxt.setdefault((x, y), []).append((x + 1, y))
        if (x + 1, y) not in cells:
            nxt.setdefault((x + 1, y), []).append((x + 1, y + 1))
        if (x, y + 1) not in cells:
            nxt.setdefault((x + 1, y + 1), []).append((x, y + 1))
        if (x - 1, y) not in cells:
            nxt.setdefault((x, y + 1), []).append((x, y))
    rings = []
    while nxt:
        start = cur = next(iter(nxt))
        ring = [start]
        while True:
            to = nxt[cur].pop()
            if not nxt[cur]:
                del nxt[cur]
            ring.append(to)
            cur = to
            if cur == start or cur not in nxt:
                break
        if ring[-1] == ring[0]:                        # a closed ring: drop the points on a straight side, the start too
            cyc = ring[:-1]
            n = len(cyc)
            cyc = [b for i, b in enumerate(cyc)
                   if (b[0] - cyc[i - 1][0]) * (cyc[(i + 1) % n][1] - b[1]) != (b[1] - cyc[i - 1][1]) * (cyc[(i + 1) % n][0] - b[0])]
            ring = cyc + cyc[:1]
        rings.append([pt(*p) for p in ring])
    return rings


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class Store:
    def __init__(self, home: str | Path | None = None):
        self.home = Path(home) if home else default_home()
        self._lock = threading.Lock()
        self._remote = None
        self._local = None
        self._fetching = threading.Semaphore(6)       # at most this many requests to the remote at once
        self._new = 0
        self._failed_until = 0.0                      # after a network failure, stay offline a little while

    # ---- settings ------------------------------------------------------------------------------
    @property
    def conf_file(self) -> Path:
        return self.home / "basemap.json"

    def conf(self) -> dict:
        try:
            c = json.loads(self.conf_file.read_text(encoding="utf-8"))
            return c if isinstance(c, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_conf(self, **changes) -> dict:
        c = {**self.conf(), **changes}
        self.home.mkdir(parents=True, exist_ok=True)
        tmp = self.conf_file.with_suffix(".part")
        tmp.write_text(json.dumps(c, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.conf_file)
        return c

    def online(self) -> bool:
        return self.conf().get("online", True) and time.time() >= self._failed_until

    # ---- the remote build ------------------------------------------------------------------------
    def latest_build(self) -> dict:
        """The newest daily build in the tile schema this hydra draws."""
        builds = json.loads(_get(BUILDS))
        fit = [b for b in builds if str(b.get("version", "")).split(".")[0] == SCHEMA_MAJOR and b.get("key")]
        if not fit:
            raise BasemapError(f"no Protomaps build in tile schema {SCHEMA_MAJOR} is listed at {BUILDS}")
        return max(fit, key=lambda b: b["key"])

    def build(self, refresh: bool = False) -> dict:
        c = self.conf()
        if c.get("build") and not refresh:
            return c["build"]
        b = self.latest_build()
        keep = {k: b[k] for k in ("key", "size", "md5sum", "version", "uploaded") if k in b}
        old = c.get("build") or {}
        if str(old.get("version", "")).split(".")[0] not in ("", SCHEMA_MAJOR):
            shutil.rmtree(self.home / "tiles", ignore_errors=True)      # another schema: its tiles would not draw
        self.save_conf(build=keep)
        return keep

    def remote(self) -> pmtiles.Reader:
        with self._lock:
            if self._remote is None:
                b = self.build()
                try:
                    self._remote = pmtiles.Reader(REMOTE.format(key=b["key"]), cache_dir=self.home / "pmtiles" / b["key"])
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
                    b = self.build(refresh=True)                       # that daily build is gone: the newest one
                    self._remote = pmtiles.Reader(REMOTE.format(key=b["key"]), cache_dir=self.home / "pmtiles" / b["key"])
            return self._remote

    def local(self) -> pmtiles.Reader | None:
        """The installed planet, when there is one."""
        with self._lock:
            if self._local is None:
                planets = sorted((self.home / "planet").glob("*.pmtiles"))
                if planets:
                    self._local = pmtiles.Reader(planets[-1])
            return self._local

    # ---- tiles ---------------------------------------------------------------------------------------
    def _kept(self, z, x, y) -> Path:
        return self.home / "tiles" / str(z) / str(x) / f"{y}.mvt.gz"

    def tile(self, z: int, x: int, y: int, fetch: bool = True) -> bytes | None:
        """The tile's uncompressed MVT, or None: no data there (the sea between coasts, off the planet's
        zooms), or not kept and offline."""
        raw = self.raw_tile(z, x, y, fetch)
        if not raw:
            return None
        return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw

    def imagery(self, z: int, x: int, y: int, fetch: bool = True) -> bytes | None:
        """A satellite tile's JPEG, kept as fetched: from the kept ones, else (when online) from IMAGERY's host."""
        if not (0 <= z <= IMAGERY["maxzoom"] and 0 <= x < 1 << z and 0 <= y < 1 << z):
            return None
        f = self.home / "imagery" / str(z) / str(x) / f"{y}.jpg"
        if f.is_file():
            return f.read_bytes()
        if not fetch or not self.online():
            return None
        try:
            with self._fetching:
                raw = _get(IMAGERY["url"].format(z=z, x=x, y=y))
        except urllib.error.HTTPError:
            return None
        except (OSError, urllib.error.URLError):
            self._failed_until = time.time() + 30
            return None
        self._keep(f, raw)
        return raw

    def raw_tile(self, z: int, x: int, y: int, fetch: bool = True) -> bytes | None:
        if not (0 <= z <= 15 and 0 <= x < 1 << z and 0 <= y < 1 << z):
            return None
        planet = self.local()
        if planet:
            return planet.tile(z, x, y)
        f = self._kept(z, x, y)
        if f.is_file():
            return f.read_bytes()
        if not fetch or not self.online():
            return None
        try:
            with self._fetching:
                raw = self.remote().tile(z, x, y)
        except (OSError, urllib.error.URLError, pmtiles.PMTilesError):
            self._failed_until = time.time() + 30      # offline: do not wait on every tile
            return None
        self._keep(f, raw or b"")
        return raw

    def keeping(self) -> bool:
        """Local Geocaching (conf `keep`, on unless set off): whether tiles fetched while viewing are kept."""
        return bool(self.conf().get("keep", True))

    def _keep(self, f: Path, raw: bytes, always: bool = False) -> None:
        if not always and not self.keeping():          # Local Geocaching off: the tile is shown, not kept (an install asks for `always`)
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + f".{threading.get_ident()}.part")
        tmp.write_bytes(raw)                           # an empty file: the archive has no tile there
        tmp.replace(f)
        self._new += 1
        if self._new % 500 == 0:
            threading.Thread(target=self.prune, args=(self.conf().get("cache_cap", CACHE_CAP),), daemon=True).start()

    def _kept_files(self):
        """Every kept vector and imagery tile: (path, stat)."""
        for d, ext in (("tiles", ".mvt.gz"), ("imagery", ".jpg")):
            for p in (self.home / d).rglob("*" + ext):
                try:
                    yield p, p.stat()
                except OSError:
                    pass

    def configure(self, keep: bool | None = None, cap_bytes: int | None = None) -> dict:
        """Local Geocaching's setting: on/off and the size cap (kept tiles and imagery beyond it are pruned, oldest first)."""
        if keep is not None:
            self.save_conf(keep=bool(keep))
        if cap_bytes is not None:
            if cap_bytes < 0:
                raise BasemapError("the cap is a size, not below zero")
            self.save_conf(cache_cap=int(cap_bytes))
            self.prune(int(cap_bytes))
        return self.status()

    def cached(self) -> dict:
        """Where data is kept on this machine, per zoom band: the outline of the kept tiles (a band's tiles taken at its
        coarsest zoom), a FeatureCollection of MultiLineStrings in lon/lat. An empty file (no data there) is not data."""
        have: dict[int, set] = {}
        for p, st in self._kept_files():
            try:
                z, x = int(p.parent.parent.name), int(p.parent.name)
                y = int(p.name.split(".")[0])
            except ValueError:
                continue
            if st.st_size:
                have.setdefault(z, set()).add((x, y))
        feats = []
        for z0, z1 in KEEP_BANDS:
            cells = {(x >> (z - z0), y >> (z - z0)) for z in range(z0, z1 + 1) for x, y in have.get(z, ())}
            if cells:
                feats.append({"type": "Feature", "properties": {"z": z0, "to": z1, "n": len(cells)},
                              "geometry": {"type": "MultiLineString", "coordinates": _outline(cells, z0)}})
        return {"type": "FeatureCollection", "features": feats}

    def prune(self, max_bytes: int) -> int:
        """Drop the oldest kept tiles and imagery (by last use) until they fit in max_bytes; -> how many were dropped."""
        files = [(st, p) for p, st in self._kept_files()]
        total = sum(s.st_size for s, _ in files)
        dropped = 0
        for st, p in sorted(files, key=lambda x: max(x[0].st_atime, x[0].st_mtime)):
            if total <= max_bytes:
                break
            try:
                p.unlink()
                total -= st.st_size
                dropped += 1
            except OSError:
                pass
        return dropped

    # ---- fonts and sprites --------------------------------------------------------------------------
    def asset(self, path: str, fetch: bool = True) -> tuple[bytes, str] | None:
        parts = [p for p in path.split("/") if p]
        if not parts or parts[0] not in ("fonts", "sprites") or any(p in (".", "..") for p in parts):
            return None
        f = safe_join(self.home / "assets", "/".join(parts))
        if f is None:
            return None
        ctype = "application/x-protobuf" if path.endswith(".pbf") else "image/png" if path.endswith(".png") \
            else "application/json"
        shipped = _packaged_glyph(parts[1], parts[2]) if parts[0] == "fonts" and len(parts) == 3 else None
        if shipped:
            return shipped.read_bytes(), ctype
        if f.is_file():
            return f.read_bytes(), ctype
        if f.with_name(f.name + ".none").is_file() or not fetch or not self.online():
            return None
        try:
            with self._fetching:
                b = _get(ASSETS.format(path=urllib.parse.quote("/".join(parts))))
        except urllib.error.HTTPError as e:
            if e.code == 404:                          # a font range Noto has no glyphs in: remember, ask no more
                f.parent.mkdir(parents=True, exist_ok=True)
                f.with_name(f.name + ".none").write_bytes(b"")
            return None
        except (OSError, urllib.error.URLError):
            self._failed_until = time.time() + 30
            return None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b)
        return b, ctype

    def install_assets(self, say=print) -> int:
        paths = [f"fonts/{font}/{r * 256}-{r * 256 + 255}.pbf" for font in FONTS for r in range(256)]
        paths += [f"sprites/v4/{s}{x}{ext}" for s in SPRITES for x in ("", "@2x") for ext in (".json", ".png")]
        got = 0
        with ThreadPoolExecutor(4) as pool:
            for i, hit in enumerate(pool.map(lambda p: self.asset(p), paths)):
                got += 1 if hit else 0
                if i % 128 == 0:
                    say(f"  fonts and sprites: {i}/{len(paths)}")
        return got

    # ---- installs ---------------------------------------------------------------------------------------
    def install_region(self, boxes, max_zoom: int = 15, say=print, world: bool = True) -> dict:
        """Keep every tile over each box [w, s, e, n] up to max_zoom, and (world) the whole world to z6."""
        want = set()
        if world:
            want.update(tiles_for([-180, -85, 180, 85], 0, WORLD_ZOOM))
        for box in boxes:
            want.update(tiles_for(box, 0, max_zoom))
        todo = sorted(t for t in want if not self._kept(*t).is_file())
        say(f"{len(want)} tiles, {len(want) - len(todo)} already kept, fetching {len(todo)}")
        if self.local():
            return {"tiles": len(want), "fetched": 0, "note": "a planet is installed: every tile is already here"}
        if todo and not self.conf().get("online", True):
            raise BasemapError("this machine's basemap is set offline: `hydra-ctl geo basemap online on` first")
        done = failed = 0
        size = 0

        def one(t):
            try:
                with self._fetching:
                    raw = self.remote().tile(*t)
            except (OSError, urllib.error.URLError, pmtiles.PMTilesError):
                return None
            self._keep(self._kept(*t), raw or b"", always=True)
            return len(raw or b"")
        with ThreadPoolExecutor(6) as pool:
            for i, n in enumerate(pool.map(one, todo)):
                if n is None:
                    failed += 1
                else:
                    done += 1
                    size += n
                if i % 250 == 0 and i:
                    say(f"  {i}/{len(todo)} tiles, {size / 1024 ** 2:.1f} MB")
        return {"tiles": len(want), "fetched": done, "failed": failed, "mb": round(size / 1024 ** 2, 1)}

    def install_planet(self, say=print, build: dict | None = None) -> Path:
        """Download the whole build into planet/, resuming a part file, checked against its md5."""
        b = build or self.build(refresh=True)
        dest = self.home / "planet" / b["key"]
        part = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file():
            return dest
        need = int(b.get("size") or 0)
        have = part.stat().st_size if part.is_file() else 0
        free = shutil.disk_usage(dest.parent).free
        if need and need - have > free:
            raise BasemapError(f"the planet is {need / 1024 ** 3:.1f} GB; {free / 1024 ** 3:.1f} GB is free at {dest.parent}")
        url = REMOTE.format(key=b["key"])
        md5 = hashlib.md5()
        if have:                                       # resume: the md5 must cover what is already there
            with open(part, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 24), b""):
                    md5.update(chunk)
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Range": f"bytes={have}-"} if have else {})})
        t0, last = time.time(), 0.0
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab") as out:
            if have and r.status != 206:
                raise BasemapError("the server would not resume the download; delete the .part file to start again")
            got = have
            for chunk in iter(lambda: r.read(1 << 22), b""):
                out.write(chunk)
                md5.update(chunk)
                got += len(chunk)
                if time.time() - last > 5:
                    last = time.time()
                    rate = (got - have) / max(1e-6, last - t0)
                    say(f"  {got / 1024 ** 3:.2f} of {need / 1024 ** 3:.1f} GB, {rate / 1024 ** 2:.1f} MB/s")
        if need and got != need:
            raise BasemapError(f"downloaded {got} bytes of {need}; run it again to resume")
        if b.get("md5sum") and base64.b64encode(md5.digest()).decode() != b["md5sum"]:
            raise BasemapError("the download does not match the build's md5; delete the .part file and start again")
        part.replace(dest)
        with self._lock:
            self._local = None
        return dest

    def remove_planet(self) -> list[str]:
        with self._lock:                               # the open file first: Windows will not delete it otherwise
            if self._local is not None:
                self._local.close()
            self._local = None
        gone = [p.name for p in (self.home / "planet").glob("*.pmtiles*")] if (self.home / "planet").is_dir() else []
        try:
            shutil.rmtree(self.home / "planet")
        except FileNotFoundError:
            pass
        except OSError as e:
            raise BasemapError(f"could not remove the planet ({e}); is another hydra drawing from it?") from None
        return gone

    def clear(self) -> int:
        """Empty the kept tiles and imagery (never the planet or the fonts and sprites); -> how many files went."""
        n = sum(1 for _ in self._kept_files())
        shutil.rmtree(self.home / "tiles", ignore_errors=True)
        shutil.rmtree(self.home / "imagery", ignore_errors=True)
        return n

    def status(self) -> dict:
        def size(d: Path) -> tuple[int, int]:
            n = b = 0
            if d.is_dir():
                for p in d.rglob("*"):
                    if p.is_file():
                        n += 1
                        b += p.stat().st_size
            return n, b
        tn, tb = size(self.home / "tiles")
        im, ib = size(self.home / "imagery")
        an, ab = size(self.home / "assets")
        planets = sorted((self.home / "planet").glob("*.pmtiles")) if (self.home / "planet").is_dir() else []
        part = sorted((self.home / "planet").glob("*.part")) if (self.home / "planet").is_dir() else []
        c = self.conf()
        return {"home": str(self.home), "online": c.get("online", True), "build": c.get("build"),
                "planet": [{"file": p.name, "gb": round(p.stat().st_size / 1024 ** 3, 2)} for p in planets],
                "planet_partial": [{"file": p.name, "gb": round(p.stat().st_size / 1024 ** 3, 2)} for p in part],
                "tiles_kept": tn, "tiles_mb": round(tb / 1024 ** 2, 1), "cache_cap_gb": round(c.get("cache_cap", CACHE_CAP) / 1024 ** 3, 1),
                "keep": bool(c.get("keep", True)), "cache_cap": int(c.get("cache_cap", CACHE_CAP)),     # Local Geocaching: on/off, the cap in bytes,
                "imagery_kept": im, "imagery_mb": round(ib / 1024 ** 2, 1), "kept_bytes": tb + ib,      # and the size kept (tiles + imagery)
                "assets_kept": an, "assets_mb": round(ab / 1024 ** 2, 1)}


_STORE: Store | None = None


def store() -> Store:
    """The machine's store, one per process (the wiki server shares it across requests)."""
    global _STORE
    if _STORE is None or _STORE.home != default_home():
        _STORE = Store()
    return _STORE
