"""ops.py — what an agent does with places beyond drawing: move, delete, summarise, and list the contexts.

    move(root, entity=|feature=, geometry=|delta_m=, confirm, who)  as the Atlas Move: redraw an own Feature in place, or
                                   give the entry its own point or copy at the new spot (through draw.edit / draw.write)
    delete(root, feature, confirm, who)    a drawn Feature and the GeoLinks that use it, removed (history keeps them)
    summarize(root, by, schema, tag, as_of)  entities counted per country, admin1 or a context's features
    contexts(root)                 the geographic-context packages of this archive: layers, feature counts, licence
"""
from __future__ import annotations

from pathlib import Path

from hydra.shape import archetypes
from hydra.machine import packages
from hydra.archive import collections_io
from hydra.archive.history import store as history
from hydra.geo import bind, draw, register, shapes
from hydra.geo.query import GeoError, _active, _is, load
from hydra.records import entities
from hydra.universe import review

DRAWN = ("geometry", "coordinates")
SKIP = ("Feature", "Place", "GeoLink")


def _own(m, body: str) -> dict:
    return (m.rows.get(body) or {}).get("own") or {}


def _publish(root, body: str, by: str) -> None:
    """A place's body before its shape changes: a primary-place choice names it in its value (geo-H), so a move keeps
    it (`entities.keep`). A delete stores nothing: it publishes the place it removes (`publish_one`), so the H stays in
    the table as an orphaned row and a choice still naming it is reported by `check` as on a dead body."""
    if by == "delete":
        review.publish_one(root, body, by=by)
    else:
        entities.keep(root, body, by=by)


def _target(geometry, delta_m, old: dict | None) -> dict:
    if (geometry is None) == (delta_m is None):
        raise GeoError("give the new place as `geometry` (GeoJSON) or as `delta_m` [metres east, metres north], not both")
    if geometry is not None:
        return geometry
    try:
        east, north = (float(x) for x in delta_m)
    except (TypeError, ValueError):
        raise GeoError("delta_m is [metres east, metres north], e.g. [0, 250] for 250 m north") from None
    if old is None:
        raise GeoError("there is no shape to shift")
    return shapes.shift(old, east, north)


def move(root, entity=None, feature=None, geometry=None, delta_m=None, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    if bool(entity) == bool(feature):
        raise GeoError("move one thing: an `entity` (its own place) or a `feature` (a drawn shape), not both")
    m = load(root)
    if feature:
        fb = m.resolve(feature, "feature")
        g = _target(geometry, delta_m, m.own.get(fb))
        if confirm:
            _publish(root, fb, "move")
        return {"mode": "redraw", **draw.edit(root, fb, g, confirm, who)}
    eb = m.resolve(entity, "entity")
    row = m.rows.get(eb) or {}
    prim = row.get("primary") or []
    if not prim:
        raise GeoError(f"{m.title(eb)} has no place to move: draw one with draw_feature")
    if len(prim) > 1:
        raise GeoError(f"{m.title(eb)} has {len(prim)} primary places; move one of its shapes with `feature` "
                       "(geo_locate lists them)")
    loc = prim[0]["location"]
    own = _own(m, loc)
    gs = m.geometries(loc) if loc != eb else m.geometries(eb)
    if not gs:
        raise GeoError(f"{m.title(eb)}'s place has no shape to move")
    old = gs[0][1]
    drawn_here = (m.rows.get(loc) or {}).get("schema") == "Feature" and own.get("via") in DRAWN
    if drawn_here and not (old["type"] == "Point" and own.get("precision") == "approximate"):
        g = _target(geometry, delta_m, old)
        if confirm:
            _publish(root, loc, "move")
        return {"mode": "redraw", "entity": {"body": eb, "title": m.title(eb)}, **draw.edit(root, loc, g, confirm, who)}
    if old["type"] != "Point" and own.get("via") == "register":
        raise GeoError(f"{m.title(eb)} is placed at a register country or region, which is not moved: "
                       "draw its own shape with draw_feature")
    g = _target(geometry, delta_m, old)
    sit = next((s for s in row.get("geolinks") or () if s["location"] == loc and s.get("records")), None)
    data = {"entity": eb, "kind": shapes.kind(g), "geometry": g, "move": True, "from": loc, "confirm": confirm,
            **({"aspect": sit["role"], "replace": sit["records"][0]} if sit else {})}
    if not confirm:
        return {"mode": "own-copy", **draw.write(root, data, who)}
    with history.hold(root, f"geo: moved {m.title(eb)}", who) as h:
        out = draw.write(root, data, who)
    return {"mode": "own-copy", **out, "snapshot": h.snapshot}


def delete(root, feature, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    m = load(root)
    fb = m.resolve(feature, "feature")
    if m.pages[fb]["schema"] != "Feature" or fb not in m.own:
        raise GeoError(f"{m.title(fb)} holds no geometry of its own to delete")
    if _own(m, fb).get("via") not in DRAWN:
        raise GeoError(f"{m.title(fb)} is read from {_own(m, fb).get('via')}, not drawn here: only a drawn shape is deleted")
    users, rids = [], []
    for eb, row in m.rows.items():
        for s in row.get("geolinks") or ():
            if s["location"] == fb and s.get("records"):
                users.append({"body": eb, "title": m.title(eb), "role": s["role"], "records": s["records"]})
                rids += s["records"]
    out = {"feature": {"body": fb, "title": m.title(fb)}, "geolinks": users,
           "lines": [f"Delete {m.title(fb)} and {len(rids)} geo link(s)"] + [f"{u['title']} loses its {u['role']}" for u in users]}
    if not confirm:
        return {**out, "written": 0}
    _publish(root, fb, "delete")
    rec = bind._record_of(m, fb)
    for rid in rids:
        name, r = bind._one_record(root, rid, "GeoLink")
        collections_io.remove(root, name, [r["id"]])
    name, r = bind._one_record(root, rec, "Feature")
    collections_io.remove(root, name, [r["id"]])
    bind._rebuild(root)
    snap = history.auto(root, f"geo: deleted feature {m.title(fb)}", who=who)
    return {**out, "written": 1 + len(rids), "snapshot": snap}


# ---- contexts and summaries -----------------------------------------------------------------------

def contexts(root) -> list[dict]:
    """[{package, version, licence, layers: [{name, label, features, levels, attribution}]}] of the installed contexts."""
    meta = {p["name"]: p["manifest"] for p in packages.active(root)}
    out: dict[str, dict] = {}
    for c in packages.context(root):
        man = meta.get(c["package"]) or {}
        row = out.setdefault(c["package"], {"package": c["package"], "version": man.get("version"),
                                            "licence": man.get("licence"), "layers": []})
        lay = c["layer"]
        row["layers"].append({"name": c["name"], "label": c["label"], "features": len(lay.entries),
                              "levels": sorted({e["p"].get("level") for e in lay.entries if e["p"].get("level")}),
                              "attribution": lay.meta.get("attribution"), "licence": lay.meta.get("licence")})
    return list(out.values())


def _place_chain(m, store, locs: list[str]) -> list[dict]:
    """The register places a primary Place stands for, with the ones that hold it (country, region): from its keys."""
    for loc in locs:
        if (m.pages.get(loc) or {}).get("schema") != "Place":
            continue
        for key in (m.rows.get(loc) or {}).get("keys") or []:
            e = store.entry(key)
            if e:
                return [e] + [x for k in e.get("within") or () if (x := store.entry(k))]
    return []


def summarize(root, by: str, schema: str | None = None, tag: str | None = None, as_of: str | None = None,
              examples: int = 3, limit: int = 100) -> dict:
    root = Path(root)
    by = str(by or "")
    ctx = by[8:] if by.startswith("context:") else None
    if by not in ("country", "admin1") and not ctx:
        raise GeoError("by is country, admin1 or context:<name> (geo_contexts lists the names)")
    m = load(root)
    layers = []
    if ctx:
        layers = [c for c in packages.context(root) if ctx in (c["name"], c["package"])]
        if not layers:
            raise GeoError(f"no context '{ctx}' in this archive (geo_contexts lists them)")
    fitting = None
    if tag:
        defs = archetypes.definitions(root)
        if tag not in defs:
            raise GeoError(f"no archetype '{tag}' (archetypes: {', '.join(sorted(defs))})")
        fitting = {b for b, ids in archetypes.fits(archetypes.measure(root, m.pages, defs), defs).items() if tag in ids}
    store = register.store()
    counts: dict[str, dict] = {}
    seen = unplaced = 0
    for b, row in m.rows.items():
        if row["schema"] in SKIP or not row.get("in_scope", True):
            continue
        if schema and not _is(row["schema"], schema):
            continue
        if fitting is not None and b not in fitting:
            continue
        seen += 1
        prim = row.get("primary") or []
        if as_of:
            sit = {s["location"]: s for s in row.get("geolinks") or ()}
            prim = [p for p in prim if _active(sit.get(p["location"], {}), as_of)]
        locs = [p["location"] for p in prim]
        point = None
        for loc in locs:
            gs = m.geometries(loc) if loc != b else m.geometries(b)
            if gs:
                point = shapes.centroid(gs[0][1])
                break
        areas: dict[str, str] = {}
        if not ctx:
            want = "adm0" if by == "country" else "adm1"
            try:
                chain = _place_chain(m, store, locs)
                if not any(c["level"] == want for c in chain) and point:       # no primary Place: contain the point
                    chain = bind._with_context(root, store.contains(point), point)
            except register.RegisterError as e:
                raise GeoError(str(e)) from None
            areas = {c["key"]: c["name"] for c in chain if c["level"] == want}
        elif point:
            for c in layers:
                for e in c["layer"].entries:
                    w, s, east, n = e["box"]
                    if w <= point[0] <= east and s <= point[1] <= n and shapes.contains(e["g"], point):
                        areas[e["p"]["key"]] = e["p"]["name"]
        if not areas:
            unplaced += 1
            continue
        for k, name in areas.items():
            a = counts.setdefault(k, {"key": k, "name": name, "count": 0, "examples": []})
            a["count"] += 1
            if len(a["examples"]) < examples:
                a["examples"].append({"body": b, "title": row["title"], "schema": row["schema"]})
    rows = sorted(counts.values(), key=lambda a: (-a["count"], a["name"].casefold()))
    return {"by": by, "areas": rows[:limit], "unplaced": unplaced, "entities": seen,
            **({"more": len(rows) - limit} if len(rows) > limit else {}), **({"as_of": as_of} if as_of else {})}
