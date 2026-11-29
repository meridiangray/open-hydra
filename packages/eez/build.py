"""build.py: the Bazaar package hydra/eez, the maritime boundaries of the world (the lines of the Exclusive Economic Zones).

    hydra-venv\\Scripts\\python.exe hydra-git/packages/eez/build.py
    hydra-venv\\Scripts\\python.exe hydra-git/packages/eez/build.py --ship      (also copy the .hydrapkg into hydra's registry and list it in index.yaml)

Source: Marine Regions (Flanders Marine Institute, VLIZ), "Maritime Boundaries and Exclusive Economic Zones (200NM)", version 12
(2023-10-25), licensed CC BY 4.0 (https://www.marineregions.org/disclaimer.php). The download page asks for a form, so the same layer is read
from Marine Regions' public map service (WFS, no registration): layer MarineRegions:eez_boundaries, the boundary lines.

Steps (everything fetched lands in --cache first, so a re-run is offline):
  1. caps.xml, eez_boundaries.geojson and fetch.json (the exact URL, the layer title, the date, the file's sha256)
  2. the lines that separate zones are kept (SKIP: baselines and connection lines are how a zone is measured, not borders), simplified
     with hydra.geo.shapes.simplify (--tolerance metres) and rounded to DECIMALS places
  3. <out>/eez/geo/eez.json.gz in the register's layer format (a FeatureCollection with layer, version, licence, attribution), then
     <out>/eez/hydra-package.yaml and hydra-eez-<version>.hydrapkg. The layer is a geographic context: installed, the Atlas draws it with
     the style class `maritime` (atlas: eez).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import shutil
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

import yaml

from hydra.geo import shapes
from hydra.machine import packages

HERE = Path(__file__).resolve().parent
REGISTRY = HERE.parents[1] / "src" / "hydra" / "registry"
UA = "hydra-package-build"
WFS = "https://geo.vliz.be/geoserver/MarineRegions/wfs"
LAYER = "MarineRegions:eez_boundaries"
CAPS_URL = f"{WFS}?service=WFS&version=1.0.0&request=GetCapabilities"
DATA_URL = f"{WFS}?service=WFS&version=1.0.0&request=GetFeature&typeName={LAYER}&outputFormat=application/json"
SOURCE_VERSION = "12"
SOURCE_DATE = "2023-10-25"                      # Marine Regions' release date of version 12
NAME, TITLE, LAYER_NAME = "hydra/eez", "Exclusive Economic Zones", "eez"
LICENCE = "CC-BY-4.0"
# line types that are construction lines of a zone (where it is measured from), not borders between zones
SKIP = {"Straight baseline", "Archipelagic baseline", "Normal baseline (official)", "Connection line"}
TOLERANCE_M = 100.0
DECIMALS = 4


# ---- fetching ---------------------------------------------------------------------------------------------
def _get(url: str) -> bytes:
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300).read()


def fetch(cache: Path, say=print) -> dict:
    """The source files in the cache, fetched when missing: -> the fetch record {url, layer, title, fetched, sha256, bytes}."""
    rec = cache / "fetch.json"
    data = cache / "eez_boundaries.geojson"
    if not (rec.is_file() and data.is_file()):
        cache.mkdir(parents=True, exist_ok=True)
        say(f"fetching {DATA_URL}")
        (cache / "caps.xml").write_bytes(_get(CAPS_URL))
        data.write_bytes(_get(DATA_URL))
        caps = (cache / "caps.xml").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"<Name>" + re.escape(LAYER) + r"</Name><Title>([^<]*)</Title>", caps)
        rec.write_text(json.dumps({"url": DATA_URL, "layer": LAYER, "title": m.group(1) if m else "", "fetched": date.today().isoformat(),
                                   "sha256": hashlib.sha256(data.read_bytes()).hexdigest(), "bytes": data.stat().st_size}, indent=1), encoding="utf-8")
    return json.loads(rec.read_text(encoding="utf-8"))


# ---- the layer ------------------------------------------------------------------------------------------
def _vertices(g: dict) -> int:
    return sum(1 for _ in shapes._positions(g))


def _line(part: list) -> list:
    """One line rounded to DECIMALS places, a repeated point dropped."""
    out = []
    for lon, lat in (p[:2] for p in part):
        p = [round(lon, DECIMALS), round(lat, DECIMALS)]
        if not out or p != out[-1]:
            out.append(p)
    return out


def read_lines(path: Path, tolerance: float = TOLERANCE_M) -> tuple[list[dict], dict]:
    """([{key, keys, name, level, placeType, g}], counts) of the source's border lines: the types in SKIP left out, the rest
    simplified (no point moved by more than `tolerance` metres) and rounded."""
    n = {"features": 0, "kept": 0, "before": 0, "after": 0}
    out = []
    for f in json.loads(path.read_text(encoding="utf-8")).get("features", []):
        p, g = f.get("properties") or {}, f.get("geometry")
        n["features"] += 1
        if not g or g.get("type") not in ("LineString", "MultiLineString") or p.get("line_type") in SKIP or not p.get("line_name"):
            continue
        n["before"] += _vertices(g)
        parts = shapes.simplify(g, tolerance)["coordinates"] if tolerance else g["coordinates"]
        parts = [parts] if g["type"] == "LineString" else parts
        lines = [x for x in (_line(part) for part in parts) if len(x) >= 2]
        if not lines:
            continue
        geo = {"type": "LineString", "coordinates": lines[0]} if len(lines) == 1 else {"type": "MultiLineString", "coordinates": lines}
        n["kept"] += 1
        n["after"] += _vertices(geo)
        key = f"marineregions:boundary-{p['line_id']}"
        out.append({"key": key, "keys": [key], "name": p["line_name"], "level": "eez",
                    "placeType": str(p.get("line_type") or "boundary").lower(), "g": geo})
    out.sort(key=lambda x: x["key"])
    return out, n


def attribution(fetched: str) -> str:
    return (f"Flanders Marine Institute ({fetched[:4]}): MarineRegions.org. Available online at www.marineregions.org. Consulted on {fetched}. "
            f"Maritime Boundaries and Exclusive Economic Zones (200NM), version {SOURCE_VERSION}, {SOURCE_DATE} (CC BY 4.0).")


def layer_doc(lines: list[dict], fetched: str) -> dict:
    return {"type": "FeatureCollection", "layer": LAYER_NAME, "label": "Exclusive Economic Zone boundaries",
            "version": f"Marine Regions Maritime Boundaries v{SOURCE_VERSION} ({SOURCE_DATE})", "licence": "CC BY 4.0",
            "attribution": attribution(fetched),
            "features": [{"type": "Feature", "geometry": x["g"], "properties": {k: x[k] for k in ("key", "keys", "name", "level", "placeType")}}
                         for x in lines]}


def version() -> str:
    y, m, d = (int(x) for x in SOURCE_DATE.split("-"))
    return f"{y}.{m}.{d}"


def manifest(count: int, fetched: str) -> dict:
    return {"name": NAME, "version": version(), "title": TITLE, "publisher": "Hydra", "category": "reference-layers", "shelves": ["reference-layers"],
            "summary": f"The {count:,} boundary lines of the world's Exclusive Economic Zones (Marine Regions v{SOURCE_VERSION}).",
            "description": f"The lines that separate the world's Exclusive Economic Zones: treaty, median, court-ruled and unsettled boundaries, joint "
                           f"regimes and the 200 NM limits, {count:,} lines from Marine Regions' Maritime Boundaries v{SOURCE_VERSION} ({SOURCE_DATE}). "
                           f"Baselines and connection lines are left out. Installed, the Atlas draws them as maritime borders.",
            "tags": ["map", "boundaries", "atlas"], "licence": [LICENCE], "attribution": attribution(fetched), "depends": [],
            "provides": {"geo": [{"layer": LAYER_NAME, "file": f"geo/{LAYER_NAME}.json.gz"}]}}


def _gz(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0))


# ---- the build -------------------------------------------------------------------------------------------
def build(cache: Path, out: Path, tolerance: float = TOLERANCE_M, say=print) -> Path:
    rec = fetch(cache, say)
    lines, n = read_lines(cache / "eez_boundaries.geojson", tolerance)
    folder = out / "eez"
    shutil.rmtree(folder, ignore_errors=True)
    _gz(folder / "geo" / f"{LAYER_NAME}.json.gz", layer_doc(lines, rec["fetched"]))
    (folder / packages.MANIFEST).write_text(yaml.safe_dump(manifest(len(lines), rec["fetched"]), sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")
    pkg = packages.build(folder, out / f"hydra-eez-{version()}{packages.EXT}")
    src = (cache / "eez_boundaries.geojson").stat().st_size
    say(f"source {n['features']} lines, {src:,} bytes; kept {n['kept']} lines ({n['features'] - n['kept']} baselines and connection lines left out)")
    say(f"vertices {n['before']:,} -> {n['after']:,} at {tolerance:g} m, {DECIMALS} decimals; layer {(folder / 'geo' / (LAYER_NAME + '.json.gz')).stat().st_size:,} bytes; "
        f"{pkg.name} {pkg.stat().st_size:,} bytes")
    return pkg


def ship(pkg: Path, registry: Path = REGISTRY, say=print) -> None:
    """Copy the package into the registry that ships inside hydra and list it in index.yaml (a new package's row is appended; a row of the same name is replaced where it stands)."""
    if pkg.resolve() != (registry / pkg.name).resolve():
        shutil.copyfile(pkg, registry / pkg.name)
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(pkg, Path(tmp) / pkg.name)
        row = yaml.safe_load(packages.write_index(tmp).read_text(encoding="utf-8"))["packages"][0]
    idx = registry / "index.yaml"
    doc = yaml.safe_load(idx.read_text(encoding="utf-8"))
    text = idx.read_text(encoding="utf-8")
    if any(p["name"] == row["name"] for p in doc["packages"]):
        rows = [row if p["name"] == row["name"] else p for p in doc["packages"]]
        idx.write_text(yaml.safe_dump({"packages": rows}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    else:
        idx.write_text(text.rstrip("\n") + "\n" + yaml.safe_dump([row], sort_keys=False, allow_unicode=True), encoding="utf-8")
    say(f"listed {row['name']} {row['version']} in {idx}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", type=Path, default=HERE / "cache")
    ap.add_argument("--out", type=Path, default=HERE / "pkg")
    ap.add_argument("--tolerance", type=float, default=TOLERANCE_M, help="metres no point may be moved by (0: none)")
    ap.add_argument("--ship", action="store_true", help="copy the package into hydra's registry and list it in index.yaml")
    a = ap.parse_args(argv)
    pkg = build(a.cache, a.out, a.tolerance)
    if a.ship:
        ship(pkg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
