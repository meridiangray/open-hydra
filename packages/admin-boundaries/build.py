"""build.py: the Bazaar packages hydra/admin-1 ... hydra/admin-5 and hydra/admin-full, subnational boundaries of every country.

    hydra-venv\\Scripts\\python.exe hydra-git/packages/admin-boundaries/build.py --dry-run
    hydra-venv\\Scripts\\python.exe hydra-git/packages/admin-boundaries/build.py --levels 1,2,3 --countries LUX --out C:\\b147\\pkgs

Source: geoBoundaries gbOpen (https://www.geoboundaries.org, Runfola et al. 2020), one file per country and level (ADM1 to ADM5),
listed by its API (one JSON of every file with its licence, source, build date and file URLs). Each country keeps its own licence:
the list in a package's `licence:` is the union, and geo/<layer>/licences.yaml carries the licence, source and date per country.

Steps (everything fetched lands in --cache first, so a re-run is offline; a file missing from the cache is fetched, slowly):
  1. listing.json    the API listing (once; --refresh-listing fetches it again)
  2. <ISO3>-ADM<n>.geojson   the country's simplified file (--full-res: the full-resolution one)
  3. one shard per country and level, in the register's format (hydra.geo.registerpack: {iso3, iso2, features: [{lv, key, keys,
     name, alt, placeType, within, g}]}, coordinates to 5 decimals, gzip) and the level's index.json.gz ([key, keys, iso3, lv, name,
     alt, bbox, within] per unit), in <out>/admin-<n>/geo/boundaries-adm<n>/
  4. <out>/admin-<n>/hydra-package.yaml and hydra-admin-<n>-<version>.hydrapkg; then hydra/admin-full: a package with no files that
     depends on the level packages built here (the source's newest build date is the version, 2026.11.6 for Nov 06, 2026).
--dry-run lists what would be built (countries, units, vertices, estimated sizes) and fetches nothing but the listing;
--measure asks each file's size (HEAD requests, 0.5 s apart) into cache/sizes.json, which the dry run then uses.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml

from hydra.geo import registerpack, shapes
from hydra.machine import packages

HERE = Path(__file__).resolve().parent
LISTING_URL = "https://www.geoboundaries.org/api/current/gbOpen/ALL/ALL/"
UA = "HydraBazaarBuilder/0.1"
PAUSE = 0.5                                     # seconds between requests to the source
LEVELS = (1, 2, 3, 4, 5)
PLACE_TYPE = {1: "region", 2: "district"}      # deeper levels are named by the country ("admin3"): communes, wards, ...
RAW_PER_VERTEX = 43                             # bytes of GeoJSON per vertex (measured on LUX, CHE, FRA full files)
PACKED_OF_RAW = 0.2                             # a shard package over its raw simplified GeoJSON (LUX ADM1-3: 0.15 to 0.24)

# gbOpen's licence names -> the short name the package lists (anything not here is kept as the source writes it)
LICENCE = {
    "Creative Commons Attribution 4.0 (CC BY 4.0)": "CC-BY-4.0",
    "Creative Commons Attribution 4.0 International (CC BY 4.0)": "CC-BY-4.0",
    "Creative Commons Attribution 3.0 Intergovernmental Organisations (CC BY 3.0 IGO)": "CC-BY-3.0-IGO",
    "Creative Commons Attribution 3.0 License": "CC-BY-3.0",
    "Creative Commons Attribution 2.5 Generic": "CC-BY-2.5",
    "Creative Commons Attribution 2.5 India (CC BY 2.5 IN)": "CC-BY-2.5-IN",
    "Creative Commons Attribution-ShareAlike 2.0": "CC-BY-SA-2.0",
    "Creative Commons Attribution-ShareAlike 3.0 Unported": "CC-BY-SA-3.0",
    "CC0 1.0 Universal (CC0 1.0) Public Domain Dedication": "CC0-1.0",
    "Open Data Commons Open Database License 1.0": "ODbL-1.0",
    "Open Data Commons Attribution License 1.0": "ODC-By-1.0",
    "Open Data Commons Public Domain Dedication and License (PDDL) v1.0": "PDDL-1.0",
    "Open Government Licence v3.0": "OGL-UK-3.0",
    "Public Domain": "Public Domain",
}
SHARE_ALIKE = {"ODbL-1.0", "CC-BY-SA-2.0", "CC-BY-SA-3.0"}


# ---- the listing -----------------------------------------------------------------------------------------
def _get(url: str, method: str = "GET") -> urllib.request.addinfourl:
    return urllib.request.urlopen(urllib.request.Request(url, method=method, headers={"User-Agent": UA}), timeout=120)


def listing(cache: Path, refresh: bool = False) -> list[dict]:
    """Every file gbOpen lists (ADM0 to ADM5, all countries), cached as cache/listing.json."""
    f = cache / "listing.json"
    if refresh or not f.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        f.write_bytes(_get(LISTING_URL).read())
    return json.loads(f.read_text(encoding="utf-8"))


def select(rows: list[dict], levels=LEVELS, countries=None) -> dict[int, dict[str, dict]]:
    """{level: {ISO3: listing row}} for the levels and countries asked (countries None: all)."""
    want = {c.upper() for c in countries} if countries else None
    out: dict[int, dict[str, dict]] = {n: {} for n in levels}
    for r in rows:
        m = re.fullmatch(r"ADM([0-9])", r.get("boundaryType", ""))
        n = int(m.group(1)) if m else -1
        if n in out and (want is None or r["boundaryISO"] in want):
            out[n][r["boundaryISO"]] = r
    return out


def licence_name(row: dict) -> str:
    raw = row.get("boundaryLicense", "")
    return LICENCE.get(raw, raw)


def version_of(rows) -> str:
    """The newest build date among the rows, as a package version: 'Nov 06, 2026' -> '2026.11.6'."""
    d = max(datetime.strptime(r["buildDate"], "%b %d, %Y") for r in rows)
    return f"{d.year}.{d.month}.{d.day}"


# ---- sizes: what would be built --------------------------------------------------------------------------
def measure(rows: list[dict], cache: Path, say=print) -> dict:
    """The size of every ADM1+ simplified download (HEAD requests; the full-resolution file is estimated from its vertices), into cache/sizes.json."""
    f = cache / "sizes.json"
    sizes = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    todo = [(r[k], k) for r in rows if r["boundaryType"] != "ADM0" for k in ("simplifiedGeometryGeoJSON",) if r[k] not in sizes]
    for i, (url, _) in enumerate(todo):
        try:
            sizes[url] = int(_get(url, "HEAD").headers.get("Content-Length") or -1)
        except OSError:
            sizes[url] = -1
        time.sleep(PAUSE)
        if i % 100 == 99:
            f.write_text(json.dumps(sizes), encoding="utf-8")
            say(f"  measured {i + 1}/{len(todo)}")
    f.write_text(json.dumps(sizes), encoding="utf-8")
    return sizes


def estimate(row: dict, sizes: dict, full_res: bool = False) -> tuple[int, bool]:
    """(bytes of the download, whether it was measured). Without a measure: units x mean vertices x RAW_PER_VERTEX for the full
    file; the simplified file is a few KB a unit (3 KB, the median of 13 measured)."""
    url = row["gjDownloadURL" if full_res else "simplifiedGeometryGeoJSON"]
    if sizes.get(url, -1) > 0:
        return sizes[url], True
    units = int(row["admUnitCount"] or 0)
    full = units * float(row["meanVertices"] or 0) * RAW_PER_VERTEX
    return int(full if full_res else min(full, units * 3000)), False


def dry_run(rows, levels, countries, cache: Path, full_res=False, say=print) -> dict:
    sel = select(rows, levels, countries)
    f = cache / "sizes.json"
    sizes = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    out = {}
    for n, by in sel.items():
        raw = sum(estimate(r, sizes, full_res)[0] for r in by.values())
        got = sum(estimate(r, sizes, full_res)[1] for r in by.values())
        units = sum(int(r["admUnitCount"] or 0) for r in by.values())
        verts = sum(int(r["admUnitCount"] or 0) * float(r["meanVertices"] or 0) for r in by.values())
        lic = defaultdict(int)
        for r in by.values():
            lic[licence_name(r)] += 1
        out[n] = {"countries": len(by), "units": units, "vertices": int(verts), "download": raw, "package": int(raw * PACKED_OF_RAW),
                  "measured": got, "licences": dict(lic)}
        say(f"ADM{n}: {len(by):>3} countries {units:>8,} units {verts / 1e6:6.1f}M vertices  download {raw / 1e6:8.1f} MB"
            f"  package ~{raw * PACKED_OF_RAW / 1e6:7.1f} MB  ({got} of {len(by)} sizes measured)")
    return out


# ---- fetching and reading --------------------------------------------------------------------------------
def cached(row: dict, cache: Path, full_res: bool = False, fetch: bool = True, say=print) -> Path | None:
    """The country's file for this row, from the cache, fetched (slowly) when missing and `fetch`."""
    f = cache / "files" / f"{row['boundaryISO']}-{row['boundaryType']}{'-full' if full_res else ''}.geojson"
    if not f.is_file():
        if not fetch:
            return None
        f.parent.mkdir(parents=True, exist_ok=True)
        say(f"  fetching {f.name}")
        f.write_bytes(_get(row["gjDownloadURL" if full_res else "simplifiedGeometryGeoJSON"]).read())
        time.sleep(PAUSE)
    return f


def read_units(path: Path) -> list[dict]:
    """[{id, name, iso, g}] of a gbOpen GeoJSON's polygons (a point or an empty geometry is left out)."""
    out = []
    for ft in json.loads(path.read_text(encoding="utf-8")).get("features", []):
        p, g = ft.get("properties") or {}, ft.get("geometry")
        if not g or g.get("type") not in ("Polygon", "MultiPolygon") or not p.get("shapeName"):
            continue
        out.append({"id": p.get("shapeID"), "name": p["shapeName"], "iso": str(p.get("shapeISO") or ""),
                    "g": {"type": g["type"], "coordinates": registerpack._round(g["coordinates"])}})
    return out


def parent_of(g: dict, parents: list[tuple[str, dict, list]]) -> str | None:
    """The key of the coarser unit holding the centroid of g (else the one holding most of a ring's sample points)."""
    at = shapes.centroid(g)
    hit = next((k for k, pg, box in parents if shapes.box_hits([*at, *at], box) and shapes.contains(pg, at)), None)
    if hit:
        return hit
    ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
    votes: dict[str, int] = {}
    for pt in ring[:: max(1, len(ring) // 12)]:
        for k, pg, box in parents:
            if shapes.box_hits([*pt, *pt], box) and shapes.contains(pg, pt):
                votes[k] = votes.get(k, 0) + 1
    return max(votes, key=votes.get) if votes else None


def unit_keys(units: list[dict]) -> list[list[str]]:
    """Each unit's keys: its ISO 3166-2 code when the source gives one that no other unit of the level has, then
    geoboundaries:<shapeID> (a unit with neither has no keys and is left out)."""
    count: dict[str, int] = defaultdict(int)
    for u in units:
        count[u["iso"]] += 1
    return [([f"iso3166:{u['iso']}"] if re.fullmatch(r"[A-Z]{2}-[A-Z0-9]{1,3}", u["iso"]) and count[u["iso"]] == 1 else []) +
            ([f"geoboundaries:{u['id']}"] if u["id"] else []) for u in units]


def parent_list(units: list[dict]) -> list[tuple[str, dict, list]]:
    return [(keys[0], u["g"], shapes.bbox(u["g"])) for u, keys in zip(units, unit_keys(units)) if keys]


def shard(iso3: str, iso2: str, level: int, units: list[dict], parents: list[tuple[str, dict, list]] | None = None) -> dict:
    """One country's units of one level, as a register shard: the register's feature record with lv 'adm<n>'. `within` is the
    country and the coarser unit holding it (when `parents`, [(key, geometry, bbox)], is given)."""
    lv = f"adm{level}"
    feats = []
    for u, keys in zip(units, unit_keys(units)):
        if not keys:
            continue
        within = [f"iso3166:{iso2}"] if iso2 else []
        up = parent_of(u["g"], parents) if parents else None
        if up:
            within.append(up)
        feats.append({"lv": lv, "key": keys[0], "keys": keys, "name": u["name"], "alt": [],
                      "placeType": PLACE_TYPE.get(level, f"admin{level}"), "within": within, "g": u["g"]})
    feats.sort(key=lambda x: x["key"])
    return {"iso3": iso3, "iso2": iso2, "features": feats}


def index_rows(doc: dict) -> list:
    return [[x["key"], x["keys"], doc["iso3"], x["lv"], x["name"], x["alt"], [round(v, 4) for v in shapes.bbox(x["g"])], x["within"]]
            for x in doc["features"]]


def write_level(folder: Path, level: int, docs: list[dict], version: str) -> list[str]:
    """geo/boundaries-adm<n>/<ISO3>.json.gz for each country and the level's index.json.gz; -> the shard names."""
    d = folder / "geo" / f"boundaries-adm{level}"
    index, names = [], []
    for doc in sorted(docs, key=lambda x: x["iso3"]):
        if not doc["features"]:
            continue
        registerpack._gz(d / f"{doc['iso3']}.json.gz", doc)
        index += index_rows(doc)
        names.append(doc["iso3"])
    registerpack._gz(d / "index.json.gz", {"version": version, "units": index})
    return names


# ---- the manifests ---------------------------------------------------------------------------------------
def licence_table(rows: list[dict]) -> list[dict]:
    return [{"iso3": r["boundaryISO"], "country": r["boundaryName"], "level": r["boundaryType"], "licence": licence_name(r),
             "licenceDetail": r.get("licenseDetail") or "", "licenceSource": r.get("licenseSource") or "",
             "source": r.get("boundarySource") or "", "sourceUrl": r.get("boundarySourceURL") or "",
             "year": str(r.get("boundaryYear") or ""), "buildDate": r["buildDate"], "boundaryId": r["boundaryID"],
             "units": int(r["admUnitCount"] or 0)} for r in sorted(rows, key=lambda r: r["boundaryISO"])]


ATTRIBUTION = ("geoBoundaries gbOpen (Runfola et al. 2020, https://www.geoboundaries.org): each country's boundaries keep the licence "
               "and source of that country, in geo/boundaries-adm{n}/licences.yaml")


def manifest(level: int, rows: list[dict], version: str, shards: int) -> dict:
    lic = sorted({licence_name(r) for r in rows})
    sa = sorted(set(lic) & SHARE_ALIKE)
    return {"name": f"hydra/admin-{level}", "version": version, "publisher": "Hydra", "category": "reference-layers", "shelves": ["reference-layers"],
            "summary": f"Admin level {level} boundaries of {shards} {"country" if shards == 1 else "countries"} (geoBoundaries gbOpen): {sum(int(r['admUnitCount']) for r in rows):,} units.",
            "description": f"The ADM{level} units of {shards} {"country" if shards == 1 else "countries"}, one shard per country in the register's format, each with its "
                           f"own licence and source in licences.yaml. Share-alike data is included ({', '.join(sa)}): keep the "
                           f"country's licence when redistributing it." if sa else
                           f"The ADM{level} units of {shards} {"country" if shards == 1 else "countries"}, one shard per country in the register's format, each with its "
                           f"own licence and source in licences.yaml.",
            "tags": ["boundaries", "admin", f"adm{level}", "geoboundaries"], "licence": lic,
            "attribution": ATTRIBUTION.format(n=level), "depends": [],
            "provides": {"geo": [{"layer": f"boundaries-adm{level}", "file": f"geo/boundaries-adm{level}/index.json.gz"}]}}


def full_manifest(levels: list[int], rows: list[dict], version: str) -> dict:
    return {"name": "hydra/admin-full", "version": version, "publisher": "Hydra", "category": "reference-layers", "shelves": ["reference-layers"],
            "summary": f"Full Admin: every admin level (ADM{levels[0]} to ADM{levels[-1]}) of every country, in one install.",
            "description": "Installs the level packages " + ", ".join(f"hydra/admin-{n}" for n in levels) + " and holds no data of its own.",
            "tags": ["boundaries", "admin", "geoboundaries", "bundle"], "licence": sorted({licence_name(r) for r in rows}),
            "attribution": ATTRIBUTION.format(n="<n>"), "depends": [f"hydra/admin-{n}" for n in levels], "provides": {"geo": []}}


def _write_manifest(folder: Path, doc: dict) -> None:
    (folder / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")


def iso2_of() -> dict[str, str]:
    """ISO alpha-3 -> alpha-2 from the adm0 layer hydra ships."""
    import hydra.geo
    return registerpack._iso_codes((Path(hydra.geo.__file__).parent / "adm0.json.gz").read_bytes())


# ---- the build -------------------------------------------------------------------------------------------
def build(levels, countries, cache: Path, out: Path, full_res=False, fetch=True, say=print) -> list[Path]:
    rows = listing(cache)
    sel = select(rows, levels, countries)
    iso2 = iso2_of()
    built, used = [], []
    for n in levels:
        by = sel[n]
        docs, got = [], []
        up = (sel.get(n - 1) or select(rows, (n - 1,), countries)[n - 1]) if n > 1 else {}
        for iso3, row in sorted(by.items()):
            f = cached(row, cache, full_res, fetch, say)
            if f is None:
                continue
            pf = cached(up[iso3], cache, full_res, False, say) if iso3 in up else None
            parents = parent_list(read_units(pf)) if pf is not None else None
            docs.append(shard(iso3, iso2.get(iso3, ""), n, read_units(f), parents))
            got.append(row)
        if not docs:
            say(f"ADM{n}: nothing in the cache or listed for these countries")
            continue
        folder = out / f"admin-{n}"
        if folder.exists():
            shutil.rmtree(folder)
        version = version_of(got)
        names = write_level(folder, n, docs, version)
        (folder / "geo" / f"boundaries-adm{n}" / "licences.yaml").write_text(
            yaml.safe_dump(licence_table([r for r in got if r["boundaryISO"] in names]), sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")
        _write_manifest(folder, manifest(n, [r for r in got if r["boundaryISO"] in names], version, len(names)))
        built.append(packages.build(folder, out / f"hydra-admin-{n}-{version}{packages.EXT}"))
        used += got
        say(f"ADM{n}: {len(names)} countries, {sum(len(d['features']) for d in docs):,} units -> {built[-1].name} ({built[-1].stat().st_size:,} bytes)")
    if built:
        folder = out / "admin-full"
        folder.mkdir(parents=True, exist_ok=True)
        lv = [n for n in levels if (out / f"admin-{n}").is_dir()]
        _write_manifest(folder, full_manifest(lv, used, version_of(used)))
        built.append(packages.build(folder, out / f"hydra-admin-full-{version_of(used)}{packages.EXT}"))
        say(f"Full Admin: depends on {', '.join(f'admin-{n}' for n in lv)} -> {built[-1].name}")
    return built


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--levels", default="1,2,3,4,5")
    ap.add_argument("--countries", default="", help="ISO3 codes, comma separated (default: every country listed)")
    ap.add_argument("--cache", type=Path, default=HERE / "cache")
    ap.add_argument("--out", type=Path, default=HERE / "pkg")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--measure", action="store_true", help="ask every file's size (HEAD requests) into cache/sizes.json")
    ap.add_argument("--full-res", action="store_true", help="the full-resolution files, not the simplified ones")
    ap.add_argument("--refresh-listing", action="store_true")
    ap.add_argument("--offline", action="store_true", help="never fetch a file: build from what the cache holds")
    a = ap.parse_args(argv)
    levels = [int(x) for x in a.levels.split(",") if x.strip()]
    countries = [c for c in a.countries.split(",") if c.strip()] or None
    rows = listing(a.cache, a.refresh_listing)
    if a.measure:
        measure(rows, a.cache)
    if a.dry_run or a.measure:
        dry_run(rows, levels, countries, a.cache, a.full_res)
        return 0
    build(levels, countries, a.cache, a.out, a.full_res, not a.offline)
    return 0


if __name__ == "__main__":
    sys.exit(main())
