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
says only "Saudi Arabia" has no place worth drawing, and the country would bury the ones that do. Its Layers tab
switches what is drawn: the basemap's roads, towns, boundaries and labels (Streets: its own parts), the archive's
countries and places, and any data added to the archive.
wiki.yaml:

    map:
      national: [PublicBody]            entry types whose country alone is worth drawing (schema or its label)
      hide: []                          entry types switched off at first
      lang: en                          the basemap's label language

The basemap is drawn from this machine's register, with no network: land and country lines from /geo/register/adm0.json,
regions, districts, towns and roads from /geo/atlas/<z>/<x>/<y>.mvt (hydra/geo/atlas.py), label glyphs from /geo/glyphs
(hydra/geo/basemap.py `glyph`). The Layers tab's Basemap choice (kept per reader) picks another: Streets (Protomaps:
/geo/basemap tiles, /geo/assets fonts and sprites), Satellite (/geo/imagery tiles, basemap.IMAGERY), Hybrid (both:
roads and labels over the imagery) or None; nothing but Atlas is asked of the network until the person picks it. The libraries come from /geo/vendor
(wiki/mapvendor.py). Under the water, once the register holds its `relief` layer (hydra/geo/relief.py: /geo/relief tiles), the Atlas lays Natural Earth's shaded
relief on the land. The bubble at the map's bottom left (Map: Shading, Basemap Hydra or Tiles, Relief) sets the country shading, the Basemap choice and the relief
per reader. assets/geomap.js draws it all, and assets/geotools.js is the rail's Tools tab (measuring and drawing).
The static site has no tile server, so it has no Atlas.
"""
from __future__ import annotations

import json

from hydra.machine import packages
from hydra.geo import aspects as gaspects, atlasstyle, conf as gconf, fit, shapes, register, registerdata, layers, basemap
from hydra.wiki.views import viewside, viewurl, radial
from hydra.wiki.look import assets, flags, icons, mapvendor


from hydra.geo.countries import _COUNTRIES, _KEPT, _from_file, _from_register, countries, countries_now  # noqa: F401  (moved to geo/countries.py)


def _outlines() -> str | None:
    return "/geo/register/adm0.json" if register.store().layer("adm0") else None


_geo = viewside.geo_model        # moved to viewside.py (site.py and viewcheck.py still ask geomap)


placed = viewside.placed         # moved to viewside.py (viewside's column data asks it; the other pages still ask geomap)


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
    member, names = radial.memberships(wiki)
    national = set(_types(wiki, "national", NATIONAL))
    gc = gconf.load(wiki.root)
    flagged = set()
    # geo-context: the places the build set against their source (geo/fit.py); the Atlas rings them, stroke only
    odd_at = {f["body"]: f for f in (m.findings if m else ()) if f.get("code") in (fit.STRONG, fit.SOFT) and f.get("body")}
    odd = {}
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
                                             **({"od": "w" if odd_at[loc]["code"] == fit.STRONG else "i"} if loc in odd_at else {}),
                                             **({"f": loc} if drawn_here else {}),          # a shape that can be redrawn
                                             **({"mv": mv, "loc": loc} if mv and loc in prim else {}),
                                             **({"at": g["coordinates"]} if mv == "pt" and loc in prim else {})}})
                if loc in prim:
                    boxes.append(shapes.bbox(g))
                    f = odd_at.get(loc)
                    if f and (b not in odd or f["code"] == fit.STRONG):
                        odd[b] = {"m": f["message"], "lv": "w" if f["code"] == fit.STRONG else "i", "p": loc,
                                  **({"alt": f["alternatives"]} if f.get("alternatives") else {})}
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
                   "geo": [{"r": s["role"], "lt": s.get("title") or wiki.title(s["location"]), "self": s["location"] == b,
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
    # the archive's own Places that are points (a town, a stated spot): drawn as place points under the entries
    places = [{"type": "Feature", "geometry": m.own[b], "properties": {"n": wiki.title(b)}}
              for b, row in sorted(m.rows.items() if m else ()) if row["schema"] == "Place"
              and b in wiki.pages and (m.own.get(b) or {}).get("type") == "Point"]
    return {"features": {"type": "FeatureCollection", "features": feats},
            "places": {"type": "FeatureCollection", "features": places},
            "labels": {"type": "FeatureCollection", "features": labels},
            "countries": {c: {"t": cc_table[c][0], "at": cc_table[c][1:], "e": bs} for c, bs in sorted(by_country.items())},
            "entities": ents, "nodes": nodes, "bbox": shapes.bbox_union(boxes),
            **({"odd": {b: v for b, v in odd.items() if b in ents}} if odd else {}),
            "sets": names(), "conf": {"hide": _hide(wiki), "hide_links": []},
            "page": "e-{}.html" if L.static else "/e/{}",
            "roles": {k: v["label"] for k, v in _roles(wiki).items()},
            "edit": bool(wiki.writable and not L.static), "levels": gaspects.LEVEL_LABEL,
            "aspects": {s: gaspects.roles_for(gc, s) for s in sorted({e["s"] for e in nodes.values()})},
            "roleIcons": {r: gaspects.icon(gc, r, atlasstyle.role_icons(wiki.root)) for r in gc["roles"]},
            "flags": {c: flags.img(c) for c in sorted(flagged) if flags.img(c)},
            "outlines": _outlines(),
            "contexts": _contexts(wiki),
            "layers": _archive_layers(wiki),
            "draw": edit_kinds(wiki),
            "toolIcons": _tool_icons(wiki), "kinds": _kinds(wiki), "archetypes": _archetypes(wiki),
            "tiles": "/geo/basemap/{z}/{x}/{y}.mvt", "assets": "/geo/assets", "vendor": "/geo/vendor",
            "maxzoom": 15, "lang": str((wiki.conf.get("map") or {}).get("lang") or "en"), "attribution": _attribution(),
            "credits": _credits(),
            "imagery": imagery(), "relief": relief_tiles(), "cached": "/geo/cached.json"}


def _contexts(wiki) -> list:
    """The geographic-context layers of this archive's packages (hydra/packages.py context): drawn quietly under the entries."""
    if not wiki.root:
        return []
    held = _containers(wiki.root)
    return [{"name": c["name"], "label": c["label"], "package": c["package"], "url": f"/geo/context/{c['name']}.json",
             "attribution": c["layer"].meta.get("attribution") or "", **({"container": held[c["package"]]} if c["package"] in held else {})}
            for c in packages.context(wiki.root)]


def _containers(root) -> dict:
    """{package name: the title of the container that holds it}: a container is an installed package that provides no files of its
    own and `depends` on others (hydra/admin-full over hydra/admin-1 ... 5). The Layers tab heads such a package's layers by its title."""
    out = {}
    for p in packages.active(root):
        m = p["manifest"]
        if m.get("depends") and not any((m.get("provides") or {}).values()):
            for d in m["depends"]:
                out.setdefault(d, str(m.get("title") or m["name"].split("/")[-1].replace("-", " ").capitalize()))
    return out


def _archive_layers(wiki) -> list:
    """L1: the GeoJSON layers added to this archive (hydra/geo/layers.py), drawn under the entries."""
    if not wiki.root:
        return []
    return [{**x, "url": f"/geo/layers/{x['id']}.json"} for x in layers.listing(wiki.root)]


edit_kinds = viewside.edit_kinds     # moved to viewside.py: what + Feature offers (hydra/geo/draw.py)


HIDE: list = []
NATIONAL = ["PublicBody"]


def _types(wiki, key: str, default: list) -> list:
    given = (wiki.conf.get("map") or {}).get(key, default)
    if not isinstance(given, list):
        raise ValueError(f"wiki.yaml map: {key} is a list of entry types")
    return [str(x) for x in given]


def _hide(wiki) -> list:
    return _types(wiki, "hide", HIDE)


_roles = viewside.geo_roles      # moved to viewside.py


def relief_tiles() -> dict | None:
    """The shaded relief (the register's `relief` layer, geo/relief.py) when it is installed: its tiles and depth, else None."""
    f = register.store().home / "relief" / "relief.json"
    if not f.is_file():
        return None
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
        return {"tiles": f"/geo/relief/{{z}}/{{x}}/{{y}}.png?v={doc['form']}-{doc['tiles']}", "maxzoom": int(doc["maxzoom"]),
                "attribution": registerdata.LAYERS["relief"]["attribution"]}
    except (OSError, ValueError, KeyError):
        return None


def imagery() -> dict:
    """The satellite imagery the Atlas and the Labels pop-up map draw under the register (Satellite, Hybrid): its tiles, depth and credit."""
    return {"tiles": "/geo/imagery/{z}/{x}/{y}.jpg", "maxzoom": basemap.IMAGERY["maxzoom"], "attribution": basemap.IMAGERY["attribution"]}


def _attribution() -> str:
    """The optional Protomaps layer's credit."""
    return basemap.ATTRIBUTION


# the Tools tab's icons, by the tool's id in assets/geotools.js TOOLS (and `close`): Tabler's, from hydra's own set, sent with the page.
# The one home of these names. A measured radius has no Tabler icon of its own, so Radius is radar-2.
TOOL_ICONS = {"distance": "tabler-ruler-measure", "area": "tabler-dimensions", "radius": "tabler-radar-2", "point": "tabler-point",
              "line": "tabler-line-dashed", "polygon": "tabler-polygon", "circle": "tabler-circle", "vertices": "tabler-vector-bezier-2",
              "move": "tabler-hand-move", "close": "x", "chev": "tabler-chevron-down", "check": "tabler-check"}


# the Layers tab's icons, by `l:` and the switch's id (assets/geomap.js): Tabler's, from hydra's own set
LAYER_ICONS = {"l:map": "tabler:adjustments", "l:atlas": "tabler:world-map", "l:streets": "tabler:map-2", "l:satellite": "tabler:satellite",
               "l:hybrid": "tabler:layers-intersect", "l:none": "tabler:map-off",
               "l:lakes": "tabler:droplet", "l:roads": "tabler:road", "l:towns": "tabler:building-community", "l:bounds": "tabler:border-style",
               "l:labels": "tabler:tag", "l:cached": "tabler:database",
               "l:countries": "tabler:flag", "l:disputed": "tabler:polygon", "l:places": "tabler:map-pin",
               "l:context": "tabler:border-outer", "l:layer": "tabler:stack-2",
               "l:p-roads": "tabler:road", "l:p-rail": "tabler:train", "l:p-air": "tabler:plane", "l:p-buildings": "tabler:building",
               "l:p-land": "tabler:trees", "l:p-labels": "tabler:tag", "l:p-pois": "tabler:building-monument"}


def _tool_icons(wiki) -> dict:
    """The tiles' icons: the Sketch tools' (TOOL_ICONS), then each GeoLink kind's, as `g:<kind>` (geo.yaml `kinds:` names the file)."""
    chosen = atlasstyle.kind_icons(wiki.root)              # the Atlas style package's icons come first
    kinds = {f"g:{k}": chosen.get(k) or d["icon"] for k, d in gconf.load(wiki.root)["kinds"].items()} if wiki.writable else {}
    new = {f"n:{a['id']}": a["icon"] for a in _archetypes(wiki)}
    return {k: s for k, n in {**TOOL_ICONS, **LAYER_ICONS, **kinds, **new}.items() if (s := icons.svg(wiki.root, n, 16))}


def _archetypes(wiki) -> list:
    """The New section's tiles: the archetypes that carry a `geometry` (archetypes.yaml, hydra/geo/draw.py kinds): none on a wiki that cannot write."""
    return (edit_kinds(wiki) or {}).get("archetypes", [])


def _kinds(wiki) -> dict:
    """The GeoLink kinds the Tools tab offers (geo.yaml `kinds:`): none on a wiki that cannot write, where a tile would do nothing."""
    if not wiki.writable:
        return {}
    keep = ("label", "tip", "group", "more", "form", "level", "roles", "shapes", "precision", "radius", "require", "draw", "schema", "arch")
    return {k: {x: d[x] for x in keep if d.get(x) not in (None, "", [], False)} for k, d in gconf.load(wiki.root)["kinds"].items()}


def _credits() -> dict:
    """The basemap's credits by source, as the register's layers give them: the countries, and the cut tiles."""
    L = registerdata.LAYERS
    return {"countries": L["adm0"]["attribution"], "atlas": " · ".join((L["boundaries"]["attribution"], L["settlements"]["attribution"]))}


def render(wiki, L, query: dict | None = None) -> str:
    m = model(wiki, L)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    missing = ("<p class='meta geomap-missing'>Atlas libraries missing: run <code>python -m hydra.wiki.look.mapvendor</code>.</p>"
               if mapvendor.missing() else "")
    body = ("<h1>Atlas</h1>"
            + missing
            + "<div class='geomap vwrap'>" + viewside.tools(viewside.tool(wiki, "map-fit", "maximize", "Fit"))
            + "<div class='geomap-stage vstage' id=geomap-stage></div>" + viewside.html() + "</div>"
            "<link rel=stylesheet href='/geo/vendor/maplibre-gl.css'>"
            f"<script type=application/json id=geomap-data>{data}</script>"
            "<script type=importmap>" + json.dumps({"imports": {"terra-draw": "/geo/vendor/terra-draw.mjs"}}) + "</script>"
            + viewurl.tag(wiki, query)
            + viewside.script(wiki, L, sorted(m["nodes"]), "map") + assets.tag("geopick.js") + assets.tag("geonew.js") + assets.tag("geotools.js") +
            assets.tag('geomap.js', module=True))
    return wiki.frame(L, "Atlas", body)
