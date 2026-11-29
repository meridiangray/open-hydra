"""draw.py — a shape drawn on the Atlas (or given by an agent) becomes a Feature and a GeoLink, previewed first.

    kinds(root)                    -> the archetypes that carry a geometry, and the plain point / line / area, as the Atlas lists them
    plan(root, data)               -> what `write` would do: lines, warnings, the records; nothing is written
    write(root, data, who)         -> the same, written (`data["confirm"]`), the archive rebuilt, a history step taken
    edit(root, feature, geometry, confirm, who)   a drawn shape for a Feature already there: its geometry is replaced
                                   (the old one stays in history, as `bind.transform` leaves it)

`data`: {entity | new, archetype?, kind?, geometry, name?, aspect?, confirm?}

    entity       an entry (H, key, record id or title); the drawing is linked to it
    new          {name, schema?}: a new entry of the archetype's first schema (RealEstate when drawn plain)
    archetype    an id of archetypes.yaml with a geometry: the geometry kind, `multi`, the OSM tag and the aspect come from it
    kind         point | line | area, without an archetype (the shape drawn must be of that kind; several allowed)
    geometry     GeoJSON, [lon, lat]; written as drawn (rings closed and wound, 7 decimals), `precision: drawn`
    name         the Feature's name (the entry's, when left out)
    aspect       the GeoLink role (a role of geo.yaml); the archetype's, else the entry type's first primary role

A new location is a point unless the archetype or the person says otherwise: this never boxes a point.
"""
from __future__ import annotations

from hydra.text import a as article

import json
from pathlib import Path

from hydra.api import mint
from hydra.shape import archetypes
from hydra.records import entities, scope
from hydra.schema import loader as hschema
from hydra.archive import collections_io, layout
from hydra.archive.history import store as history
from hydra.geo import bind, conf as gconf, shapes
from hydra.geo.query import GeoError, load


PRECISION = "drawn"
PLAIN = {"point": ("Point", "MultiPoint"), "line": ("LineString", "MultiLineString"), "area": ("Polygon", "MultiPolygon")}
KIND = {"polygon": "area"}                                    # an archetype says polygon; shapes.kind says area
SCHEMA = {"point": "RealEstate", "area": "RealEstate", "line": "Asset"}
DEFAULT_ROLE = "seat"                                         # an archetype's aspect when it names none


def kinds(root) -> dict:
    """What the Atlas offers under + Feature: the archetypes that carry a geometry, then plain point, line, area."""
    out = []
    for aid, d in archetypes.definitions(root).items():
        if d["geometry"]:
            out.append({"id": aid, "label": d["label"], "icon": d["icon"], "colour": d["colour"],
                        "kind": KIND.get(d["geometry"], d["geometry"]), "multi": d["multi"],
                        "aspect": d["aspect"] or DEFAULT_ROLE, "schema": d["schema"][0], "osm": _tags(d)})
    return {"archetypes": sorted(out, key=lambda x: x["label"]),
            "plain": [{"id": "", "kind": k, "label": {"point": "Point", "line": "Line", "area": "Area"}[k]}
                      for k in ("point", "line", "area")]}


def _tags(d: dict) -> list[str]:
    """`key=value` for each OSM tag with a value (`highway: "*"` names a family, not a tag a drawing carries)."""
    return [f"{k}={v}" for k, v in (d.get("osm") or {}).items() if v != "*"]


def _geometry(raw, want: str, multi: bool) -> dict:
    g, bad = shapes.parse(raw)
    if not g:
        raise GeoError(f"geometry: {bad}")
    g = shapes.fix(g)
    problems = shapes.problems(g)
    if problems:
        raise GeoError(f"geometry: {problems[0]}")
    if g["type"] not in PLAIN[want]:
        raise GeoError(f"draw {article(want)} (GeoJSON {' or '.join(PLAIN[want])}), not {article(g['type'])}")
    if g["type"].startswith("Multi") and not multi:
        raise GeoError(f"this takes one {want}, not several")
    if shapes.size(g) > bind.CAP:
        raise GeoError(f"the shape is {shapes.size(g) // 1024} KB, over the {bind.CAP // 1024} KB kept inline: "
                       "draw it with fewer points")
    return g


def _spec(root, data: dict) -> dict:
    aid = str(data.get("archetype") or "").strip()
    if aid:
        d = archetypes.definitions(root).get(aid)
        if not d:
            raise GeoError(f"no archetype '{aid}'")
        if not d["geometry"]:
            raise GeoError(f"{d['label']} carries no geometry: add `geometry: point | line | polygon` to its definition")
        return {"id": aid, "label": d["label"], "kind": KIND.get(d["geometry"], d["geometry"]), "multi": d["multi"],
                "role": d["aspect"] or DEFAULT_ROLE, "schema": d["schema"][0], "tags": _tags(d)}
    kind = str(data.get("kind") or "").strip()
    if kind not in PLAIN:
        raise GeoError("say what is drawn: an archetype, or kind point, line or area")
    return {"id": "", "label": kind.title(), "kind": kind, "multi": True, "role": None, "schema": SCHEMA[kind], "tags": []}


def plan(root, data: dict) -> dict:
    root = Path(root)
    bind.require_schema(root)
    if not isinstance(data, dict):
        raise GeoError("a drawing is {entity | new, archetype | kind, geometry, name?, aspect?}")
    spec = _spec(root, data)
    g = _geometry(data.get("geometry"), spec["kind"], spec["multi"])
    conf = gconf.load(root)
    new = data.get("new")
    if bool(new) == bool(data.get("entity")):
        raise GeoError("give the entry the drawing is linked to (entity), or a new one ({new: {name}}), not both")
    name = str(data.get("name") or (new or {}).get("name") or "").strip()
    out = {"archetype": spec["id"], "kind": spec["kind"], "feature": {"shape": g["type"], **bind._summary(g),
                                                                     "precision": PRECISION, "osmTag": spec["tags"]},
           "warnings": [], "lines": []}
    if new:
        if not isinstance(new, dict) or not str(new.get("name") or "").strip():
            raise GeoError("new: {name, schema?}: a new entry needs a name")
        schema = str(new.get("schema") or spec["schema"])
        hschema.load(root)
        if schema not in hschema.SCHEMA or hschema.is_a(schema, "Document"):
            raise GeoError(f"'{schema}' is not a kind of entry")
        role = str(data.get("aspect") or spec["role"] or (gconf.primary_roles(conf, schema) or ["location"])[0])
        out["entity"] = {"new": True, "name": str(new["name"]).strip(), "schema": schema}
        out["lines"].append(f"New entry: {out['entity']['name']} ({schema})" + (", added to the scope" if _scoped(root) else ""))
    else:
        m = load(root)
        eb = m.resolve(data["entity"], "entity")
        schema = m.pages[eb]["schema"]
        role = str(data.get("aspect") or spec["role"] or (gconf.primary_roles(conf, schema) or ["location"])[0])
        out["entity"] = {"body": eb, "title": m.title(eb), "schema": schema}
        out["entity"]["has_primary"] = bool((m.rows.get(eb) or {}).get("primary"))
        name = name or m.title(eb)
    if role not in conf["roles"]:
        raise GeoError(f"aspect '{role}' is not a role of geo.yaml ({', '.join(conf['roles'])})")
    if shapes.kind(g) not in conf["roles"][role]["shapes"]:
        out["warnings"].append(f"{role} takes {', '.join(conf['roles'][role]['shapes'])}; this is {shapes.kind(g)}")
    out.update(role=role, name=name)
    # drawn at an aspect its type does not draw by first (an airfield's `base`, a RealEstate): still the place it is drawn at
    # when it has no other; one that already has a main place keeps it
    out["primary"] = role not in gconf.primary_roles(conf, schema) and not out["entity"].get("has_primary")
    label = conf["roles"][role]["label"]
    what = {"point": "a point", "line": "a line", "area": "an area"}[shapes.kind(g)]
    pt = out["feature"]["centroid"]
    if data.get("move"):
        if new:
            raise GeoError("move: an existing entry")
        out["primary"] = True
        out["move"] = _move(m, eb, name, str(data.get("from") or ""), str(data.get("replace") or ""), shapes.kind(g))
        out["lines"].append(out["move"].pop("line"))
    out["lines"] += [f"{label}: {what} at {pt[1]:.4f}, {pt[0]:.4f}" + (f" ({out['feature']['area_text']})" if "area_text" in out["feature"] else ""),
                     "Drawn" + (": " + ", ".join(spec["tags"]) if spec["tags"] else "")]
    out["geometry"] = g
    return out


def _move(m, eb: str, name: str, frm: str, replace: str, kind: str) -> dict:
    """Move on a place that is not the entry's own Feature: the entry gets its own shape at the new spot and it becomes
    its place; the geo link it had (`replace`) goes, the place or source it named stays in the archive and in history."""
    row = m.rows.get(eb) or {}
    if replace and not any(replace in (s.get("records") or ()) for s in row.get("geolinks") or ()):
        raise GeoError("that geo link is not this entry's")
    was = m.title(frm) if frm in m.pages else "It"
    shape = {"point": "point", "line": "line", "area": "shape"}[kind]
    place = ((m.rows.get(frm) or {}).get("own") or {}).get("via") == "register"
    line = (f"{was} stays as a place; {name} gets its own {shape} here" if place
            else f"{name} gets its own {shape} here; the {shape} it was read from stays in history")
    return {"replace": replace or None, "line": line}


def _scoped(root) -> bool:
    return scope.active(scope.load(root))


def _bring_into_scope(root, record: str) -> None:
    """An archive whose scope names what it is about leaves a new entry out as context, and the Atlas draws no context: the
    entry is named in the scope's `include` (by its record id, so it holds through merges)."""
    import yaml
    f = Path(root) / layout.SCOPE
    doc = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}
    if not f.is_file():                                      # the shipped scope is not the archive's own: keep what it says
        conf = scope.load(root)
        doc = {"seeds": conf["seeds"], **({"exclude": conf["exclude"]} if conf["exclude"] else {})}
    doc["include"] = list(dict.fromkeys([*(doc.get("include") or []), record]))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("# .hydra/rules/scope.yaml — what this archive is about (see hydra's template for every key)\n"
                 + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _new_entry_id(root, e: dict, g: dict) -> str:
    """The id of a new entry drawn here: minted (api/mint.py: the code of its schema, `per-` for a Person, and ten random
    characters). The one exception is this same drawing confirmed again: a record of the geo collection with this name and
    schema, linked to the Feature this geometry makes, keeps its id, so the entry is not written twice."""
    recs = [r for r in collections_io.read(collections_io.path(root, bind.COLLECTION))[0] or [] if isinstance(r, dict)]
    local = lambda v: str(v).rpartition(":")[2]
    feature = f"fea-{bind._hash(bind._geometry({'geometry': g})[0])}"
    linked = {local(v) for r in recs if r.get("schema") == "GeoLink"
              and feature in {local(x) for x in (r.get("properties") or {}).get("location") or ()}
              for v in (r.get("properties") or {}).get("entity") or ()}
    same = [str(r["id"]) for r in recs if str(r.get("id")) in linked and r.get("schema") == e["schema"]
            and (r.get("properties") or {}).get("name") == [e["name"]]]
    return same[0] if same else mint.mint_id(e["schema"], {local(r.get("id")) for r in recs})


def _item(p: dict, entity: str) -> dict:
    return {"entity": entity, "role": p["role"], "name": p["name"], "primary": p["primary"],
            "location": {"geometry": p["geometry"], "precision": PRECISION,
                         **({"osmTag": p["feature"]["osmTag"]} if p["feature"]["osmTag"] else {})}}


def write(root, data: dict, who: str | None = None) -> dict:
    """A preview unless `data["confirm"]`; then the Feature and the GeoLink (and the new entry) are written."""
    root = Path(root)
    p = plan(root, data)
    shown = {k: v for k, v in p.items() if k != "geometry"}
    if not data.get("confirm"):
        return {**shown, "written": 0}
    if p["entity"].get("new"):
        e = p["entity"]
        rid = _new_entry_id(root, e, p["geometry"])
        collections_io.upsert(root, bind.COLLECTION, [{"id": rid, "schema": e["schema"], "properties": {"name": [e["name"]]}}])
        bind._rebuild(root)
        if _scoped(root):
            m = load(root)
            _bring_into_scope(root, bind._record_of(m, m.resolve(rid)))       # the record id as links name it: `<prefix>:<id>`
        entity = rid
    else:
        entities.keep(root, p["entity"]["body"], by="draw")      # a primary choice may be kept under it (geo-H)
        entity = p["entity"]["body"]
    done = bind.site(root, [_item(p, entity)], confirm=True, who=who)
    if done["errors"]:
        raise GeoError(done["errors"][0]["error"])
    row = done["geolinks"][0]
    if p.get("move"):
        if p["move"]["replace"]:
            bind.edit_geolink(root, p["move"]["replace"], {"remove": True}, confirm=True, who=who)
        m = load(root)
        fb = row["location"]["body"] or bind._body_of_record(m, row["location"]["record"])
        if fb:
            bind.set_primary(root, entity, [fb], confirm=True, who=who)       # the new shape is the place, not the old one
        row["primary_after"] = [{"location": x["location"]} for x in (load(root).rows.get(entity) or {}).get("primary") or ()]
    return {**shown, "written": done["written"], "snapshot": done.get("snapshot"), "geolink": row["geolink"], "body": row["entity"]["body"],
            "feature_record": row["location"]["record"], "primary": row.get("primary_after") or []}


def edit(root, feature, geometry, confirm: bool = False, who: str | None = None) -> dict:
    """A Feature's drawn geometry replaced with the new one (a Feature of the same kind; the old stays in history)."""
    root = Path(root)
    m = load(root)
    fb = m.resolve(feature, "feature")
    if m.pages[fb]["schema"] != "Feature" or fb not in m.own:
        raise GeoError(f"{m.title(fb)} holds no geometry of its own to redraw")
    via = ((m.rows.get(fb) or {}).get("own") or {}).get("via")
    if via not in ("geometry", "coordinates"):
        raise GeoError(f"{m.title(fb)} is read from {via}, not drawn here")
    old = m.own[fb]
    kind = shapes.kind(old)
    g = _geometry(geometry, kind, True)
    rid = bind._record_of(m, fb)
    name, rec = bind._one_record(root, rid, "Feature")
    out = {"feature": {"body": fb, "title": m.title(fb)}, "kind": kind,
           "before": {"points": sum(1 for _ in shapes._positions(old)), **bind._summary(old)},
           "after": {"points": sum(1 for _ in shapes._positions(g)), **bind._summary(g)}}
    if not confirm:
        return {**out, "written": 0}
    new = json.loads(json.dumps(rec))
    props = new.setdefault("properties", {})
    props["geometry"] = [json.dumps(g, separators=(",", ":"))]
    props["precision"] = [PRECISION]
    for k in ("latitude", "longitude", "radius"):
        props.pop(k, None)
    collections_io.upsert(root, name, [new])
    bind._rebuild(root)
    snap = history.auto(root, f"geo: redrew {m.title(fb)}", who=who)
    return {**out, "written": 1, "snapshot": snap}
