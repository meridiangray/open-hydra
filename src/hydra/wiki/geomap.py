"""geomap.py — the Atlas (/atlas, also /map): where the archive's entries are, drawn over a basemap kept on this machine.

Read from the build's geo output (universe/.parsed/geo/, hydra/geo/located.py):

    an entry with a primary place     drawn at it: a point, a line or an area, its other geo links lighter
    an entry known only by a country  the country's outline from the machine's register (hydra/geo/register.py,
                                      served at /geo/register/adm0.json), shaded by how many entries it holds;
                                      Selected lists them. Without the register: a point at its label point
    /atlas#<body>                       opens on that entry

The column at the right filters as the Radial's and the Org Chart's do (types, collections, groups), and
by how an entry is known: an entry known only by its country is drawn there when its country is what it is
(a national body: a ministry, a state fund), and otherwise starts hidden: a company or a post whose record
says only "Saudi Arabia" has no place worth drawing, and the country would bury the ones that do. It also
switches the basemap's layers (roads, rail, airports, buildings, land use, labels, points of interest).
wiki.yaml:

    map:
      national: [PublicBody]            entry types whose country alone is worth drawing (schema or its label)
      hide: []                          entry types switched off at first
      lang: en                          the basemap's label language

The basemap (Protomaps vector tiles, fonts, sprites) comes from the live wiki's /geo/basemap and /geo/assets
routes, which read hydra/geo/basemap.py's store; the libraries from /geo/vendor (wiki/mapvendor.py).
assets/geomap.js draws it. The static site has no tile server, so it has no Atlas.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from hydra import layout
from hydra.geo import aspects as gaspects, conf as gconf, query, shapes
from hydra.wiki import flags, mapvendor, viewside, viewurl


_KEPT: tuple = (0.0, None, None)


def countries() -> dict[str, list]:
    """countries_now(), kept for 5 seconds: a page asks it once per country of every entry (the Labels page ~1,700
    times), and each asking looks for up to three files (AU3). A register installed meanwhile is seen 5 s later."""
    global _KEPT
    import os
    import time
    now, home = time.monotonic(), os.environ.get("HYDRA_REGISTER_DIR")      # what moves the register's home
    if _KEPT[1] is None or now - _KEPT[0] > 5 or _KEPT[2] != home:
        _KEPT = (now, countries_now(), home)
    return _KEPT[1]


def countries_now() -> dict[str, list]:
    """{iso code: [name, lon, lat]}: a country's name and where its label goes. A register installed on this machine
    (it may be newer) is read from its adm0 layer; the one hydra ships is the same Natural Earth source as
    geo/countries.json (12 KB), read instead: loading the 2.7 MB layer only to ask "is this a country" cost the first
    page of every session over a second."""
    from hydra.geo import register
    st = register.store()
    where = st._where("adm0")
    if (not where or where[1]) and _COUNTRIES.is_file():
        return _from_file()
    lay = st.layer("adm0")
    return _from_register(lay.path, lay.path.stat().st_mtime_ns) if lay else {}


_COUNTRIES = Path(__file__).resolve().parents[1] / "geo" / "countries.json"


@lru_cache(maxsize=2)
def _from_register(path, stamp) -> dict[str, list]:
    from hydra.geo import register
    lay = register.store().layer("adm0")
    return {e["p"]["key"].split(":", 1)[1].lower(): [e["p"]["name"], *e["p"]["at"]]
            for e in lay.entries if e["p"]["key"].startswith("iso3166:")}


@lru_cache(maxsize=1)
def _from_file() -> dict[str, list]:
    doc = json.loads(_COUNTRIES.read_text(encoding="utf-8"))
    return doc["countries"]


def _outlines() -> str | None:
    from hydra.geo import register
    return "/geo/register/adm0.json" if register.store().layer("adm0") else None


def _geo(wiki):
    """The geo output, read once per wiki (the wiki is made afresh after every rebuild)."""
    got = getattr(wiki, "_geo_model", None)
    if got is None:
        try:
            got = query.load(wiki.root) if (wiki.root / layout.GEO_PARSED / "located.jsonl").is_file() else False
        except query.GeoError:
            got = False
        wiki._geo_model = got
    return got or None


def placed(wiki, body: str) -> bool:
    """Is this entry on the map (a place of its own, or its country)?"""
    m = _geo(wiki)
    row = (m.rows.get(body) if m else None) or {}
    if row.get("primary"):
        return True
    known = countries()
    return any(c in known for c in row.get("countries") or ())


def _shape(g: dict, prec: str | None, radius) -> dict:
    """An approximate point is drawn as the circle it stands for."""
    if g["type"] == "Point" and prec == "approximate" and radius:
        try:
            return shapes.circle(g["coordinates"], float(radius))
        except (TypeError, ValueError):
            return g
    return g


def _movable(g: dict, own: dict, drawn_here: bool) -> str | None:
    """What Move does with this shape: "own" (its own drawn Feature: redrawn in place), "pt" (a point: the entry gets its
    own point), "copy" (a source's shape: the entry gets a copy), or nothing (a register country or region)."""
    if g["type"] == "Point":
        return "own" if drawn_here and own.get("precision") != "approximate" else "pt"
    if drawn_here:
        return "own"
    return None if own.get("via") == "register" else "copy"


def model(wiki, L) -> dict:
    m = _geo(wiki)
    feats, labels, ents, nodes, by_country = [], [], {}, {}, {}
    boxes = []
    cc_table = countries()
    from hydra.wiki import radial
    member, names = radial.memberships(wiki)
    national = set(_types(wiki, "national", NATIONAL))
    gc = gconf.load(wiki.root)
    flagged = set()
    for b, row in sorted((m.rows.items() if m else ())):
        if not row.get("in_scope", True) or b not in wiki.pages or row["schema"] in ("Feature", "Place"):
            continue
        prim = {x["location"] for x in row.get("primary") or ()}
        sits = [s for s in row.get("geolinks") or () if s.get("role") != "country"]
        drawn = 0
        for s in sits if prim else ():
            loc = s["location"]
            own = (m.rows.get(loc) or {}).get("own") or {}
            drawn_here = (m.rows.get(loc) or {}).get("schema") == "Feature" and own.get("via") in ("geometry", "coordinates")
            for _, g in (m.geometries(b) if loc == b else m.geometries(loc)):
                drawn += 1
                mv = _movable(g, own, drawn_here)
                feats.append({"type": "Feature", "geometry": _shape(g, own.get("precision"), own.get("radius")),
                              "properties": {"e": b, "s": row["schema"], "r": s["role"], "p": 1 if loc in prim else 0,
                                             "prec": own.get("precision") or "exact",
                                             **({"f": loc} if drawn_here else {}),          # a shape that can be redrawn
                                             **({"mv": mv, "loc": loc} if mv and loc in prim else {}),
                                             **({"at": g["coordinates"]} if mv == "pt" and loc in prim else {})}})
                if loc in prim:
                    boxes.append(shapes.bbox(g))
        codes = [c for c in row.get("countries") or () if c in cc_table]
        if drawn and row.get("centroid"):
            labels.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": row["centroid"]},
                           "properties": {"e": b, "t": wiki.title(b)}})
        elif not drawn and codes:
            for c in codes:
                by_country.setdefault(c, []).append(b)
        else:
            continue
        asp = gaspects.slots(m, row, gc)
        flagged.update(f["cc"] for a in asp for f in a["fill"] if f.get("cc"))
        ents[b] = {"t": wiki.title(b), "k": wiki.type_label(row["schema"]), "asp": asp,
                   "sit": [{"r": s["role"], "lt": s.get("title") or wiki.title(s["location"]), "self": s["location"] == b,
                            "p": 1 if s["location"] in prim else 0,
                            **({"f": s["from"]} if s.get("from") else {}), **({"to": s["to"]} if s.get("to") else {})}
                           for s in sits] if drawn else [],
                   "cc": codes if not drawn else [],
                   **({"nat": 1} if not drawn and (row["schema"] in national or wiki.type_label(row["schema"]) in national)
                      else {})}
        nodes[b] = {"s": row["schema"], "k": wiki.type_label(row["schema"]), **member(b)}
    for c in by_country:
        _, lon, lat = cc_table[c]
        boxes.append([lon, lat, lon, lat])
    return {"features": {"type": "FeatureCollection", "features": feats},
            "labels": {"type": "FeatureCollection", "features": labels},
            "countries": {c: {"t": cc_table[c][0], "at": cc_table[c][1:], "e": bs} for c, bs in sorted(by_country.items())},
            "entities": ents, "nodes": nodes, "bbox": shapes.bbox_union(boxes),
            "sets": names(), "conf": {"hide": _hide(wiki), "hide_links": []},
            "page": "e-{}.html" if L.static else "/e/{}",
            "roles": {k: v["label"] for k, v in _roles(wiki).items()},
            "edit": bool(wiki.writable and not L.static), "levels": gaspects.LEVEL_LABEL,
            "aspects": {s: gaspects.roles_for(gc, s) for s in sorted({e["s"] for e in nodes.values()})},
            "roleIcons": {r: gaspects.icon(gc, r) for r in gc["roles"]},
            "flags": {c: flags.img(c) for c in sorted(flagged) if flags.img(c)},
            "outlines": _outlines(),
            "contexts": _contexts(wiki),
            "reference": _reference(), "layers": _archive_layers(wiki),
            "draw": edit_kinds(wiki),
            "tiles": "/geo/basemap/{z}/{x}/{y}.mvt", "assets": "/geo/assets", "vendor": "/geo/vendor",
            "maxzoom": 15, "lang": str((wiki.conf.get("map") or {}).get("lang") or "en"), "attribution": _attribution()}


def _contexts(wiki) -> list:
    """The geographic-context layers of this archive's packages (hydra/packages.py context): drawn quietly under the entries."""
    from hydra import packages
    return [{"name": c["name"], "label": c["label"], "package": c["package"], "url": f"/geo/context/{c['name']}.json",
             "attribution": c["layer"].meta.get("attribution") or ""} for c in packages.context(wiki.root)] if wiki.root else []


def _reference() -> list:
    """L1: the register's fine levels this machine holds (drawn per view, from zoom `z`): [{id, label, z, tip}]."""
    from hydra.geo import register, registerdata
    store = register.store()
    try:
        have = store.reference_levels()
    except register.RegisterError:
        return []
    src = {"adm1": "boundaries", "adm2": "boundaries", "settlement": "settlements"}
    return [{"id": lv, "label": gaspects.LEVEL_LABEL[lv] + "s", "z": register.REFERENCE_ZOOM[lv],      # the attribution as status() gives it,
             "tip": f"{registerdata.LAYERS[src[lv]]['attribution']}"} for lv in have]                 # without status() sizing every file of the register


def _archive_layers(wiki) -> list:
    """L1: the GeoJSON layers added to this archive (hydra/geo/layers.py), drawn under the entries."""
    from hydra.geo import layers
    if not wiki.root:
        return []
    return [{**x, "url": f"/geo/layers/{x['id']}.json"} for x in layers.listing(wiki.root)]


def edit_kinds(wiki) -> dict | None:
    """What + Feature offers (hydra/geo/draw.py): none on a wiki that cannot write."""
    if not wiki.writable:
        return None
    from hydra.geo import draw
    return draw.kinds(wiki.root)


HIDE: list = []
NATIONAL = ["PublicBody"]


def _types(wiki, key: str, default: list) -> list:
    given = (wiki.conf.get("map") or {}).get(key, default)
    if not isinstance(given, list):
        raise ValueError(f"wiki.yaml map: {key} is a list of entry types")
    return [str(x) for x in given]


def _hide(wiki) -> list:
    return _types(wiki, "hide", HIDE)


def _roles(wiki) -> dict:
    from hydra.geo import conf
    return conf.load(wiki.root)["roles"]


def _attribution() -> str:
    from hydra.geo import basemap
    return basemap.ATTRIBUTION + (" · <a href='https://www.naturalearthdata.com' target=_blank rel=noopener>Natural Earth</a>"
                                  if _outlines() else "")


def render(wiki, L, query: dict | None = None) -> str:
    m = model(wiki, L)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    missing = ("<p class='meta geomap-missing'>Atlas libraries missing: run <code>python -m hydra.wiki.mapvendor</code>.</p>"
               if mapvendor.missing() else "")
    body = ("<h1>Atlas</h1>"
            + missing
            + "<div class='geomap vwrap'>" + viewside.tools(viewside.tool(wiki, "map-fit", "maximize", "Fit"))
            + "<div class='geomap-stage vstage' id=geomap-stage></div>" + viewside.html() + "</div>"
            "<link rel=stylesheet href='/geo/vendor/maplibre-gl.css'>"
            f"<script type=application/json id=geomap-data>{data}</script>"
            "<script type=importmap>" + json.dumps({"imports": {"terra-draw": "/geo/vendor/terra-draw.mjs"}}) + "</script>"
            + viewurl.tag(wiki, query)
            + viewside.script(wiki, L, sorted(m["nodes"]), "map") +
            "<script type=module src='/geo/geomap.js'></script>")
    return wiki.frame(L, "Atlas", body)
