r"""register.py — boundaries and settlements kept on this machine, so places are resolved without asking anyone.

One store per machine, beside the basemap: `%LOCALAPPDATA%\Hydra\register` on Windows,
`$XDG_CACHE_HOME/hydra/register` (else ~/.cache) elsewhere, or `$HYDRA_REGISTER_DIR`. Its layers
(hydra/geo/registerdata.py says what each is, where it comes from and its licence):

    adm0.json.gz      countries, Natural Earth 1:10m map units (public domain); also packed in the wheel; the map's
                      outlines, and the one source of what `iso3166:XX` is: the country itself, never a sovereign
                      plus its dependencies (those are places of their own, with a `parent`; disputed areas carry
                      `disputed: true`). geoBoundaries is used for regions and districts only
    admin1, cities, places, transport     the other critical layers (regions, towns of 15,000+, populated places,
                      airports and ports); `registerdata.LAYERS` marks them `critical`
    boundaries/       countries, regions and districts, geoBoundaries CGAZ, one file per country (registerpack.py)
    settlements/      towns of 1,000 people or more, GeoNames, one file per country
    raw/              the downloads those are packed from

A question about a point loads only the country it falls in. Nothing here touches the network except
`install`, and no archive's names ever leave the machine.

    Store(home=None)
    Store.status()                  -> each layer: installed, packed with hydra, size, source and licence
    Store.install(layer, say)       download, check and pack a layer into the store
    Store.remove(layer)             drop a layer (and its downloads) from the store (a packed copy stays)
    Store.entry(key)                -> the place with this key (iso3166:SA-01, geoboundaries:…, geonames:108410)
    Store.shape(key, metres=None)   -> its outline (a town: its point), simplified to within `metres` when given
    Store.contains(point)           -> the places holding [lon, lat], coarsest first: country, region, district,
                                       then the town whose reach covers it (five at most). A point just off a
                                       coarse coast gets the nearest country within 25 km, with its "km"
    Store.match(name, scope=None, level=None)
                                    -> at most three candidates [{key, name, level, score, …}], best first. A level
                                       finer than a country is searched only inside `scope`, a key of a country,
                                       region or district (the archive's own Place keys)
    Store.display(layer, metres)    -> gzipped GeoJSON of a whole layer, simplified, for the map ({k: key, cc: iso,
                                       d: 1 when disputed})
"""
from __future__ import annotations

import difflib
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

from hydra.geo import registerdata, shapes

LEVELS = ("adm0", "adm1", "adm2", "settlement")      # coarsest first
ORDER = {lv: i for i, lv in enumerate(LEVELS)}
MAX_CHAIN = 5
MAX_MATCHES = 3
MIN_SCORE = 0.8
NEAR_KM = 25.0                           # a point just off a coast the layer draws coarsely: the nearest place, with its km
REFERENCE_ZOOM = {"adm1": 4, "adm2": 6, "settlement": 7}      # the Atlas asks for a fine level only from here, so a request stays small
REFERENCE_COUNTRIES = 6                  # and for no more countries than this at a time
REFERENCE_LIMIT = 1500
SHARDS = 24                              # country files kept loaded at once


class RegisterError(RuntimeError):
    pass


def default_home() -> Path:
    if os.environ.get("HYDRA_REGISTER_DIR"):
        return Path(os.environ["HYDRA_REGISTER_DIR"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Hydra" / "register"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "hydra" / "register"


def norm_key(key: str) -> str:
    """iso3166:sa-01 -> iso3166:SA-01; wikidata:q851 -> wikidata:Q851."""
    ns, _, v = str(key).strip().partition(":")
    ns = ns.lower()
    return f"{ns}:{v.upper()}" if ns in ("iso3166", "wikidata") else f"{ns}:{v}"


# CGAZ ADM0 units have no shapeID, so a country with no ISO code of its own in Natural Earth (Kosovo) was packed
# under the key "geoboundaries:None", and every such key then pointed at one unit. Kosovo is XK (user-assigned).
UNIDENTIFIED = {"XKX": "iso3166:XK"}


def _fix_keys(iso3: str, key: str, keys: list) -> tuple[str, list]:
    """A packed unit's (key, keys) with the ":None" ids dropped and an unidentified country given its code."""
    keys = [k for k in keys if not k.endswith(":None")]
    if key.endswith(":None"):
        key = UNIDENTIFIED.get(iso3) or (keys[0] if keys else key)
    if key not in keys and not key.endswith(":None"):
        keys.insert(0, key)
    return key, keys


_NONWORD = re.compile(r"[\W_]+")


@lru_cache(maxsize=1 << 17)                          # a match scores every name of a layer: the same few thousand, again and again
def _norm_name(text: str) -> str:
    if text.isascii():                               # most names: NFKD leaves ASCII as it is and it has no combining marks
        t = text.lower()
    else:
        t = unicodedata.normalize("NFKD", text).casefold()
        t = "".join(c for c in t if not unicodedata.combining(c))
    t = _NONWORD.sub(" ", t).strip()
    return t[4:] if t.startswith("the ") else t


def norm_name(text: str) -> str:
    return _norm_name(str(text))


def town_reach_km(population: int) -> float:
    """How far from its centre a town of this size is taken to reach (an estimate: towns are drawn as points)."""
    return 1.5 + 0.007 * math.sqrt(max(0, population or 0))


def _names(name: str, alt) -> dict[str, float]:
    out = {}
    for a in alt or ():
        n = norm_name(a)
        if n:
            out[n] = 0.95
    n = norm_name(name)
    if n:
        out[n] = 1.0
    return out


@lru_cache(maxsize=1 << 15)
def _words(text: str) -> frozenset:
    return frozenset(text.split())


def _score(q: str, code: str, names: dict, codes=()) -> float:
    score = names.get(q, 0.0)
    if not score and len(code) in (2, 3) and code in codes:
        score = 0.9
    if not score:
        qs = _words(q)
        if any(qs <= _words(n) for n in names):
            score = 0.85
    if not score:
        best, lq = 0.0, len(q)
        for n in names:
            ln = len(n)                              # real_quick_ratio, without building a matcher: most names fail on length alone
            if not ln or 2.0 * min(lq, ln) / (lq + ln) * 0.9 < MIN_SCORE:
                continue
            m = difflib.SequenceMatcher(None, q, n)
            if m.quick_ratio() * 0.9 >= MIN_SCORE:
                best = max(best, m.ratio())
        score = 0.9 * best
    return score


class Layer:
    """A whole layer in one file (adm0, admin1, cities, places, transport)."""
    def __init__(self, name: str, doc: dict, path: Path, packaged: bool):
        from hydra.geo import crs
        doc, _ = crs.to_lonlat(doc)                        # a layer written in another projection, drawn where it belongs
        self.name, self.path, self.packaged = name, path, packaged
        self.meta = {k: v for k, v in doc.items() if k not in ("type", "features")}
        self.entries = []
        self.by_key = {}
        for f in doc.get("features") or ():
            p, g = f["properties"], f["geometry"]
            e = {"p": p, "g": g, "box": shapes.bbox(g), "names": _names(p["name"], p.get("alt"))}
            self.entries.append(e)
            for k in p.get("keys") or [p["key"]]:
                self.by_key[norm_key(k)] = e


def _brief(p: dict, **more) -> dict:
    out = {"key": p["key"], "keys": [k for k in (p.get("keys") or [p["key"]]) if not k.endswith(":None")], "name": p["name"], "level": p["level"],
           "placeType": p.get("placeType")}
    if p.get("adminLevel"):
        out["adminLevel"] = p["adminLevel"]
    if p.get("within"):
        out["within"] = p["within"]
    for k in ("at", "parent", "claimedBy"):                 # a place's label point (where a pin goes), its sovereign
        if p.get(k):
            out[k] = p[k]
    if p.get("disputed"):
        out["disputed"] = True
    return {**out, **more}


class _Unit(dict):
    """A boundary unit of a country's shard; its `box` is measured the first time it is asked for (a shard holds
    thousands, and finding one by key needs none of them: measuring all cost seconds per country)."""
    def __missing__(self, k):
        if k != "box":
            raise KeyError(k)
        b = self["box"] = shapes.bbox(self["g"])
        return b


class Store:
    def __init__(self, home: str | Path | None = None, packaged: str | Path | None = None):
        self.home = Path(home) if home else default_home()
        self.packaged = Path(packaged) if packaged else registerdata.PACKAGED
        self._lock = threading.Lock()
        self._layers: dict[str, tuple] = {}
        self._display: dict[tuple, bytes] = {}
        self._shards: dict[tuple, dict] = {}

    # ---- the files ---------------------------------------------------------------------------------
    def _where(self, layer: str) -> tuple[Path, bool] | None:
        f = registerdata.LAYERS[layer]["file"]
        if (self.home / f).is_file():
            return self.home / f, False
        if (self.packaged / f).is_file():
            return self.packaged / f, True
        return None

    def layer(self, layer: str) -> Layer | None:
        """A one-file layer (adm0), or None when it is not here."""
        if layer not in registerdata.LAYERS or "file" not in registerdata.LAYERS[layer]:
            raise RegisterError(f"no one-file register layer {layer!r}")
        where = self._where(layer)
        if not where:
            return None
        stamp = (where[0], where[0].stat().st_mtime_ns)
        with self._lock:
            got = self._layers.get(layer)
            if not got or got[0] != stamp:
                doc = json.loads(gzip.decompress(where[0].read_bytes()))
                got = self._layers[layer] = (stamp, Layer(layer, doc, *where))
            return got[1]

    def _load(self, f: Path):
        """A packed file, kept while it is unchanged; the least recently used beyond SHARDS are dropped."""
        if not f.is_file():
            return None
        k = (str(f), f.stat().st_mtime_ns)
        with self._lock:
            got = self._shards.pop(k, None)
            if got is None:
                got = json.loads(gzip.decompress(f.read_bytes()))
            self._shards[k] = got
            while len(self._shards) > SHARDS:
                self._shards.pop(next(iter(self._shards)))
            return got

    def _bindex(self) -> dict | None:
        doc = self._load(self.home / "boundaries" / "index.json.gz")
        if doc is None:
            return None
        if "by_key" not in doc:
            for u in doc["units"]:
                u[0], u[1] = _fix_keys(u[2], u[0], u[1])
            doc["by_key"] = {norm_key(k): u for u in doc["units"] for k in u[1]}
            doc["iso3"] = {u[0].split(":", 1)[1]: u[2] for u in doc["units"]           # iso3166:SA -> the shard SAU
                           if u[3] == "adm0" and re.fullmatch(r"iso3166:[A-Z]{2}", u[0])}
        return doc

    def _country(self, iso3: str) -> dict | None:
        doc = self._load(self.home / "boundaries" / f"{iso3}.json.gz")
        if doc is not None and "by_key" not in doc:
            feats = doc["features"] = [_Unit(x) for x in doc["features"]]
            for x in feats:
                x["key"], x["keys"] = _fix_keys(doc.get("iso3", ""), x["key"], x["keys"])
                x["level"] = x["lv"]
            doc["by_key"] = {norm_key(k): x for x in feats for k in x["keys"]}
        return doc

    def _towns(self, cc: str) -> dict | None:
        doc = self._load(self.home / "settlements" / f"{cc.upper()}.json.gz")
        if doc is not None and "by_id" not in doc:
            doc["by_id"] = {r[0]: r for r in doc["rows"]}
        return doc

    def _town(self, r: list, cc: str) -> dict:
        return {"key": f"geonames:{r[0]}", "keys": [f"geonames:{r[0]}"], "name": r[1], "level": "settlement",
                "placeType": "city" if r[5] in ("PPLC", "PPLA", "PPLA2") or r[6] >= 100000 else "town",
                "population": r[6], "featureCode": r[5], "within": [f"iso3166:{cc}"], "at": [r[3], r[4]]}

    # ---- managing ----------------------------------------------------------------------------------
    def _size(self, d: Path) -> int:
        return sum(p.stat().st_size for p in d.rglob("*") if p.is_file()) if d.is_dir() else 0

    def status(self) -> dict:
        out = {}
        for name, spec in registerdata.LAYERS.items():
            row = {"label": spec["label"], "version": spec["version"], "licence": spec["licence"],
                   "attribution": spec["attribution"], "critical": bool(spec.get("critical"))}
            if "file" in spec:
                own, packed = self.home / spec["file"], self.packaged / spec["file"]
                row.update(installed=own.is_file(), packaged=packed.is_file(),
                           kb=round((own if own.is_file() else packed).stat().st_size / 1024)
                           if own.is_file() or packed.is_file() else 0,
                           raw_kb=round(sum((self.home / "raw" / n).stat().st_size for n, _, _ in spec["raw"].values()
                                            if (self.home / "raw" / n).is_file()) / 1024))
            else:
                d = self.home / spec["dir"]
                raw = sum((self.home / "raw" / n).stat().st_size for n, _, _ in spec["raw"].values()
                          if (self.home / "raw" / n).is_file())
                row.update(installed=(d / "index.json.gz").is_file(), packaged=False, kb=round(self._size(d) / 1024),
                           raw_kb=round(raw / 1024))
            out[name] = row
        return {"home": str(self.home), "layers": out}

    def install(self, layer: str, say=print) -> Path:
        if layer not in registerdata.LAYERS:
            raise RegisterError(f"no register layer {layer!r}: {', '.join(registerdata.LAYERS)}")
        spec = registerdata.LAYERS[layer]
        say(f"fetching {spec['label']}")
        try:
            if "file" in spec:
                return registerdata.fetch(layer, self.home, raw=self.home / "raw", say=say)
            from hydra.geo import registerpack
            registerdata.download_raw(layer, self.home / "raw", say=say)
            say("  packing")
            d = self.home / spec["dir"]
            if layer == "boundaries":
                where = self._where("adm0")
                if not where:
                    raise RegisterError("boundaries need the countries layer first: install adm0")
                registerpack.pack_boundaries(self.home / "raw", d, where[0].read_bytes(), say=say)
            else:
                registerpack.pack_settlements(self.home / "raw", d, say=say)
            return d
        except (OSError, RuntimeError) as e:
            raise RegisterError(f"{layer}: {e}") from None

    def remove(self, layer: str) -> bool:
        if layer not in registerdata.LAYERS:
            raise RegisterError(f"no register layer {layer!r}: {', '.join(registerdata.LAYERS)}")
        spec = registerdata.LAYERS[layer]
        with self._lock:
            self._layers.pop(layer, None)
            self._shards.clear()
        if "file" in spec:
            f = self.home / spec["file"]
            if not f.is_file():
                return False
            f.unlink()
            return True                                     # its downloads stay: another layer may be packed from them
        d = self.home / spec["dir"]
        raws = [self.home / "raw" / n for n, _, _ in spec["raw"].values() if (self.home / "raw" / n).is_file()]
        if not d.is_dir() and not raws:
            return False
        shutil.rmtree(d, ignore_errors=True)
        for f in raws:
            f.unlink()
        return True

    def _display_file(self, layer: str, metres: float) -> Path | None:
        """Where display() keeps a layer's drawing between runs (the register's own cache folder): named by the layer
        file's size and time and DISPLAY_FORM, so a new layer or a new way of drawing it is never served from an old one."""
        where = self._where(layer)
        if not where:
            return None
        st = where[0].stat()
        tag = hashlib.blake2b(f"{where[0]}|{st.st_size}|{st.st_mtime_ns}|{metres}|{DISPLAY_FORM}".encode(), digest_size=8).hexdigest()
        return self.home / "cache" / f"display-{layer}-{tag}.json.gz"

    def display(self, layer: str, metres: float = 1000) -> bytes | None:
        """A layer simplified for the map, gzipped. Kept in memory, and on disk (`cache/` beside the layers): drawing
        the countries costs seconds, and the result only changes with the layer file."""
        if layer not in registerdata.LAYERS or "file" not in registerdata.LAYERS[layer]:
            raise RegisterError(f"no one-file register layer {layer!r}")
        kept = self._display_file(layer, metres)
        if kept is None:
            return None
        k = str(kept)
        if k in self._display:
            return self._display[k]
        try:
            got = kept.read_bytes() if kept.is_file() else None
        except OSError:
            got = None
        if got is None:
            got = self._draw(layer, metres)
            if got is None:
                return None
            try:
                kept.parent.mkdir(parents=True, exist_ok=True)
                for old in kept.parent.glob(f"display-{layer}-*.json.gz"):
                    old.unlink()
                tmp = kept.with_name(f"{kept.name}.{os.getpid()}.{threading.get_ident()}.part")
                tmp.write_bytes(got)
                os.replace(tmp, kept)
            except OSError:
                pass                                       # a register folder this user cannot write: drawn each run
        self._display = {k: got}
        return got

    def _draw(self, layer: str, metres: float) -> bytes | None:
        lay = self.layer(layer)
        if not lay:
            return None
        feats = []
        for e in lay.entries:
            key = e["p"]["key"]
            cc = key.split(":", 1)[1].lower() if key.startswith("iso3166:") else ""
            feats.append({"type": "Feature", "geometry": shapes.simplify(e["g"], metres),
                          "properties": {"k": key, "cc": cc, **({"d": 1} if e["p"].get("disputed") else {})}})
        doc = {"type": "FeatureCollection", "attribution": lay.meta.get("attribution"), "features": feats}
        return gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6, mtime=0)

    # ---- the Atlas's reference layers: what lies in a view, a country's file at a time ------------------
    def reference_levels(self) -> list[str]:
        """The fine levels this machine holds, coarsest first: "adm1", "adm2" (boundaries), "settlement"."""
        idx = self._bindex()
        have = {u[3] for u in idx["units"]} if idx else set()
        out = [lv for lv in ("adm1", "adm2") if lv in have]
        if (self.home / "settlements" / "index.json.gz").is_file():
            out.append("settlement")
        return out

    def _in_view(self, box) -> list[str]:
        """The ISO alpha-2 codes of the countries (adm0 units, not disputed areas) with a part inside [w, s, e, n]: a
        country is tested by the box of each of its parts, so one with islands far away (the USA, France) is not
        everywhere."""
        lay = self.layer("adm0")
        out = []
        for e in lay.entries if lay else ():
            key = e["p"]["key"]
            if not key.startswith("iso3166:") or e["p"].get("disputed") or not shapes.box_hits(e["box"], box):
                continue
            g = e["g"]
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            for poly in polys:
                xs, ys = [p[0] for p in poly[0]], [p[1] for p in poly[0]]
                if shapes.box_hits([min(xs), min(ys), max(xs), max(ys)], box):
                    out.append(key.split(":", 1)[1])
                    break
        return out

    def reference(self, level: str, box, zoom: float, limit: int = REFERENCE_LIMIT) -> dict | None:
        """GeoJSON of one fine level inside [w, s, e, n], read from the files of the countries the box touches only:
        "adm1" and "adm2" are outlines simplified to what `zoom` can show, "settlement" the most populous towns as
        points. None when the level is not here; an empty collection below the level's least zoom. Raises
        RegisterError when the box holds more than REFERENCE_COUNTRIES countries (it asks to zoom in)."""
        if level not in self.reference_levels():
            return None
        out = {"type": "FeatureCollection", "features": []}
        if zoom < REFERENCE_ZOOM[level]:
            return out
        codes = self._in_view(box)
        if len(codes) > REFERENCE_COUNTRIES:
            raise RegisterError("Zoom in: this view holds too many countries.")
        idx = self._bindex() if level != "settlement" else None
        metres = 156543.0 / 2 ** zoom * 1.5
        found = []
        for cc in codes:
            if level == "settlement":
                doc = self._towns(cc)
                found += [(r[6], {"type": "Feature", "geometry": {"type": "Point", "coordinates": [r[3], r[4]]},
                                  "properties": {"n": r[1], "pop": r[6]}})
                          for r in (doc or {}).get("rows", ()) if box[0] <= r[3] <= box[2] and box[1] <= r[4] <= box[3]]
                continue
            doc = self._country((idx or {}).get("iso3", {}).get(cc, ""))
            for x in (doc or {}).get("features", ()):
                if x["level"] == level and shapes.box_hits(x["box"], box):
                    found.append((0, {"type": "Feature", "geometry": shapes.simplify(x["g"], metres),
                                      "properties": {"n": x["name"], "l": level}}))
        found.sort(key=lambda t: -t[0])
        out["features"] = [f for _, f in found[:limit]]
        return out

    # ---- finding one place by key ------------------------------------------------------------------
    def _find(self, key: str) -> tuple[dict, dict] | None:
        """-> (brief, geometry) of the place holding this key, finest data first."""
        k = norm_key(key)
        if k.startswith("geonames:"):
            sidx = self._load(self.home / "settlements" / "index.json.gz")
            gid = k.split(":", 1)[1]
            cc = (sidx or {}).get("ids", {}).get(gid)
            towns = self._towns(cc) if cc else None
            r = towns["by_id"].get(int(gid)) if towns and gid.isdigit() else None
            if r:
                return self._town(r, cc), {"type": "Point", "coordinates": [r[3], r[4]]}
        adm0 = self.layer("adm0")
        e = adm0.by_key.get(k) if adm0 else None
        if e:                                               # a country: its own unit, whatever the fine layers say
            return _brief(e["p"]), e["g"]
        idx = self._bindex()
        u = idx["by_key"].get(k) if idx else None
        if u and not (adm0 and u[3] == "adm0"):             # CGAZ's ADM0 is a sovereign with its dependencies
            doc = self._country(u[2])
            x = doc["by_key"].get(k) if doc else None
            if x:
                return _brief(x), x["g"]
        for name in ("admin1", "cities", "places", "transport"):
            lay = self.layer(name)
            e = lay.by_key.get(k) if lay else None
            if e:
                return _brief(e["p"]), e["g"]
        return None

    def entry(self, key: str) -> dict | None:
        got = self._find(key)
        return dict(got[0]) if got else None

    def shape(self, key: str, metres: float | None = None) -> dict | None:
        got = self._find(key)
        if not got:
            return None
        return shapes.simplify(got[1], metres) if metres and got[1]["type"] != "Point" else got[1]

    # ---- which places hold a point -----------------------------------------------------------------
    def _country_of(self, lon: float, lat: float) -> tuple[dict | None, list]:
        """-> (the country's shard or None, [its adm0 brief]) from the fine layer, else the packed countries."""
        idx = self._bindex()
        pad = NEAR_KM / 111.0
        lay = self.layer("adm0")
        if lay:                                             # the ISO units; the fine shard is then the one of its code
            near = []
            for e in lay.entries:
                w, s, east, n = e["box"]
                if w <= lon <= east and s <= lat <= n and shapes.contains(e["g"], [lon, lat]):
                    return self._shard_of(idx, e), [_brief(e["p"])]
                if w - pad <= lon <= east + pad and s - pad <= lat <= n + pad:
                    near.append(e)
            best = min(((shapes.nearest_km([lon, lat], e["g"]), e) for e in near), key=lambda t: t[0], default=None)
            if best and best[0] <= NEAR_KM:
                return self._shard_of(idx, best[1]), [_brief(best[1]["p"], km=round(best[0], 1))]
            return None, []
        if idx:
            near = []
            for u in idx["units"]:
                if u[3] != "adm0":
                    continue
                w, s, e, n = u[6]
                if w - pad <= lon <= e + pad and s - pad <= lat <= n + pad:
                    doc = self._country(u[2])
                    x = doc["by_key"].get(norm_key(u[0])) if doc else None
                    if not x:
                        continue
                    if w <= lon <= e and s <= lat <= n and shapes.contains(x["g"], [lon, lat]):
                        return doc, [_brief(x)]
                    near.append((doc, x))
            best = min(((shapes.nearest_km([lon, lat], x["g"]), doc, x) for doc, x in near), key=lambda t: t[0], default=None)
            if best and best[0] <= NEAR_KM:
                return best[1], [_brief(best[2], km=round(best[0], 1))]
            return None, []
        return None, []

    def _shard_of(self, idx: dict | None, e: dict) -> dict | None:
        """The fine boundaries shard of an ISO unit (None for a disputed area, a dependency CGAZ lacks, or no boundaries)."""
        key = e["p"]["key"]
        iso3 = (idx or {}).get("iso3", {}).get(key.split(":", 1)[1]) if key.startswith("iso3166:") else None
        return self._country(iso3) if iso3 else None

    def contains(self, point) -> list[dict]:
        lon, lat = float(point[0]), float(point[1])
        doc, chain = self._country_of(lon, lat)
        for lv in ("adm1", "adm2"):
            for x in doc["features"] if doc else ():
                if x["lv"] != lv:
                    continue
                w, s, e, n = x["box"]
                if w <= lon <= e and s <= lat <= n and shapes.contains(x["g"], [lon, lat]):
                    chain.append(_brief(x))
                    break
        cc = next((c["key"].split(":", 1)[1] for c in chain if c["level"] == "adm0" and c["key"].startswith("iso3166:")), "")
        if doc is None and chain and cc:                    # no boundaries layer: the critical regions layer
            reg = self.layer("admin1")
            for e in reg.entries if reg else ():
                w, s, east, n = e["box"]
                if f"iso3166:{cc}" in (e["p"].get("within") or ()) and w <= lon <= east and s <= lat <= n                         and shapes.contains(e["g"], [lon, lat]):
                    chain.append(_brief(e["p"]))
                    break
        towns = self._towns(cc) if cc else None
        best = None
        for r in towns["rows"] if towns else ():
            reach = town_reach_km(r[6])
            if abs(r[4] - lat) * 111 > reach:
                continue
            d = shapes.distance_km([lon, lat], [r[3], r[4]])
            if d <= reach and (best is None or d / reach < best[0]):
                best = (d / reach, d, r)
        if best:
            chain.append({**self._town(best[2], cc), "km": round(best[1], 1)})
        elif towns is None and cc:                          # no settlements layer: the critical towns of 15,000 or more
            pts = self.layer("cities")
            for e in pts.entries if pts else ():
                if f"iso3166:{cc}" not in (e["p"].get("within") or ()):
                    continue
                reach = town_reach_km(e["p"].get("population") or 0)
                at = e["g"]["coordinates"]
                if abs(at[1] - lat) * 111 > reach:
                    continue
                d = shapes.distance_km([lon, lat], at)
                if d <= reach and (best is None or d / reach < best[0]):
                    best = (d / reach, d, e)
            if best:
                chain.append({**_brief(best[2]["p"]), "population": best[2]["p"].get("population"), "km": round(best[1], 1)})
        return chain[:MAX_CHAIN]

    # ---- which places a name may be ----------------------------------------------------------------
    def _scope(self, scope: str) -> tuple[str, str, dict | None]:
        """A scope key -> (ISO2, ISO3, the scope's outline when it is finer than a country)."""
        k = norm_key(scope)
        got = self._find(k)
        if not got:
            raise RegisterError(f"the register holds nothing with the key {scope!r}")
        brief, g = got
        cc = k.split(":", 1)[1][:2] if k.startswith("iso3166:") else \
            next((w.split(":", 1)[1][:2] for w in brief.get("within") or () if w.startswith("iso3166:")), "")
        iso3 = ""
        idx = self._bindex()
        if idx:
            u = idx["by_key"].get(k) or idx["by_key"].get(norm_key(f"iso3166:{cc}"))
            iso3 = u[2] if u else ""
        return cc, iso3, (g if brief["level"] != "adm0" else None)

    def _critical_regions(self, lv: str, q: str, code: str, cc: str, sc: str | None, outline, level) -> list[dict]:
        """No boundaries layer: the regions of a country from the critical `admin1` layer. Districts (adm2) have no
        critical layer: asking for them by level is an error, and a search over every level just skips them."""
        lay = self.layer("admin1") if lv == "adm1" else None
        if lay is None:
            if level is not None:
                raise RegisterError("regions and districts need the boundaries layer: "
                                    "`hydra-ctl geo register install boundaries`")
            return []
        if outline is not None or not cc:                   # inside a region there are no regions of this layer
            return []
        out = []
        for e in lay.entries:
            if f"iso3166:{cc}" not in (e["p"].get("within") or ()) or norm_key(e["p"]["key"]) == sc:
                continue
            s = _score(q, code, e["names"], tuple(str(k).split(":", 1)[-1] for k in e["p"].get("keys") or ()
                                                  if str(k).startswith("iso3166:")))
            if s >= MIN_SCORE:
                out.append(_brief(e["p"], score=round(s, 3)))
        return out

    def _critical_towns(self, q: str, code: str, cc: str, outline, explicit: bool) -> list[dict]:
        """No settlements layer: the critical towns of 15,000 or more (`cities`), else the populated places (`places`)."""
        layers = [lay for lay in (self.layer("cities"), self.layer("places")) if lay]
        if not layers:
            if explicit:
                raise RegisterError("towns need the settlements layer: `hydra-ctl geo register install settlements`")
            return []
        for lay in layers:
            hits = []
            for e in lay.entries:
                if not cc or f"iso3166:{cc}" not in (e["p"].get("within") or ()):
                    continue
                s = _score(q, code, e["names"])
                if s >= MIN_SCORE and (outline is None or shapes.contains(outline, e["g"]["coordinates"])):
                    hits.append((s, e["p"]))
            if hits:
                hits.sort(key=lambda h: (-h[0], -(h[1].get("population") or 0)))
                return [{**_brief(p, population=p.get("population")), "score": round(s, 3)} for s, p in hits[:MAX_MATCHES]]
        return []

    def match(self, name: str, scope: str | None = None, level: str | None = None) -> list[dict]:
        q = norm_name(name)
        if not q:
            return []
        if level is not None and level not in LEVELS:
            raise RegisterError(f"no register level {level!r}: {', '.join(LEVELS)}")
        levels = [level] if level else (list(LEVELS) if scope else ["adm0"])
        if any(lv != "adm0" for lv in levels) and not scope:
            raise RegisterError("a place finer than a country is matched only inside a scope (a country, region or "
                                "district key)")
        code = str(name).strip().upper()
        sc = norm_key(scope) if scope else None
        found = []
        if "adm0" in levels:
            lay = self.layer("adm0")
            for e in lay.entries if lay else ():
                p = e["p"]
                if sc and sc not in {norm_key(k) for k in p.get("keys") or [p["key"]]} and level == "adm0":
                    continue
                if sc and level is None:
                    continue
                s = _score(q, code, e["names"], p.get("codes") or ())
                if s >= MIN_SCORE:
                    found.append(_brief(p, score=round(s, 3)))
        fine = [lv for lv in levels if lv != "adm0"]
        if fine:
            cc, iso3, outline = self._scope(sc)
            idx = self._bindex()
            for lv in [x for x in fine if x != "settlement"]:
                if not idx:
                    found += self._critical_regions(lv, q, code, cc, sc, outline, level)
                    continue
                if "names" not in idx:                   # each unit's names, normalised once (a match scores them all)
                    idx["names"] = [_names(u[4], u[5]) for u in idx["units"]]
                for u, unames in zip(idx["units"], idx["names"]):
                    if u[2] != iso3 or u[3] != lv or norm_key(u[0]) == sc:
                        continue
                    if outline is not None and sc not in {norm_key(w) for w in u[7]}:
                        continue
                    s = _score(q, code, unames, (u[0].split(":", 1)[1],) if u[0].startswith("iso3166:") else ())
                    if s >= MIN_SCORE:
                        doc = self._country(iso3)
                        x = doc["by_key"][norm_key(u[0])]
                        found.append(_brief(x, score=round(s, 3)))
            if "settlement" in fine:
                towns = self._towns(cc) if cc else None
                if towns is None:
                    found += self._critical_towns(q, code, cc, outline, level == "settlement")
                if towns is not None and "names" not in towns:
                    towns["names"] = [_names(r[1], r[2]) for r in towns["rows"]]
                hits = []
                for r, names in zip(towns["rows"], towns["names"]) if towns else ():
                    s = _score(q, code, names)
                    if s >= MIN_SCORE and (outline is None or shapes.contains(outline, [r[3], r[4]])):
                        hits.append((s, r))
                for s, r in sorted(hits, key=lambda h: (-h[0], -h[1][6]))[:MAX_MATCHES]:
                    found.append({**self._town(r, cc), "score": round(s, 3)})
        found.sort(key=lambda c: (-c["score"], ORDER[c["level"]], -c.get("population", 0), c["key"]))
        return found[:MAX_MATCHES]


    # ---- finding a place by a typed name, inside one place (the Labels browser) -----------------------------
    def jump(self, text: str) -> dict | None:
        """A typed ISO code (`SA`, `SAU`, `SA-01`) -> that place, else None."""
        raw = str(text or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{2}(-[A-Z0-9]{1,3})?|[A-Z]{3}", raw):
            return None
        if len(raw) == 3:
            lay = self.layer("adm0")
            for e in lay.entries if lay else ():
                if raw in (e["p"].get("codes") or ()):
                    return _brief(e["p"])
            return None
        hit = self.entry(f"iso3166:{raw}")
        return _brief(hit) if hit and hit.get("level") in ORDER else None

    def search(self, query: str, scope: str | None = None, limit: int = 40, skip: int = 0, level: str | None = None) -> dict:
        """The places inside `scope` (a country, region or district key; none = the countries) whose name or alternate name
        matches `query`, accents and case ignored: exact name, then prefix, then contains, the primary name before an alternate;
        a finer level after a coarser one, a bigger town before a smaller. An empty query lists them all in order. `level`
        keeps one level. A typed ISO code comes first. -> {places: [{key, name, level, at?, population?, via?, in?}], more}.
        Reads only; at most `limit` (200) rows leave."""
        limit = max(1, min(int(limit), 200))
        skip = max(0, int(skip))
        q = norm_name(query or "")
        if level is not None and level not in LEVELS:
            raise RegisterError(f"no register level {level!r}: {', '.join(LEVELS)}")

        def rank(names: dict) -> int | None:
            if not q:
                return 0
            best = None
            for n, sc in names.items():
                r = 0 if n == q else 2 if n.startswith(q) else 4 if q in n else None
                if r is not None:
                    r += 0 if sc >= 1.0 else 1
                    best = r if best is None else min(best, r)
            return best

        def via(names: dict, name: str) -> str:
            return "" if not q or norm_name(name) == q or norm_name(name).startswith(q) or q in norm_name(name) else                 next((n for n in names if q in n), "")

        hits = []           # (rank, level order, -population, name key, brief, outline needed)
        found_jump = self.jump(query) if str(query or "").strip() else None
        if scope is None:
            lay = self.layer("adm0")
            for e in lay.entries if lay and level in (None, "adm0") else ():
                if e["p"].get("disputed"):
                    continue
                r = rank(e["names"])
                if r is not None:
                    hits.append((r, 0, 0, norm_name(e["p"]["name"]), _brief(e["p"]), False))
        else:
            sc = norm_key(scope)
            cc, iso3, outline = self._scope(sc)
            if outline is not None:                     # the 1 km outline, as the picker's own list uses: a town test stays quick
                outline = self.shape(sc, 1000) or outline
                obox = shapes.bbox(outline)
            idx = self._bindex()
            for lv in (x for x in LEVELS[1:3] if level in (None, x)):
                for u in idx["units"] if idx else ():
                    if u[2] != iso3 or u[3] != lv or norm_key(u[0]) == sc:
                        continue
                    if outline is not None and sc not in {norm_key(w) for w in u[7]}:
                        continue
                    names = _names(u[4], u[5])
                    r = rank(names)
                    if r is not None:
                        b = _brief({"key": u[0], "name": u[4], "level": lv}, **({"via": via(names, u[4])} if via(names, u[4]) else {}))
                        par = idx["by_key"].get(norm_key(u[7][0])) if u[7] else None
                        if par and par[3] != "adm0":
                            b["in"] = par[4]
                        hits.append((r, ORDER[lv], 0, norm_name(u[4]), b, False))
            if level in (None, "settlement"):
                towns = self._towns(cc) if cc else None
                if towns is not None and "names" not in towns:
                    towns["names"] = [_names(r_[1], r_[2]) for r_ in towns["rows"]]
                for row, names in zip(towns["rows"], towns["names"]) if towns else ():
                    r = rank(names)
                    if r is not None:
                        b = self._town(row, cc)
                        v = via(names, row[1])
                        hits.append((r, ORDER["settlement"], -row[6], norm_name(row[1]),
                                     {k: b[k] for k in ("key", "name", "level", "at", "population")} | ({"via": v} if v else {}), True))
        hits.sort(key=lambda h: h[:4])
        out, seen = [], set()
        if found_jump and (level in (None, found_jump["level"])):
            out.append({**found_jump, "jump": True})
            seen.add(found_jump["key"])
        want = skip + limit + 1
        for h in hits:
            if len(out) >= want:
                break
            b = h[4]
            if b["key"] in seen:
                continue
            if h[5] and outline is not None and not (obox[0] <= b["at"][0] <= obox[2] and obox[1] <= b["at"][1] <= obox[3]
                                                     and shapes.contains(outline, b["at"])):
                continue
            out.append(b)
        return {"places": out[skip:skip + limit], "more": len(out) > skip + limit}


DISPLAY_FORM = 1                                      # display()'s drawing: raise it when _draw changes, so kept files are drawn again

_STORE: Store | None = None


def store() -> Store:
    """The machine's register, one per process."""
    global _STORE
    if _STORE is None or _STORE.home != default_home():
        _STORE = Store()
    return _STORE
