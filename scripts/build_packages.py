"""Build the packages hydra itself offers (Python, hydra importable).

    python scripts/build_packages.py standard-geo OUT [--from DIR]   hydra/standard-geo from the D13 critical layers
    python scripts/build_packages.py example-symbols OUT             example/symbols from shipped icons
    python scripts/build_packages.py themes OUT                      one theme package per theme hydra ships
    python scripts/build_packages.py archetypes OUT                  hydra/archetypes from the shipped defaults
    python scripts/build_packages.py context-kurdistan OUT [--from DIR]
                                                                     hydra/context-kurdistan: the Kurdistan Region's governorates
                                                                     and districts, cut from geoBoundaries (downloaded once, here)
    python scripts/build_packages.py icons OUT                       hydra/icons-lucide: every icon hydra ships
    python scripts/build_packages.py timeline-dossier OUT            hydra/timeline-dossier: a Timeline kit (wiki/timelinekit.py)
    python scripts/build_packages.py all OUT [--from DIR]            all of them, then OUT/index.yaml (a registry)
    python scripts/build_packages.py all hydra-git/src/hydra/registry --index
                                                                     rebuild the registry that ships inside Hydra: every
                                                                     package but standard-geo (its layers are ~16 MB), and
                                                                     only the .hydrapkg files and index.yaml are kept

`--from DIR` holds the packed layer files (adm0.json.gz, admin1.json.gz ...: what registerdata.fetch writes).
Without it each critical layer not already packed with hydra is downloaded and packed by registerdata.fetch.
OUT is the folder the .hydrapkg lands in (the package folder is made next to it under OUT/src/)."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

import yaml

from hydra.machine import packages
from hydra.geo import registerdata, shapes

THEME_BLURB = {
    "shore": "Warm paper white, teal links, a terracotta accent; rounded corners.",
    "dune": "Sand ground, forest-green links and a clay accent: the wiki's own look.",
    "tide": "Pale grey-blue ground with teal links; tighter corners.",
    "tan": "Parchment ground, brown links and a classic square layout.",
    "light": "Plain white, black text and blue links, as an encyclopedia page.",
    "nord": "Nord's arctic blues over a light snow ground, with its dark mode.",
    "solarized": "Solarized's cream ground and cyan-blue links, with its dark mode.",
}
FEATURED = ("hydra/standard-geo", "hydra/theme-nord")
ICONS = ["crown", "shield", "award", "anchor", "book-open"]
BADGES = {"hints": [
    {"match": {"schema": "Vessel"}, "set": {"badge": "anchor"}},
    {"match": {"schema": "Person", "titled": "(?i)king|queen|emperor"}, "set": {"badge": "crown"}},
]}


def standard_geo(out: Path, src: Path | None = None, say=print) -> Path:
    pkg = out / "src" / "standard-geo"
    shutil.rmtree(pkg, ignore_errors=True)
    (pkg / "geo").mkdir(parents=True)
    geo, lic, attr = [], {"CC0-1.0"}, []
    for layer, spec in registerdata.LAYERS.items():
        if not spec.get("critical"):
            continue
        f = (src / spec["file"]) if src and (src / spec["file"]).is_file() else registerdata.PACKAGED / spec["file"]
        if not f.is_file():
            f = registerdata.fetch(layer, pkg / "geo", say=say)
        else:
            shutil.copyfile(f, pkg / "geo" / spec["file"])
        geo.append({"layer": layer, "file": f"geo/{spec['file']}", "critical": True})
        lic.add("CC-BY-4.0" if "CC BY 4.0" in spec["licence"] else "CC0-1.0")
        if spec["attribution"] not in attr:
            attr.append(spec["attribution"])
    doc = {"name": "hydra/standard-geo", "version": "2026.11.0",
           "description": "Country outlines, regions, towns, populated places, airports and ports: what the Atlas needs to draw.",
           "summary": "Country outlines, regions, towns, places and transport: what the Atlas needs to draw.",
           "publisher": "Hydra", "category": "reference-layers", "tags": ["atlas", "boundaries", "critical"],
           "licence": sorted(lic), "attribution": "; ".join(attr), "depends": [], "provides": {"geo": geo}}
    (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return packages.build(pkg, out / "hydra-standard-geo-2026.11.0.hydrapkg")


def example_symbols(out: Path) -> Path:
    from hydra.archive import resources
    pkg = out / "src" / "symbols"
    shutil.rmtree(pkg, ignore_errors=True)
    (pkg / "icons").mkdir(parents=True)
    (pkg / "rules").mkdir()
    base = resources.TEMPLATE / ".hydra" / "resources" / "icons"
    for n in ICONS:
        shutil.copyfile(base / f"{n}.svg", pkg / "icons" / f"{n}.svg")
    shutil.copyfile(base / "LICENSE-lucide.txt", pkg / "icons" / "LICENSE-lucide.txt")
    (pkg / "rules" / "badges.yaml").write_text(yaml.safe_dump(BADGES, sort_keys=False), encoding="utf-8")
    doc = {"name": "example/symbols", "version": "1.0.0", "description": "Five Lucide icons (anchor, award, book-open, crown, shield) and badge rules: an anchor on vessels, a crown on people titled king, queen or emperor.",
           "summary": "Five icons and badge rules that mark vessels and titled people.", "publisher": "Hydra",
           "category": "symbology", "tags": ["badges", "icons"],
           "licence": ["ISC"], "attribution": "Lucide icons (ISC)",
           "provides": {"symbology": {"icons": "icons/", "badges": "rules/badges.yaml"}}}
    (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return packages.build(pkg, out / "example-symbols-1.0.0.hydrapkg")


def themes(out: Path) -> list[Path]:
    """One package per theme hydra ships: the built-in palettes (written out in full) and the example theme files."""
    from hydra.wiki import site
    from hydra.wiki.look import themes as T
    built = []
    for name in list(site.THEMES) + sorted(f.stem for f in T._shipped().glob("*.yaml")):
        pkg = out / "src" / f"theme-{name}"
        shutil.rmtree(pkg, ignore_errors=True)
        (pkg / "themes").mkdir(parents=True)
        shipped = T._shipped() / f"{name}.yaml"
        if shipped.is_file():
            shutil.copyfile(shipped, pkg / "themes" / f"{name}.yaml")
            doc = yaml.safe_load(shipped.read_text(encoding="utf-8"))
            lic, attr = ["MIT"], {"nord": "Nord palette by Arctic Ice Studio (MIT)",
                                  "solarized": "Solarized palette by Ethan Schoonover (MIT)"}[name]
            label = doc["label"]
        else:
            label, lic, attr = name.capitalize(), ["AGPL-3.0-only"], "Hydra"
            theme = {"label": label, "base": name, "light": dict(site.THEMES[name])}
            if name in site.DARK:
                theme["dark"] = dict(site.DARK[name])
            (pkg / "themes" / f"{name}.yaml").write_text(yaml.safe_dump(theme, sort_keys=False, width=200), encoding="utf-8")
        has_dark = name in site.DARK or bool(doc.get("dark") if shipped.is_file() else 0)
        doc = {"name": f"hydra/theme-{name}", "version": "1.0.0", "description": THEME_BLURB[name] + (" With a dark mode." if has_dark and "dark" not in THEME_BLURB[name] else ""),
               "summary": THEME_BLURB[name], "publisher": "Hydra", "category": "theme", "tags": ["colour", "light" if not has_dark else "light and dark"],
               "licence": lic, "attribution": attr, "provides": {"themes": [f"themes/{name}.yaml"]}}
        (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        built.append(packages.build(pkg, out / f"hydra-theme-{name}-1.0.0.hydrapkg"))
    return built


def archetypes(out: Path) -> Path:
    from hydra.shape import archetypes as A
    pkg = out / "src" / "archetypes"
    shutil.rmtree(pkg, ignore_errors=True)
    (pkg / "rules").mkdir(parents=True)
    shutil.copyfile(A.SHIPPED, pkg / "rules" / "archetypes.yaml")
    n = len(yaml.safe_load(A.SHIPPED.read_text(encoding="utf-8")))
    doc = {"name": "hydra/archetypes", "version": "1.0.1", "publisher": "Hydra", "category": "archetypes",
           "summary": f"The {n} archetypes Hydra ships: services, missions, bodies and the people around them.",
           "description": f"The {n} kinds of entry hydra measures an archive against, each with its icon, colour and signs.",
           "tags": ["archetypes", "classification"], "licence": ["MIT"], "attribution": "Hydra",
           "provides": {"archetypes": "rules/archetypes.yaml"}}
    (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return packages.build(pkg, out / "hydra-archetypes-1.0.1.hydrapkg")


DOSSIER = r"""# Dossier: a Timeline kit for archives of people, offices, holdings and deals (wiki/timelinekit.py).
# Each fact kind gets a colour and a look; Events are classed by what their title says; posts by their title.
kinds:
  Ownership:      {colour: "#3f9e7a", style: fill, icon: gem, shape: diamond}
  Directorship:   {colour: "#7f6bd1", style: hatch, icon: briefcase}
  Membership:     {colour: "#5c8fd6", style: dashed, icon: users}
  Employment:     {colour: "#c58a3c", style: outline, icon: briefcase-business}
  Representation: {colour: "#3fa3b5", style: thin, icon: globe}
  Occupancy:      {colour: "#c9a227", style: outline}
  Event:          {shape: dot}
events:
  - {label: Sale,                match: "\\b(sale|sold|sells)\\b",                                   shape: triangle, colour: "#d0663f", icon: tags}
  - {label: Purchase,            match: "\\b(purchase|acquisition|acquires|bought|buys|takeover)\\b",   shape: diamond,  colour: "#3f9e7a", icon: coins}
  - {label: Deal or contract,    match: "\\b(contract|agreement|deal|partnership|offer|signs?)\\b",     shape: square,   colour: "#5c8fd6", icon: heart-handshake}
  - {label: Transfer of shares,  match: "\\b(transfer|stake|shares|ipo|listing)\\b",                   shape: ring,     colour: "#8f7bd6", icon: move}
  - {label: Arrest or detention, match: "\\b(arrest|arrested|detain|detained|detention|purge)\\b",     shape: star,     colour: "#c0392b", icon: shield}
posts:
  - {label: Head of state,       match: "^(king|queen|emir|sultan|president|crown prince)\\b",          style: fill,    colour: "#c9a227", icon: crown}
  - {label: Minister,            match: "\\bminister\\b",                                              style: outline, colour: "#b98b2f", icon: building}
  - {label: Governor,            match: "\\b(governor|viceroy)\\b",                                    style: hatch,   colour: "#a07a2c", icon: map-pin}
  - {label: Diplomat,            match: "\\b(ambassador|envoy|consul)\\b",                             style: thin,    colour: "#3fa3b5", icon: globe}
  - {label: Military,            match: "\\b(commander|general|chief of staff|forces|guard)\\b",       style: dashed,  colour: "#8e6b4a", icon: swords}
"""


def timeline_dossier(out: Path) -> Path:
    pkg = out / "src" / "timeline-dossier"
    shutil.rmtree(pkg, ignore_errors=True)
    pkg.mkdir(parents=True)
    (pkg / "timeline.yaml").write_text(DOSSIER, encoding="utf-8")
    doc = {"name": "hydra/timeline-dossier", "version": "1.0.0", "publisher": "Hydra", "category": "timeline",
           "summary": "Dossier: the Timeline in the colours and marks of holdings, offices and deals.",
           "description": "Holdings as solid bars with a diamond start, directorships hatched, diplomatic posts as a line; "
                          "events marked by what they were: a sale, a purchase, a contract, a share transfer, an arrest.",
           "tags": ["timeline", "deals", "offices"], "licence": ["MIT"], "attribution": "Hydra",
           "provides": {"timeline": "timeline.yaml"}}
    (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return packages.build(pkg, out / "hydra-timeline-dossier-1.0.0.hydrapkg")


# geoBoundaries gbOpen, Iraq, release commit 9469f09 (built 2023-12-12). Each file is pinned by its sha256.
GB = "https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/gbOpen/IRQ/"
GB_PARTS = {"ADM1": (GB + "ADM1/geoBoundaries-IRQ-ADM1_simplified.geojson", "geoBoundaries-IRQ-ADM1_simplified.geojson", "SHA1",
                     "Wikimedia Commons, via geoBoundaries (CC0 1.0)"),
            "ADM2": (GB + "ADM2/geoBoundaries-IRQ-ADM2_simplified.geojson", "geoBoundaries-IRQ-ADM2_simplified.geojson", "SHA2",
                     "Iraq Central Statistics Office and OCHA Iraq, via geoBoundaries (CC BY 3.0 IGO)")}
PINS = {"SHA1": "f365400d024eea8aea70f8cef1af68e59cf4e9fcbc80538614d0180376ea3453",
        "SHA2": "ed266313714d84fcfffd2495d2c8150e93302e5193c8d294bbacc760b34cc7d1"}
KRG_ISO = {"IQ-DA", "IQ-AR", "IQ-SU"}          # the governorates geoBoundaries 2022 holds in the Region (Halabja is a district of Sulaymaniyah there)


def _pack_layer(path: Path, layer: str, version: str, licence: str, attribution: str, feats: list) -> None:
    doc = {"type": "FeatureCollection", "layer": layer, "version": version, "licence": licence, "attribution": attribution,
           "features": feats}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), 9, mtime=0))


def _round(g: dict) -> dict:
    def r(c):
        return [round(c[0], 3), round(c[1], 3)] if isinstance(c[0], (int, float)) else [r(x) for x in c]
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


def _dissolve(geoms: list) -> dict:
    """The outline of polygons that tile an area edge to edge (districts of one governorate): every edge two of them
    share is dropped and the rest is chained into rings. Shared edges must match vertex for vertex, as one source's
    districts do; anything else is refused rather than drawn wrong."""
    from collections import Counter, defaultdict
    segs = Counter()
    for g in geoms:
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            for ring in poly:
                for a, b in zip(ring, ring[1:]):
                    if a != b:
                        segs[frozenset((tuple(a), tuple(b)))] += 1
    nxt = defaultdict(list)
    for s, n in segs.items():
        if n == 1:
            a, b = tuple(s)
            nxt[a].append(b)
            nxt[b].append(a)
    if any(len(v) != 2 for v in nxt.values()):
        raise SystemExit("the districts do not meet edge to edge: cannot dissolve them into a governorate")
    rings, seen = [], set()
    for start in nxt:
        if start in seen:
            continue
        ring, prev, cur = [start], None, start
        while True:
            seen.add(cur)
            step = next(x for x in nxt[cur] if x != prev) if prev is not None else nxt[cur][0]
            prev, cur = cur, step
            if cur == start:
                break
            ring.append(cur)
        rings.append([list(x) for x in ring + [start]])

    def area(r):
        return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:])) / 2
    outers = []                                      # [outer ring (counter-clockwise), hole rings (clockwise)...]
    for r in sorted(rings, key=lambda r: -abs(area(r))):
        host = next((o for o in outers if shapes.contains({"type": "Polygon", "coordinates": [o[0]]}, r[0])), None)
        if host:
            host.append(r[::-1] if area(r) > 0 else r)
        else:
            outers.append([r if area(r) > 0 else r[::-1]])
    return {"type": "Polygon", "coordinates": outers[0]} if len(outers) == 1 else {"type": "MultiPolygon", "coordinates": outers}


def context_kurdistan(out: Path, src: Path | None = None, say=print) -> Path:
    """hydra/context-kurdistan: the governorates (ADM1) and districts (ADM2) of the Kurdistan Region, cut from the
    geoBoundaries Iraq files. Nothing is drawn by hand: a district is a source feature, kept or left out by where it lies;
    a governorate keeps its name and codes from the ADM1 file but its outline is its districts' dissolved, so the two
    layers share every edge (the ADM1 outlines are a coarser tracing that sits 1-10 km off the districts)."""
    raw = {}
    for lv, (url, name, pin, _) in GB_PARTS.items():
        f = src / name if src and (src / name).is_file() else None
        if f:
            data = f.read_bytes()
        else:
            say(f"downloading {name}")
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "hydra-build"}), timeout=120) as r:
                data = r.read()
        if hashlib.sha256(data).hexdigest() != PINS[pin]:
            raise SystemExit(f"{name}: not the pinned release (sha256 differs)")
        raw[lv] = json.loads(data.decode("utf-8"))
    gov = []
    for f in raw["ADM1"]["features"]:
        p = f["properties"]
        if p["shapeISO"] in KRG_ISO:
            g = _round(f["geometry"])
            gov.append({"type": "Feature", "geometry": g, "properties": {
                "key": f"geoboundaries:IRQ-ADM1-{p['shapeID']}", "keys": [f"geoboundaries:IRQ-ADM1-{p['shapeID']}", f"iso3166:{p['shapeISO']}"],
                "name": p["shapeName"], "level": "adm1", "placeType": "governorate", "within": ["iso3166:IQ"],
                "at": [round(c, 3) for c in shapes.centroid(g)]}})
    if len(gov) != len(KRG_ISO):
        raise SystemExit("the source lacks a governorate this package names")
    dis = []
    for f in raw["ADM2"]["features"]:
        p, g = f["properties"], _round(f["geometry"])
        c = shapes.centroid(g)
        parent = next((x for x in gov if shapes.contains(x["geometry"], c)), None)
        if not parent:
            continue
        dis.append({"type": "Feature", "geometry": g, "properties": {
            "key": f"geoboundaries:IRQ-ADM2-{p['shapeID']}", "name": p["shapeName"], "level": "adm2", "placeType": "district",
            "within": ["iso3166:IQ", parent["properties"]["key"]], "at": [round(x, 3) for x in c]}})
    for x in gov:
        g = _dissolve([d["geometry"] for d in dis if d["properties"]["within"][-1] == x["properties"]["key"]])
        x["geometry"], x["properties"]["at"] = g, [round(c, 3) for c in shapes.centroid(g)]
    pkg = out / "src" / "context-kurdistan"
    shutil.rmtree(pkg, ignore_errors=True)
    ver = "geoBoundaries gbOpen IRQ, release 9469f09 (2023-12-12)"
    _pack_layer(pkg / "geo" / "governorates.json.gz", "kurdistan-governorates", ver, "CC BY 3.0 IGO",
                GB_PARTS["ADM2"][3] + "; names and codes from Wikimedia Commons (CC0 1.0)", gov)
    _pack_layer(pkg / "geo" / "districts.json.gz", "kurdistan-districts", ver, "CC BY 3.0 IGO", GB_PARTS["ADM2"][3], dis)
    names = ", ".join(sorted(x["properties"]["name"] for x in gov))
    doc = {"name": "hydra/context-kurdistan", "version": "2023.12.1", "publisher": "Hydra", "category": "geographic-context",
           "summary": "Kurdistan Region subnational geometries: governorates and districts.",
           "description": f"The governorates ({names}) and {len(dis)} districts of the Kurdistan Region of Iraq, cut from geoBoundaries. "
                          "Installed, they sit on the Atlas as a quiet context layer and answer geo_resolve and geo_query for this archive.",
           "tags": ["atlas", "boundaries", "iraq", "kurdistan"], "licence": ["CC-BY-3.0-IGO", "CC0-1.0"],
           "attribution": "geoBoundaries (William & Mary geoLab), release gbOpen 9469f09: districts from the Iraq Central Statistics Office and OCHA Iraq (CC BY 3.0 IGO), "
                          "governorates dissolved from them, with names and codes from Wikimedia Commons (CC0 1.0).",
           "depends": [], "provides": {"geo": [{"layer": "kurdistan-governorates", "file": "geo/governorates.json.gz"},
                                               {"layer": "kurdistan-districts", "file": "geo/districts.json.gz"}]}}
    (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    say(f"{len(gov)} governorates, {len(dis)} districts")
    return packages.build(pkg, out / "hydra-context-kurdistan-2023.12.1.hydrapkg")


def icons_lucide(out: Path) -> Path:
    from hydra.archive import resources
    pkg = out / "src" / "icons-lucide"
    shutil.rmtree(pkg, ignore_errors=True)
    (pkg / "icons").mkdir(parents=True)
    base = resources.TEMPLATE / ".hydra" / "resources" / "icons"
    for f in sorted(base.iterdir()):
        if f.is_file() and f.stem != "wiki-w":                  # wiki-w is Hydra's own mark, not a Lucide icon
            shutil.copyfile(f, pkg / "icons" / f.name)
    n = len(list((pkg / "icons").glob("*.svg")))
    doc = {"name": "hydra/icons-lucide", "version": "1.0.0", "publisher": "Hydra", "category": "icons",
           "summary": "Lucide line icons: the ones Hydra draws its chips, badges and archetypes with.",
           "description": f"The {n} Lucide icons Hydra ships, as a set an archive can name and carry.",
           "tags": ["icons", "lucide"], "licence": ["ISC"], "attribution": "Lucide icons (ISC)",
           "provides": {"symbology": {"icons": "icons/"}}}
    (pkg / packages.MANIFEST).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return packages.build(pkg, out / "hydra-icons-lucide-1.0.0.hydrapkg")


def everything(out: Path, src: Path | None = None) -> Path:
    standard_geo(out, src)
    example_symbols(out)
    themes(out)
    context_kurdistan(out, src)
    icons_lucide(out)
    archetypes(out)
    timeline_dossier(out)
    return packages.write_index(out, featured=FEATURED)


def shipped(out: Path) -> Path:
    """Rebuild the registry that ships with Hydra into OUT: small packages only, no source folders, plus index.yaml."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        example_symbols(work)
        themes(work)
        context_kurdistan(work)
        icons_lucide(work)
        archetypes(work)
        timeline_dossier(work)
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("*" + packages.EXT):
            old.unlink()
        for f in work.glob("*" + packages.EXT):
            shutil.copyfile(f, out / f.name)
    return packages.write_index(out, featured=("hydra/theme-nord",))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("which", choices=("standard-geo", "example-symbols", "themes", "archetypes", "context-kurdistan", "icons", "timeline-dossier", "all"))
    ap.add_argument("out")
    ap.add_argument("--from", dest="src")
    ap.add_argument("--index", action="store_true", help="the built-in registry: rebuild everything small, skip standard-geo, keep only packages and index.yaml")
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.index:
        print(shipped(out))
        return 0
    out.mkdir(parents=True, exist_ok=True)
    src = Path(a.src) if a.src else None
    f = {"standard-geo": lambda: standard_geo(out, src), "example-symbols": lambda: example_symbols(out),
         "themes": lambda: themes(out), "archetypes": lambda: archetypes(out), "context-kurdistan": lambda: context_kurdistan(out, src),
         "icons": lambda: icons_lucide(out), "timeline-dossier": lambda: timeline_dossier(out),
         "all": lambda: everything(out, src)}[a.which]()
    print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
