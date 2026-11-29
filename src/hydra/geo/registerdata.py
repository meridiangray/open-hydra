"""registerdata.py — fetch and pack the register's layers (hydra/geo/register.py reads them).

Each layer is made of pinned downloads, each checked against its sha256, packed into a small gzipped GeoJSON
FeatureCollection: coordinates rounded to 3 decimals (about 100 m, finer than the source's scale), and only
the properties hydra reads. Kept free of hydra imports so setup.py can load it before the package exists:
the wheel build packs adm0 into hydra/geo/adm0.json.gz, so an installed hydra has country outlines offline.

    adm0         Natural Earth 1:10m map units + countries, v5.1.2   public domain   critical, packed with hydra
    admin1       Natural Earth 1:10m Admin 1 (ISO 3166-2 regions)    public domain   critical
    cities       GeoNames cities15000 (towns of 15,000 or more)      CC BY 4.0       critical
    places       Natural Earth 1:10m populated places                public domain   critical
    transport    Natural Earth 1:10m airports and ports              public domain   critical
    boundaries   geoBoundaries CGAZ ADM0-ADM2 (+ NE 1:10m Admin 1)   CC BY 4.0       about 1.35 GB to download
    settlements  GeoNames cities1000                                 CC BY 4.0       about 11 MB to download
    roads        Natural Earth 1:10m roads (a shapefile)             public domain   about 9 MB to download; the Atlas's roads
    lakes        Natural Earth 1:10m lakes + North America + Europe  public domain   about 3 MB to download; the Atlas's lakes
    rivers       Natural Earth 1:10m rivers + North America + Europe  public domain  about 6 MB to download; the Atlas's rivers
    relief       Natural Earth II with Shaded Relief, 1:50m (a raster)  public domain  about 42 MB to download; cut into tiles (relief.py), under the Atlas's water

`critical` is what the Atlas needs to draw and to place a name at all; the others install on demand. A layer with a
`file` is one packed file (read whole); `boundaries` and `settlements` are a folder of per-country shards, packed
by registerpack.py.

One ISO unit, one source. `iso3166:XX` is the country itself, built from the map units: metropolitan France
(mainland and Corsica; Guiana, Guadeloupe, Martinique, Mayotte, Reunion are their own units), the United Kingdom
as England, Wales, Scotland and Northern Ireland merged, and so on. A dependency (Bermuda, Guam, Jan Mayen,
Clipperton) is its own place with its own code, or a wikidata key when it has none, and `parent` names its
sovereign. The disputed areas (DISPUTED below) are each their own place with `disputed: true`, never given to
a side; Crimea is cut out of the map unit that holds it.

Each packed adm0 feature's properties:

    key    the id it is known by: "iso3166:SA", else "wikidata:Q…" (no ISO code: Somaliland, N. Cyprus)
    keys   every id it holds (iso3166, wikidata)
    name   its English name
    alt    other names it goes by (long, formal, other languages), for matching
    codes  ISO alpha-2 and alpha-3 codes
    at     Natural Earth's label point [lon, lat] (inside the shape): where a pin goes
    level  "adm0";  adminLevel  2 (OSM's admin_level for a country);  placeType  "country"
    parent the sovereign's key, for a dependency;   disputed  true;  claimedBy  [keys]
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PACKAGED = Path(__file__).parent

NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
NE_VERSION = "Natural Earth 5.1.2"
NE_LICENCE = "public domain"
NE_ATTRIBUTION = "Made with Natural Earth"
NE_PHYSICAL = "https://naciscdn.org/naturalearth/10m/physical/"
CGAZ = "https://github.com/wmgeolab/geoBoundaries/raw/8ce2700661a28ee944350e2b329bbabb58d2ff83/releaseData/CGAZ/"

# A part is (file name, url, sha256). Every download is checked against its pin; a file already there that matches is kept.
NE_ADM1 = ("ne_10m_admin_1_states_provinces.geojson", NE + "ne_10m_admin_1_states_provinces.geojson",
           "22d0e3ad85eb3e27f17cabf8ba2d50e554fbc27a87796ff891d958185da62fb5")
GEONAMES = "https://download.geonames.org/export/dump/"

LAYERS = {
    "adm0": {
        "label": "Countries and map units (Natural Earth 1:10m)",
        "version": NE_VERSION + ", 1:10m map units and countries",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "adm0.json.gz",
        "critical": True,
        "raw": {
            "units": ("ne_10m_admin_0_map_units.geojson", NE + "ne_10m_admin_0_map_units.geojson",
                      "57da82be755f4afccd8f3b14251bb2752f5df1395f47d2d86f817470c4a48862"),
            "countries": ("ne_10m_admin_0_countries.geojson", NE + "ne_10m_admin_0_countries.geojson",
                          "239eec57ac17f100a11e2536cffc56752c318b50ae765b0918ff7aab4ce8f255"),
        },
    },
    "admin1": {
        "label": "Regions, ISO 3166-2 (Natural Earth 1:10m Admin 1)",
        "version": NE_VERSION + ", 1:10m admin 1",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "admin1.json.gz",
        "critical": True,
        "raw": {"ne_adm1": NE_ADM1},
    },
    "cities": {
        "label": "Towns of 15,000 people or more (GeoNames cities15000)",
        "version": "GeoNames cities15000 (the dump of 2026-11-26, pinned)",
        "licence": "CC BY 4.0",
        "attribution": "GeoNames (CC BY 4.0)",
        "file": "cities.json.gz",
        "critical": True,
        # GeoNames rebuilds the file daily, so the kept copy is named for its dump: a later install reuses it
        # (a file there that matches its pin is kept) and only a new pin means a new download.
        "raw": {"cities": ("cities15000-2026-11-26.zip", GEONAMES + "cities15000.zip",
                           "ef92c9b4d801f1da959372f53d2f586517b704239ea0b8756045a3d804438779")},
    },
    "places": {
        "label": "Populated places with Wikidata ids (Natural Earth 1:10m)",
        "version": NE_VERSION + ", 1:10m populated places",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "places.json.gz",
        "critical": True,
        "raw": {"places": ("ne_10m_populated_places.geojson", NE + "ne_10m_populated_places.geojson",
                           "9b8e3de09048ef00dfc70357dbb9fa324493f214b5e0ae4daf1aa79a8d10116b")},
    },
    "transport": {
        "label": "Airports and ports (Natural Earth 1:10m)",
        "version": NE_VERSION + ", 1:10m airports and ports",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "transport.json.gz",
        "critical": True,
        "raw": {"airports": ("ne_10m_airports.geojson", NE + "ne_10m_airports.geojson",
                             "28892a892f670f1cf654c62253c6169fdc2504b92c956addb4ac8224f50cebe0"),
                "ports": ("ne_10m_ports.geojson", NE + "ne_10m_ports.geojson",
                          "c5a5028f5187a5e1b9fe7f0fab99804a8be7482099a2365d404fb7e9dd6b5457")},
    },
    "roads": {
        "label": "Major roads (Natural Earth 1:10m roads)",
        "version": NE_VERSION + ", 1:10m roads",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "roads.json.gz",
        "raw": {"roads": ("ne_10m_roads.zip", "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_roads.zip",
                          "880b235383a1e1ccf33f4ea6f82b6755a2ffbce07e3974e412b43e88fe954ae9")},
    },
    "lakes": {
        "label": "Lakes (Natural Earth 1:10m lakes, with its North America and Europe supplements)",
        "version": NE_VERSION + ", 1:10m lakes",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "lakes.json.gz",
        "raw": {"lakes": ("ne_10m_lakes.zip", NE_PHYSICAL + "ne_10m_lakes.zip",
                          "0803a06f9c3cb4671d89b68c48b142aad9366ba40f665245e12a913fbc61722a"),
                "north_america": ("ne_10m_lakes_north_america.zip", NE_PHYSICAL + "ne_10m_lakes_north_america.zip",
                                  "96c824a2f2646ea8b16fe6711f7906ba690788a547f51e391654c8e94271ffba"),
                "europe": ("ne_10m_lakes_europe.zip", NE_PHYSICAL + "ne_10m_lakes_europe.zip",
                           "c0b1f0da4dce6af3b27c49b3ed11a664d801ff3d140ca5b9814e7e85a35c1de1")},
    },
    "rivers": {
        "label": "Rivers (Natural Earth 1:10m rivers, with its North America and Europe supplements)",
        "version": NE_VERSION + ", 1:10m rivers",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "file": "rivers.json.gz",
        "raw": {"rivers": ("ne_10m_rivers_lake_centerlines.zip", NE_PHYSICAL + "ne_10m_rivers_lake_centerlines.zip",
                          "ded71b01870855ccfe19b51f2ec14c9bb48fae23c0e9f3c11974d426433b5c38"),
                "north_america": ("ne_10m_rivers_north_america.zip", NE_PHYSICAL + "ne_10m_rivers_north_america.zip",
                                  "7fbe85a2acbf1f3ef4361a16bb39677ad1ea86f888be1689f7a4caeafc7529e8"),
                "europe": ("ne_10m_rivers_europe.zip", NE_PHYSICAL + "ne_10m_rivers_europe.zip",
                           "c730ccb4cbe21c1f03d006de4032a0dc69ade342de941d10aa1facab59019dbf")},
    },
    "relief": {
        "label": "Shaded relief (Natural Earth II with Shaded Relief, 1:50m)",
        "version": NE_VERSION + ", 1:50m Natural Earth II with Shaded Relief",
        "licence": NE_LICENCE,
        "attribution": NE_ATTRIBUTION,
        "dir": "relief",
        "index": "relief.json",                  # what marks the layer installed: written last, by hydra/geo/relief.py
        "raw": {"relief": ("NE2_50M_SR.zip", "https://naciscdn.org/naturalearth/50m/raster/NE2_50M_SR.zip",
                           "0e9838cb3acb10ce4674b74a8f79bd5aae02e4b715185d54f018afaf4d9451f4")},
    },
    "boundaries": {
        "label": "Admin boundaries, countries to districts (geoBoundaries CGAZ)",
        "version": "geoBoundaries CGAZ 8ce2700; Natural Earth 5.1.2 Admin 1",
        "licence": "CC BY 4.0 (geoBoundaries); public domain (Natural Earth)",
        "attribution": "geoBoundaries (Runfola et al. 2020, CC BY 4.0); Natural Earth",
        "dir": "boundaries",
        "raw": {
            "ADM0": ("geoBoundariesCGAZ_ADM0.geojson", CGAZ + "geoBoundariesCGAZ_ADM0.geojson",
                     "5e97632703209f192d87724c3c02c3ed70eccec32ebddb605af9647002b65d67"),
            "ADM1": ("geoBoundariesCGAZ_ADM1.geojson", CGAZ + "geoBoundariesCGAZ_ADM1.geojson",
                     "d1a7905b9eeb6cdd61f391d811a07e36a74335bcd3cb72024c135d3d6e64b7bf"),
            "ADM2": ("geoBoundariesCGAZ_ADM2.geojson", CGAZ + "geoBoundariesCGAZ_ADM2.geojson",
                     "0bc1bc5dfc94101ac4a216084f1537dba10ce626e59d9c81fb82c1df004880f4"),
            "ne_adm1": NE_ADM1,
        },
    },
    "settlements": {
        "label": "Cities and towns of 1,000 people or more (GeoNames cities1000)",
        "version": "GeoNames cities1000 (updated daily; not pinned)",
        "licence": "CC BY 4.0",
        "attribution": "GeoNames (CC BY 4.0)",
        "dir": "settlements",
        "raw": {"cities": ("cities1000.zip", GEONAMES + "cities1000.zip", None)},
    },
}

# CGAZ's ADM0 has no shapeID and no ISO code for Kosovo (user-assigned XK).
UNIDENTIFIED = {"XKX": "XK"}

# ---- the units, and the disputed areas ------------------------------------------------------------------------
# A map unit of one of these kinds is never merged into the country it sits beside (Jan Mayen is not Norway,
# Clipperton is not France, a military base is not its host).
SEPARATE_TYPES = ("Dependency", "Lease", "Indeterminate", "Overlay")
NO_PARENT_TYPES = ("Lease", "Indeterminate", "Overlay")
NO_PARENT = ("iso3166:PS",)             # Natural Earth gives Palestine's sovereign as Israel: hydra takes no side

# Areas that more than one state claims, by Wikidata id. Each is its own place, flagged `disputed`, drawn
# neutrally and never folded into a side. `claimedBy` lists the claimants (ISO keys); the sovereign base areas
# are British by treaty and have no other claimant, but are not part of the Republic of Cyprus.
DISPUTED = {
    "Q9206745": {"claimedBy": []},                       # Dhekelia Cantonment (UK sovereign base area)
    "Q9143535": {"claimedBy": []},                       # Akrotiri (UK sovereign base area)
    "Q23681": {"claimedBy": ["iso3166:CY"]},             # Northern Cyprus
    "Q1246": {"claimedBy": ["iso3166:RS"]},              # Kosovo
    "Q6250": {"claimedBy": ["iso3166:MA"]},              # Western Sahara
    "Q34754": {"claimedBy": ["iso3166:SO"]},             # Somaliland
}
# Crimea has no map unit of its own: Natural Earth draws it as a part of Russia (a separate polygon, across the
# Kerch Strait). The part holding this point becomes the place, and leaves the unit it was cut from.
CRIMEA = {"wikidata": "Q7835", "name": "Crimea", "alt": ["Krym", "Autonomous Republic of Crimea"],
          "from": "RUS", "probe": [34.1, 44.95], "claimedBy": ["iso3166:UA", "iso3166:RU"]}

DECIMALS = 3
_NAMES = ("NAME_LONG", "FORMAL_EN", "NAME_ALT", "NAME_SORT", "BRK_NAME", "GEOUNIT", "SUBUNIT", "NAME_CIAWF")
_MERGED_NAMES = ("NAME_LONG", "FORMAL_EN", "NAME_ALT", "NAME_SORT", "NAME_CIAWF")      # a merged country is not its parts


def raw_name(layer: str, part: str) -> str:
    return LAYERS[layer]["raw"][part][0]


def _round(c, d=DECIMALS):
    return [_round(x, d) for x in c] if isinstance(c[0], list) else [round(c[0], d), round(c[1], d)]


def _code(v) -> str:
    v = str(v or "").strip()
    return "" if v in ("", "-99", "-1") else v


def _polys(g: dict) -> list:
    return g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]


def _span(polys: list) -> float:
    xs = [p[0] for poly in polys for p in poly[0]]
    ys = [p[1] for poly in polys for p in poly[0]]
    return max(max(xs) - min(xs), max(ys) - min(ys))


def _area(poly: list) -> float:
    """A polygon's planar area in square degrees (shoelace; holes subtracted): to rank parts, not to measure."""
    tot = 0.0
    for i, ring in enumerate(poly):
        a = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip((p[:2] for p in ring), (p[:2] for p in ring[1:])))) / 2
        tot += a if i == 0 else -a
    return tot


def _in_ring(pt, ring) -> bool:
    x, y, inside = pt[0], pt[1], False
    for (x1, y1), (x2, y2) in zip((p[:2] for p in ring), (p[:2] for p in ring[1:])):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _in_polys(pt, polys: list) -> bool:
    return any(_in_ring(pt, poly[0]) and not any(_in_ring(pt, h) for h in poly[1:]) for poly in polys)


def _geom(polys: list) -> dict:
    d = DECIMALS + 1 if _span(polys) < 0.5 else DECIMALS         # a small island keeps its shape
    if len(polys) == 1:
        return {"type": "Polygon", "coordinates": _round(polys[0], d)}
    return {"type": "MultiPolygon", "coordinates": _round(polys, d)}


def _alts(p: dict, name: str, fields) -> list:
    alt = []
    for k in (*fields, "NAME", *sorted(k for k in p if k.startswith("NAME_") and len(k) <= 8 and k != "NAME_EN")):
        v = str(p.get(k) or "").strip()
        if v and v != name and v not in alt and k != "NAME_LEN":
            alt.append(v)
    return alt


def pack_adm0(raw: bytes, countries: bytes | None = None) -> bytes:
    """Natural Earth map units (and, for richer names, the countries file) -> the packed layer: one place per ISO
    unit. Units that are one country (the four nations of the UK, Gaza and the West Bank, Zanzibar) are merged
    under its code; a dependency, a lease or a disputed area keeps a place of its own."""
    units = [f for f in json.loads(raw)["features"] if f.get("geometry")]
    cfeats = {}
    if countries:
        for f in json.loads(countries)["features"]:
            p = f["properties"]
            cfeats.setdefault((_code(p.get("ISO_A2_EH")), p.get("ADM0_A3")), f)

    crimea = None                                           # cut Crimea out of the unit holding it
    for f in units:
        p = f["properties"]
        if p.get("SU_A3") == CRIMEA["from"] and f["geometry"]["type"] == "MultiPolygon":
            parts = f["geometry"]["coordinates"]
            hit = [i for i, poly in enumerate(parts) if _in_polys(CRIMEA["probe"], [poly])]
            if hit:
                crimea = parts[hit[0]]
                f["geometry"] = {"type": "MultiPolygon", "coordinates": [x for i, x in enumerate(parts) if i != hit[0]]}

    by_iso: dict[str, dict] = {}                           # iso -> {adm0: [units]}
    for f in units:
        iso = _code(f["properties"].get("ISO_A2_EH"))
        if iso:
            by_iso.setdefault(iso, {}).setdefault(f["properties"].get("ADM0_A3"), []).append(f)
    owned = {}                                              # id(feature) -> (iso, [members])
    sovereign = {}                                          # a sovereign's name -> its iso key
    for iso, groups in by_iso.items():
        want = next((a for a, m in groups.items() if a == _code(m[0]["properties"].get("ISO_A3_EH"))),
                    max(groups, key=lambda a: len(groups[a])))
        members = groups[want]
        merge = [m for m in members if m["properties"].get("TYPE") not in SEPARATE_TYPES] or members
        for m in merge:
            owned[id(m)] = (iso, merge)
        for m in merge:
            if _code(m["properties"].get("ISO_A3_EH")) == m["properties"].get("ADM0_A3"):      # the country, not a part of one
                if m["properties"].get("ADMIN"):
                    sovereign.setdefault(m["properties"]["ADMIN"], f"iso3166:{iso}")

    out, seen = [], set()
    for f in units:
        p = f["properties"]
        if id(f) in owned:
            iso, members = owned[id(f)]
            if iso in seen:
                continue
            seen.add(iso)
        else:
            iso, members = "", [f]
        primary = max(members, key=lambda m: (m["properties"].get("SU_A3") == m["properties"].get("ADM0_A3"),
                                              max(_area(x) for x in _polys(m["geometry"]))))
        pp = primary["properties"]
        polys = [x for m in members for x in _polys(m["geometry"])]
        wd = _code(pp.get("WIKIDATAID")) if len(members) == 1 else ""
        cf = cfeats.get((iso, pp.get("ADM0_A3"))) if iso and len(members) > 1 else None
        if cf:
            wd = _code(cf["properties"].get("WIKIDATAID"))
        keys = ([f"iso3166:{iso}"] if iso else []) + ([f"wikidata:{wd}"] if wd else [])
        if not keys:
            continue
        if len(members) > 1:
            name = (cf or primary)["properties"].get("NAME_EN") or pp.get("ADMIN") or pp.get("NAME_EN")
            src, fields = (cf["properties"] if cf else pp), _MERGED_NAMES
        else:
            name = pp.get("NAME_EN") or pp.get("NAME")
            src, fields = pp, _NAMES
        at = [pp["LABEL_X"], pp["LABEL_Y"]]
        if cf and _in_polys([cf["properties"]["LABEL_X"], cf["properties"]["LABEL_Y"]], polys):
            at = [cf["properties"]["LABEL_X"], cf["properties"]["LABEL_Y"]]
        codes = [iso, _code(pp.get("ISO_A3_EH")) or pp.get("ADM0_A3")] if iso else []
        props = {"key": keys[0], "keys": keys, "name": name, "alt": _alts(src, name, fields), "codes": codes,
                 "at": [round(at[0], 4), round(at[1], 4)], "level": "adm0", "adminLevel": 2, "placeType": "country"}
        sov = sovereign.get(pp.get("SOVEREIGNT")) if pp.get("SOVEREIGNT") else None
        if sov and sov != keys[0] and pp.get("TYPE") not in NO_PARENT_TYPES and keys[0] not in NO_PARENT:
            props["parent"] = sov
        if wd in DISPUTED:
            props.update(disputed=True, claimedBy=DISPUTED[wd]["claimedBy"])
        twin = next((o for o in out if o["properties"]["key"] == keys[0]), None)
        if twin:                                            # two units with one id (the two halves of the Korean DMZ)
            twin["geometry"] = _geom(_polys(twin["geometry"]) + polys)
            continue
        out.append({"type": "Feature", "geometry": _geom(polys), "properties": props})
    if crimea:
        c = CRIMEA
        out.append({"type": "Feature", "geometry": _geom([crimea]),
                    "properties": {"key": f"wikidata:{c['wikidata']}", "keys": [f"wikidata:{c['wikidata']}"],
                                   "name": c["name"], "alt": c["alt"], "codes": [], "at": list(c["probe"]), "level": "adm0",
                                   "adminLevel": 2, "placeType": "country", "disputed": True,
                                   "claimedBy": c["claimedBy"]}})
    out.sort(key=lambda f: f["properties"]["key"])
    return _doc("adm0", out)


def _doc(layer: str, feats: list) -> bytes:
    spec = LAYERS[layer]
    doc = {"type": "FeatureCollection", "layer": layer, "version": spec["version"], "licence": spec["licence"],
           "attribution": spec["attribution"], "critical": bool(spec.get("critical")), "features": feats}
    return gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0)


def _alt_list(p: dict, name: str, keys) -> list:
    alt = []
    for k in keys:
        for v in str(p.get(k) or "").split("|"):
            v = v.strip()
            if v and v != name and v not in alt:
                alt.append(v)
    return alt


def pack_admin1(raw: bytes) -> bytes:
    """Natural Earth 1:10m admin 1 -> regions keyed by their ISO 3166-2 code (else Wikidata id)."""
    out = []
    for f in json.loads(raw)["features"]:
        p, g = f["properties"], f.get("geometry")
        if not g or g["type"] not in ("Polygon", "MultiPolygon"):
            continue
        code, wd = str(p.get("iso_3166_2") or ""), _code(p.get("wikidataid"))
        ok = re.fullmatch(r"[A-Z]{2}-[A-Z0-9]{1,3}", code) is not None
        keys = ([f"iso3166:{code}"] if ok else []) + ([f"wikidata:{wd}"] if wd.startswith("Q") else [])
        if not keys:
            continue
        name = p.get("name_en") or p.get("name")
        props = {"key": keys[0], "keys": keys, "name": name, "level": "adm1",
                 "alt": _alt_list(p, name, ("name", "name_alt", "name_local", "gn_name", "woe_name", "name_ar", "name_fr",
                                            "name_de", "name_es")),
                 "placeType": str(p.get("type_en") or "region").strip().lower() or "region",
                 "at": [round(float(p["longitude"]), 4), round(float(p["latitude"]), 4)]}
        if ok:
            props["within"] = [f"iso3166:{code.split('-')[0]}"]
        if code in ("UA-43", "UA-40"):                      # Crimea and Sevastopol: Natural Earth lists them under Russia
            props.update(disputed=True, within=[])
        out.append({"type": "Feature", "geometry": {"type": g["type"], "coordinates": _round(g["coordinates"], 3)},
                    "properties": props})
    out.sort(key=lambda f: f["properties"]["key"])
    return _doc("admin1", out)


def pack_cities(raw: bytes) -> bytes:
    """GeoNames cities15000 (zip) -> points keyed geonames:<id>."""
    out = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.endswith(".txt"))
        for line in io.TextIOWrapper(z.open(name), encoding="utf-8"):
            c = line.rstrip("\n").split("\t")
            if len(c) < 15 or c[6] != "P":
                continue
            alt = [a for a in dict.fromkeys([c[2], *c[3].split(",")]) if a and a != c[1] and len(a) <= 60][:12]
            pop = int(c[14] or 0)
            pt = [round(float(c[5]), 4), round(float(c[4]), 4)]
            out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": pt},
                        "properties": {"key": f"geonames:{c[0]}", "keys": [f"geonames:{c[0]}"], "name": c[1], "alt": alt,
                                       "level": "settlement", "featureCode": c[7], "population": pop,
                                       "placeType": "city" if c[7] in ("PPLC", "PPLA", "PPLA2") or pop >= 100000 else "town",
                                       "within": [f"iso3166:{c[8]}"] if c[8] else [], "at": pt}})
    out.sort(key=lambda f: f["properties"]["key"])
    return _doc("cities", out)


def pack_places(raw: bytes) -> bytes:
    """Natural Earth 1:10m populated places -> points keyed by Wikidata id, else GeoNames id."""
    out = []
    for f in json.loads(raw)["features"]:
        p, g = f["properties"], f["geometry"]
        wd, gn = _code(p.get("WIKIDATAID")), int(p.get("GEONAMESID") or 0)
        keys = ([f"wikidata:{wd}"] if wd.startswith("Q") else []) + ([f"geonames:{gn}"] if gn > 0 else [])
        if not keys or not g:
            continue
        name = p.get("NAME_EN") or p.get("NAME")
        iso = _code(p.get("ISO_A2_EH") or p.get("ISO_A2"))
        pt = [round(g["coordinates"][0], 4), round(g["coordinates"][1], 4)]
        out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": pt},
                    "properties": {"key": keys[0], "keys": keys, "name": name,
                                   "alt": _alt_list(p, name, ("NAME", "NAMEALT", "NAMEASCII")), "level": "settlement",
                                   "placeType": "capital" if p.get("ADM0CAP") == 1 else "city",
                                   "population": int(p.get("POP_MAX") or 0), "at": pt,
                                   "within": [f"iso3166:{iso}"] if iso else []}})
    out.sort(key=lambda f: f["properties"]["key"])
    return _doc("places", out)


def pack_transport(airports: bytes, ports: bytes) -> bytes:
    """Natural Earth 1:10m airports (keyed by Wikidata id, else IATA code) and ports (keyed naturalearth:<id>)."""
    out = []
    for kind, raw in (("airport", airports), ("port", ports)):
        for f in json.loads(raw)["features"]:
            p, g = f["properties"], f["geometry"]
            if not g or not p.get("name"):
                continue
            wd, iata = _code(p.get("wikidataid")), _code(p.get("iata_code"))
            keys = ([f"wikidata:{wd}"] if wd.startswith("Q") else []) + ([f"iata:{iata}"] if iata and kind == "airport" else []) \
                + ([f"naturalearth:{p['ne_id']}"] if p.get("ne_id") and not wd else [])
            if not keys:
                continue
            pt = [round(g["coordinates"][0], 4), round(g["coordinates"][1], 4)]
            name = p.get("name_en") or p["name"]
            out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": pt},
                        "properties": {"key": keys[0], "keys": keys, "name": name, "alt": _alt_list(p, name, ("name",)),
                                       "level": "poi", "placeType": kind, "at": pt}})
    out.sort(key=lambda f: f["properties"]["key"])
    return _doc("transport", out)


def pack_layer(layer: str, raw: Path) -> bytes:
    """A one-file layer's packed bytes, from its downloads in `raw`."""
    r = Path(raw)

    def read(part):
        return (r / raw_name(layer, part)).read_bytes()
    if layer == "adm0":
        return pack_adm0(read("units"), read("countries"))
    if layer == "admin1":
        return pack_admin1(read("ne_adm1"))
    if layer == "cities":
        return pack_cities(read("cities"))
    if layer == "places":
        return pack_places(read("places"))
    if layer == "transport":
        return pack_transport(read("airports"), read("ports"))
    if layer in ("roads", "lakes", "rivers"):
        from hydra.geo import registerpack  # lazy: cycle (registerpack imports this module; it is the shapefile reader)
        if layer == "roads":
            return registerpack.pack_roads(read("roads"))
        if layer == "rivers":
            return registerpack.pack_rivers(read("rivers"), read("north_america"), read("europe"))
        return registerpack.pack_lakes(read("lakes"), read("north_america"), read("europe"))
    raise KeyError(layer)


def download_raw(layer: str, raw: Path, say=print) -> None:
    """Every download a layer is packed from, into raw/; one already there and matching its pin is kept."""
    raw = Path(raw)
    raw.mkdir(parents=True, exist_ok=True)
    for part, (name, url, sha) in LAYERS[layer]["raw"].items():
        f = raw / name
        if f.is_file() and (sha is None or _sha256(f) == sha):
            continue
        say(f"  downloading {name}")
        tmp = f.with_name(name + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "hydra"})
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as out:
            while True:
                block = r.read(1 << 20)
                if not block:
                    break
                h.update(block)
                out.write(block)
        if sha and h.hexdigest() != sha:
            tmp.unlink()
            raise RuntimeError(f"{name}: the download does not match its pinned sha256")
        tmp.replace(f)


def fetch(layer: str, dest: Path, raw: Path | None = None, say=lambda *_: None) -> Path:
    """Download (into `raw`, else a temporary folder), check and pack one one-file layer into dest; -> the packed file."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    f = dest / LAYERS[layer]["file"]
    tmp = f.with_name(f.name + ".part")
    with tempfile.TemporaryDirectory() as tmpdir:
        raw = Path(raw) if raw else Path(tmpdir)
        download_raw(layer, raw, say=say)
        tmp.write_bytes(pack_layer(layer, raw))
    tmp.replace(f)
    return f


def _sha256(f: Path) -> str:
    h = hashlib.sha256()
    with open(f, "rb") as x:
        for block in iter(lambda: x.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


if __name__ == "__main__":
    print(fetch("adm0", PACKAGED))
