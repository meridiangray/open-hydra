"""query.py — asking where things are, from what the last build wrote (universe/.parsed/geo/).

    load(root)                       -> Model: the located rows, the geometries, the pages (current: entities.catalog)
    Model.resolve(ref)               -> a body: by H, key (osm:way/1, wikidata:Q…), record id or title
    Model.geometries(body)           -> [(body that has the shape, geometry)] the entity is drawn with
    locate(root, ref, as_of)         -> where one entity is: primary, geolinks, reach, members, containing places
    query(root, within=, near=, containing=, ...) -> the entities that match, nearest first
    measure(root, a, b=None)         -> distance between two; or one's area, length, extent
    report(root)                     -> coverage, findings, what is left to place

A date (`as_of`, `from`, `to`) is compared as written, to the precision given: "2000" holds a geo link
dated 1992–2021; "1990" does not.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from hydra.machine import packages
from hydra.records import entities, scope
from hydra.schema import loader as schema
from hydra.archive import layout, resources
from hydra.geo import fit, located, shapes


class GeoError(ValueError):
    """A question the data cannot answer as asked; the message says what to ask instead."""


@dataclass
class Model:
    root: Path
    rows: dict = field(default_factory=dict)          # body -> located row
    own: dict = field(default_factory=dict)           # body -> its own geometry
    pages: dict = field(default_factory=dict)         # body -> page
    findings: list = field(default_factory=list)
    _names: object = None

    def resolve(self, ref, kind: str | None = None) -> str:
        """`kind` settles a name several entities share: "entity" (not a geometry), "feature", "place"."""
        if isinstance(ref, dict):
            ref = ref.get("entity") or ref.get("place") or ref.get("feature") or ref.get("body") or ""
        ref = str(ref or "").strip()
        if not ref:
            raise GeoError("name an entity: its H, a key (wikidata:Q…, osm:way/…), a record id or its title")
        if ref in self.pages:
            return ref
        if self._names is None:
            self._names = scope._resolver(list(self.pages.values()))[0]
        got = sorted(self._names(ref))
        if not got:
            got = sorted(b for b, p in self.pages.items() if any(m.split("/", 1)[-1].split(":", 1)[-1] == ref
                                                                    for m in p.get("members") or ()))
        if not got:
            raise GeoError(f"no entity '{ref}' in the last build")
        if len(got) > 1 and kind:
            schema.ensure()
            fits = {"entity": lambda s: s != "Feature",
                    "feature": lambda s: s == "Feature",
                    "place": lambda s: s == "Place",
                    "location": lambda s: not schema.is_a(s, "Document")}[kind]
            narrowed = [b for b in got if fits(self.pages[b]["schema"])]
            if len(narrowed) == 1:
                got = narrowed
            elif kind == "location":
                places = [b for b in narrowed if self.pages[b]["schema"] == "Place"]
                if len(places) == 1:
                    got = places
        if len(got) > 1:
            raise GeoError(f"'{ref}' names {len(got)} entities: " + ", ".join(
                f"{self.title(b)} ({self.pages[b]['schema']}, {b})" for b in got[:8]) + "; give its H")
        return got[0]

    def title(self, b) -> str:
        return (self.pages.get(b) or {}).get("title") or b

    def geometries(self, body, depth=0, seen=()) -> list[tuple[str, dict]]:
        if body in self.own:
            return [(body, self.own[body])]
        row = self.rows.get(body)
        if not row or depth > 4 or body in seen:
            return []
        return [x for p in row.get("primary") or () if p["location"] != body
                for x in self.geometries(p["location"], depth + 1, (*seen, body))]

    def geolink_geometries(self, body) -> list[tuple[str, dict]]:
        row = self.rows.get(body) or {}
        out = []
        for s in row.get("geolinks") or ():
            if s.get("role") != "country":
                out += self.geometries(s["location"]) if s["location"] != body else self.geometries(body)
        return out


def load(root) -> Model:
    """The pages and the located places of the last build, made current first (`entities.catalog` rebuilds the pages,
    and `geo/` with them, when they are stale). The pages are the catalog's: read only."""
    root = Path(root)
    cat = entities.catalog(root)
    if not cat.report.get("pages_built"):
        raise GeoError(f"{root} has no pages build; build it first (hydra-ctl build, then universe build)")
    got = located.read(root)
    m = Model(root=root, rows=got["rows"], own=got["own"], pages=cat.pages, findings=got["findings"])
    # an Address borrowing a Feature's shape by osmId is drawn with that shape
    for b, r in m.rows.items():
        f = (r.get("own") or {}).get("feature")
        if f and f in m.own and b not in m.own:
            m.own[b] = m.own[f]
    return m


_KEPT: dict = {}                                   # root -> (the catalog it was read with, Model)


def load_kept(root) -> Model:
    """load(), shared while the catalog stands (one build: `geo/` is written with the pages): for readers that only
    read the model (an entry's Places tab and its Suggestions ask on every visit)."""
    root = Path(root)
    cat = entities.catalog(root)
    hit = _KEPT.get(str(root))
    if hit and hit[0] is cat:
        return hit[1]
    m = load(root)
    _KEPT[str(root)] = (cat, m)
    return m


def _active(item: dict, as_of: str | None) -> bool:
    if not as_of:
        return True
    a = str(as_of)
    f, t = str(item.get("from") or ""), str(item.get("to") or "")
    return (not f or f[:len(a)] <= a[:len(f)]) and (not t or t[:len(a)] >= a[:len(t)])


def _summary(g: dict) -> dict:
    k = shapes.kind(g)
    out = {"shape": k, "centroid": shapes.centroid(g), "bbox": [round(x, 6) for x in shapes.bbox(g)]}
    if k == "area":
        a = shapes.area_km2(g)
        out["area_km2"] = round(a, 4)
        out["area_ha"] = round(a * 100, 2)
    elif k == "line":
        out["length_km"] = round(shapes.length_km(g), 3)
    return out


def locate(root, ref, as_of: str | None = None) -> dict:
    m = load(root)
    b = m.resolve(ref)
    p = m.pages[b]
    row = m.rows.get(b) or {"primary": [], "how": None, "geolinks": []}
    prim = []
    for x in row.get("primary") or ():
        gs = m.geometries(x["location"]) if x["location"] != b else m.geometries(b)
        prim.append({**x, "title": m.title(x["location"]), **(_summary(gs[0][1]) if len(gs) == 1 else {
            "shapes": [_summary(g) for _, g in gs]})})
    sits = [s for s in row.get("geolinks") or () if _active(s, as_of)]
    reach = []
    for r in row.get("reach") or ():
        if not _active(r, as_of):
            continue
        gs = m.geometries(r["other"])
        reach.append({**r, **({"centroid": shapes.centroid(gs[0][1])} if gs else {})})
    return {"entity": {"body": b, "h": p.get("h"), "title": p["title"], "schema": p["schema"]},
            "primary": prim, "how": row.get("how"), "centroid": row.get("centroid"), "bbox": row.get("bbox"),
            "extent": row.get("extent"), "geolinks": sits, "reach": reach,
            "members": row.get("members") or [], "countries": row.get("countries") or [],
            "in": [{"body": x, "title": m.title(x)} for x in row.get("in") or ()],
            "own": row.get("own"), "keys": row.get("keys") or [],
            "findings": [f for f in m.findings if f.get("body") == b],
            **({"as_of": as_of} if as_of else {})}


def _area(m: Model, spec) -> list[dict]:
    """`within`: a bbox [w,s,e,n], {"bbox": …}, {"geometry": …}, or a place or entity (its area shapes)."""
    if isinstance(spec, list):
        spec = {"bbox": spec}
    if not isinstance(spec, dict):
        raise GeoError("within: a bbox [west, south, east, north], {geometry: …}, {place: …}, {context: name or key} or {entity: …}")
    if spec.get("bbox"):
        box = [float(x) for x in spec["bbox"]]
        if len(box) != 4 or box[0] > box[2] or box[1] > box[3]:
            raise GeoError("a bbox is [west, south, east, north], in degrees")
        return [shapes.bbox_polygon(box)]
    if spec.get("geometry"):
        g, bad = shapes.parse(spec["geometry"])
        if not g:
            raise GeoError(f"within.geometry: {bad}")
        if shapes.kind(g) != "area":
            raise GeoError("within needs an area; for a point or line, ask `near` with a distance")
        return [g]
    if spec.get("context"):                                        # a place of an installed geographic-context package
        got = [g for _, g in packages.context_find(m.root, spec["context"]) if shapes.kind(g) == "area"]
        if not got:
            raise GeoError(f"no context place {spec['context']!r} in this archive's packages (Bazaar: Geographic contexts)")
        return got
    b = m.resolve(spec)
    gs = [g for _, g in m.geometries(b) if shapes.kind(g) == "area"]
    if not gs:
        raise GeoError(f"{m.title(b)} has no area to search within"
                       + ("; it is a point: ask `near` with a distance" if m.geometries(b) else "; site it first"))
    return gs


def _point(m: Model, spec) -> list[float]:
    if isinstance(spec, (list, tuple)) and len(spec) >= 2:
        p = shapes.point(spec[1], spec[0])
        if not p:
            raise GeoError("a point is [longitude, latitude] (GeoJSON order)")
        return p["coordinates"]
    if isinstance(spec, dict) and spec.get("point"):
        return _point(m, spec["point"])
    b = m.resolve(spec)
    gs = m.geometries(b)
    if not gs:
        raise GeoError(f"{m.title(b)} has no place yet")
    return shapes.centroid(gs[0][1])


def query(root, within=None, near=None, containing=None, schema: str | None = None, role: str | None = None,
          via: str | None = None, primary_only: bool = True, as_of: str | None = None,
          include_context: bool | None = None, limit: int = 50, offset: int = 0) -> dict:
    """Entities whose place meets the question. Exactly one of:
        within      {bbox: [w,s,e,n]} | {geometry: …} | {place: …} | {entity: …}: a point inside, or a
                    line or area whose centre is inside
        near        {point: [lon, lat]} or {entity: …}, with km: the nearest part within km, nearest first
        containing  {point: [lon, lat]} or {entity: …}: the areas that hold that point (places included)
    `primary_only` (default) asks of each entity's primary places; false asks of every geolink. Places and
    geometries are context, left out unless `include_context` (or the question is `containing`)."""
    m = load(root)
    asked = [x for x in (within, near, containing) if x]
    if len(asked) != 1:
        raise GeoError("ask one of: within, near, containing")
    if include_context is None:
        include_context = bool(containing)
    hits = []
    if within:
        areas = _area(m, within)
        test = lambda g: (shapes.contains(a, shapes.centroid(g)) for a in areas)
        score = lambda g: 0.0 if any(test(g)) else None
    elif near:
        spec = dict(near) if isinstance(near, dict) else {"point": near}
        km = float(spec.pop("km", 0) or 0)
        if km <= 0:
            raise GeoError("near needs a distance: {point or entity, km}")
        centre = _point(m, spec)
        score = lambda g: (lambda d: d if d <= km else None)(shapes.nearest_km(centre, g))
    else:
        pt = _point(m, containing)
        score = lambda g: 0.0 if shapes.kind(g) == "area" and shapes.contains(g, pt) else None
    spec = asked[0]
    origin = None                                       # the entity the question is about is not its own answer
    if isinstance(spec, dict) and not any(spec.get(k) for k in ("point", "bbox", "geometry")):
        try:
            origin = m.resolve(spec)
        except GeoError:
            origin = None
    for b, row in m.rows.items():
        if b == origin:
            continue
        if not include_context and not row.get("in_scope", True):
            continue
        if schema and not _is(row["schema"], schema):
            continue
        if primary_only:
            gs = [(x, g) for x in row.get("primary") or ()
                  for _, g in (m.geometries(x["location"]) if x["location"] != b else m.geometries(b))]
        else:
            gs = [(s, g) for s in row.get("geolinks") or () if s.get("role") != "country" and _active(s, as_of)
                  for _, g in (m.geometries(s["location"]) if s["location"] != b else m.geometries(b))]
            if row["schema"] == "Feature" and b in m.own:
                gs.append(({"location": b, "role": "shape", "via": "geometry"}, m.own[b]))
        if role:
            gs = [(x, g) for x, g in gs if x.get("role") == role]
        if via:
            gs = [(x, g) for x, g in gs if x.get("via") == via]
        if as_of:
            sit = {s["location"]: s for s in row.get("geolinks") or ()}
            gs = [(x, g) for x, g in gs if _active(sit.get(x["location"], {}), as_of)]
        best = None
        for x, g in gs:
            d = score(g)
            if d is not None and (best is None or d < best[0]):
                best = (d, x, g)
        if best:
            d, x, g = best
            hits.append({"body": b, "title": row["title"], "schema": row["schema"], "role": x.get("role"),
                         "via": x.get("via"), "location": x["location"], "location_title": m.title(x["location"]),
                         "centroid": shapes.centroid(g), **({"km": round(d, 3)} if near else {})})
    hits.sort(key=lambda h: (h.get("km", 0), h["title"].casefold(), h["body"]))
    n = len(hits)
    return {"count": n, "results": hits[offset:offset + limit],
            **({"next_offset": offset + limit} if offset + limit < n else {})}


def _is(name: str, ancestor: str) -> bool:
    schema.ensure()
    return name == ancestor or (name in schema.SCHEMA and schema.is_a(name, ancestor))


def measure(root, a, b=None) -> dict:
    m = load(root)

    def shape_of(x):
        if isinstance(x, dict) and (x.get("type") or x.get("geometry")):
            g, bad = shapes.parse(x.get("geometry") or x)
            if not g:
                raise GeoError(bad)
            return "geometry", g
        if isinstance(x, (list, tuple)):
            return "point", {"type": "Point", "coordinates": _point(m, x)}
        body = m.resolve(x)
        gs = m.geometries(body)
        if not gs:
            raise GeoError(f"{m.title(body)} has no place yet")
        if len(gs) == 1:
            return m.title(body), gs[0][1]
        return m.title(body), {"type": "GeometryCollection", "geometries": [g for _, g in gs]}

    def parts(g):
        return g["geometries"] if g["type"] == "GeometryCollection" else [g]
    na, ga = shape_of(a)
    if b is None:
        out = {"of": na, "parts": [_summary(g) for g in parts(ga)]}
        areas = [p.get("area_km2", 0) for p in out["parts"]]
        if any(areas):
            out["area_km2"] = round(sum(areas), 4)
            out["area_ha"] = round(sum(areas) * 100, 2)
        out["bbox"] = shapes.bbox_union(shapes.bbox(g) for g in parts(ga))
        return out
    nb, gb = shape_of(b)
    ca = [shapes.centroid(g) for g in parts(ga)]
    cb = [shapes.centroid(g) for g in parts(gb)]
    centre = min(shapes.distance_km(x, y) for x in ca for y in cb)
    edge = min(min(shapes.nearest_km(x, g) for x in ca for g in parts(gb)),
               min(shapes.nearest_km(y, g) for y in cb for g in parts(ga)))
    return {"from": na, "to": nb, "km_centres": round(centre, 3), "km_nearest": round(edge, 3)}


PLACE_TEXT_PROPS = ("birthPlace", "address", "location", "registrationPort")


def place_references(root, body_filter: set[str] | None = None) -> list[dict]:
    """In-scope entities carrying unplaced geographic text fields (birthPlace, address,
    Event.location, registrationPort) that have no non-country GeoLink yet."""
    schema.ensure_for(Path(root))
    m = load(root)
    linked = {b for b, r in m.rows.items()
             if any(s.get("role") != "country" for s in r.get("geolinks") or ())}
    listed = {b: p for b, p in m.pages.items()
              if (p.get("scope") or {}).get("in", True)
              and p["schema"] not in ("Place", "Feature")
              and not schema.is_a(p["schema"], "Document")
              and (body_filter is None or b in body_filter)}
    by_rec = {}
    for b, p in listed.items():
        for mem in p.get("members") or ():
            if mem.startswith("self/"):
                by_rec[mem.split("/", 1)[1]] = b
    seen, out = set(), []
    for c in resources.read_jsonl_kept(Path(root) / layout.CLAIMS_JSONL):
        prop = c.get("prop")
        if prop not in PLACE_TEXT_PROPS:
            continue
        b = by_rec.get(c.get("record"))
        if not b or b in linked:
            continue
        val = str(c.get("value") or "").strip()
        if not val or (b, prop, val) in seen:
            continue
        seen.add((b, prop, val))
        out.append({"body": b, "h": listed[b].get("h"), "title": listed[b]["title"],
                    "schema": listed[b]["schema"], "prop": prop, "value": val,
                    "record": c.get("record"), "collection": c.get("collection")})
    out.sort(key=lambda r: (r["schema"], r["title"].casefold(), r["prop"], r["value"]))
    return out


def report(root, top: int = 25, include_entities: bool = False) -> dict:
    schema.ensure_for(Path(root))
    m = load(root)
    listed = [p for p in m.pages.values() if (p.get("scope") or {}).get("in", True)]
    by = {}
    country_only, nothing = [], []
    for p in listed:
        row = m.rows.get(p["body"]) or {}
        state = "primary" if row.get("primary") else "country only" if row.get("countries") else \
            "reach only" if row.get("reach") else "nothing"
        by.setdefault(p["schema"], Counter())[state] += 1
        if include_entities and p["schema"] not in ("Place", "Feature") and not schema.is_a(p["schema"], "Document"):
            item = {"body": p["body"], "h": p.get("h"), "title": p["title"], "schema": p["schema"]}
            if state == "country only":
                country_only.append({**item, "countries": row.get("countries") or []})
            elif state == "nothing":
                nothing.append(item)
    codes = Counter(f["code"] for f in m.findings)
    refs = place_references(root)
    out = {"coverage": {s: dict(c) for s, c in sorted(by.items())},
           "located": sum(1 for r in m.rows.values() if r.get("primary") and r.get("in_scope", True)),
           "places": sum(1 for p in m.pages.values() if p["schema"] == "Place"),
           "geometries": sum(1 for p in m.pages.values() if p["schema"] == "Feature"),
           "chosen": sum(1 for r in m.rows.values() if r.get("how") == "chosen"),
           "place_references": len(refs),
           "findings": dict(sorted(codes.items())),
           "first_findings": m.findings[:top]}
    flags = [f for f in m.findings if f["code"] in (fit.STRONG, fit.SOFT)]
    if flags:                                          # places set against their sources (geo/fit.py): all of them, not the top
        out["flags"] = flags
        asks = questions(root, flags, m)                # the strong ones as Review questions, ready for ask_person
        if asks:
            out["questions"] = asks
    if include_entities:
        out["country_only_entities"] = country_only
        out["unplaced_entities"] = nothing
        out["place_reference_items"] = refs
    return out


def record_of(m, body: str) -> str:
    """The record id a link from this archive names an entity by: its own record, as the build prefixes it."""
    mem = [x.split("/", 1)[1] for x in (m.pages[body].get("members") or ()) if x.startswith("self/")]
    if not mem:
        raise GeoError(f"{m.title(body)} has no record in this archive (only in another member); "
                       "save a record for it here first")
    return sorted(mem)[0]


def questions(root, flags: list[dict] | None = None, m=None) -> list[dict]:
    """The Review questions (`kind: place-fit`) for the strong flags of the last build (geo/fit.py), each option with
    its action (geo/bind.py `run_action`). Nothing is written: the caller asks (`ask_person`, with `confirm`)."""
    m = m or load(root)
    flags = [f for f in (flags if flags is not None else m.findings) if f.get("code") == fit.STRONG]
    out = []
    for f in flags:
        body = f["body"]
        try:
            rid = record_of(m, body)
        except Exception:
            continue
        opts, acts = [], {}
        for a in f.get("alternatives") or ():
            opts.append(a["where"][:200])
            acts[a["where"][:200]] = {"do": "repoint", "body": body, "key": a["key"]}
        keep_label = f"Keep {fit._cc_name(f['cc'])}"[:200]
        opts += [keep_label, "Not stated"]
        acts[keep_label] = {"do": "keep", "body": body}
        out.append({"question": f["message"] + " Which place does the source mean?", "records": [rid], "options": opts,
                    "actions": acts, "kind": "place-fit",
                    "suggestion": f"Point {f.get('title') or body} at {opts[0]}." if f.get("alternatives") else None})
    return out
