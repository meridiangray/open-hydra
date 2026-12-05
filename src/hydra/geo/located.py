"""located.py — where every entity is, worked out at universe build time; written to universe/.parsed/geo/.

Read from what the build already holds (the members' entities, the H clusters, the pages), never
stored on a record:

    own geometry   a Feature's `geometry` (or latitude/longitude); latitude/longitude on any other
                   entity (RealEstate, Address, Place...); an Address's `osmId` borrows the geometry
                   of the Feature holding that `osm:` key (linked, never merged); a Place with none,
                   holding a `geonames:`, `geoboundaries:` or `iso3166:` key, takes the outline (a town:
                   its point, approximate) from this machine's register (hydra/geo/register.py), via
                   "register": looked up by key, never copied into a record
    geolinks        recorded: GeoLink records (entity → location, role, dates)
                   derived (geo.yaml `derive:`): the entity's own coordinates (role location),
                   `addressEntity` (role per type: a company's address is its seat), `country` (the
                   Place holding that iso3166 key, as context: never primary)
    primary        a person's choice (verdict `geo-H-<body>: "<body>,<body>"`), else the first role in
                   geo.yaml `schemas.<Type>.primary` the entity has a located geo link for (all geo links of
                   that role); a Feature is its own primary. A location with no geometry of its own is
                   drawn by ITS primary (born → Taif → Taif's point), up to four steps.
    reach          relationships geo.yaml `reach:` names: the other end's primary, for this end's map

Output (deterministic: the same inputs give the same bytes):
    located.jsonl     one row per entity with any geography (see `row` below)
    features.geojson  every geometry an entity has of its own, once
    findings.json     what is wrong or missing (geo.invalid, geo.role-shape, geo.unknown-role, ...; geo.outlier and
                      geo.lone: a place set against its source's other places, geo/fit.py)
    profiles.json     where each source document's places are, by country and region (geo/fit.py), read by
                      `geo_resolve` and `site` without a build

    write(root, I, pages) -> {"located": n, "findings": n}
    read(root)            -> {"rows": {body: row}, "own": {id: geometry}, "findings": [...]}: what the last build wrote
    profiles(root)        -> profiles.json, {} when there is none

A reader asks `records.entities.catalog(root)` first: it rebuilds these with the pages when they are stale.
"""
from __future__ import annotations

from hydra.text import a as article

import json
import shutil
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from hydra.schema import keys as hkeys
from hydra.archive import io, layout, upstream
from hydra.geo import conf as gconf, fit, shapes, register
from hydra.review import verdicts as vd
from hydra.universe import hid, redirects

GEO_KEY = "geo-H-"                  # a person's choice of an entity's primary geometry: geo-H-<body>
DEPTH = 4                           # how far a location is followed to find its geometry
FAR_KM = 50                         # two primary places of one entity further apart than this: reported
COUNTRY_PROPS = ("country", "jurisdiction", "mainCountry", "flag")
CONTEXT = "country"                 # the role a `country` geo link is drawn as: context, never primary
REGISTER_KEYS = upstream.PLACES    # finest first: the key a Place's outline is read by


def choice_key(body: str) -> str:
    return GEO_KEY + body


def chosen(root) -> dict[str, list[str]]:
    """{entity body: [location bodies]} from every verdicts file: the primary geometries a person chose."""
    given, _ = vd.load(root)
    out = {}
    for k, v in given.items():
        if isinstance(k, str) and k.startswith(GEO_KEY) and isinstance(v, str):
            got = []
            for x in (x.strip() for x in v.split(",")):
                try:
                    got.append(hid.body(x) if x.startswith("H-") else x)
                except ValueError:
                    continue
            out[k[len(GEO_KEY):]] = list(dict.fromkeys(redirects.live(root, x) for x in got if x))
    return redirects.folded(root, out, redirects.first)     # a merged entry's choice, and a merged place, read where they live now


def _pin(o: dict | None, g: dict) -> list[float]:
    """Where a place is pinned: a register place's own label point, else the middle of its largest part, never the
    centroid of all its parts (a country's far islands pull that to sea). Other shapes: their centroid."""
    if not o or o.get("via") != "register":
        return shapes.centroid(g)
    if o.get("at"):
        return list(o["at"])
    if g["type"] == "MultiPolygon" and len(g["coordinates"]) > 1:
        g = max(({"type": "Polygon", "coordinates": c} for c in g["coordinates"]), key=shapes.area_km2)
    return shapes.centroid(g)


def _first(props: dict, p: str):
    v = props.get(p) or []
    return v[0] if v else None


def write(root, I, pages: list[dict], out=None) -> dict:
    """Write the located places. `out`: a folder to write them into (the universe build's new `.parsed/geo`, swapped in
    whole); none: this archive's `.parsed/geo`, rewritten file by file."""
    root = Path(root)
    model = compute(root, I, pages)
    own = out is None
    out = root / layout.GEO_PARSED if own else Path(out)
    files = {}
    if model["rows"] or model["findings"]:
        files = {"located.jsonl": "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in model["rows"]),
                 "features.geojson": json.dumps({"type": "FeatureCollection", "features": model["features"]},
                                                ensure_ascii=False, sort_keys=True),
                 "findings.json": json.dumps(model["findings"], ensure_ascii=False, indent=1, sort_keys=True)}
        if model.get("profiles"):                       # where each source's places are (geo/fit.py): read without a build
            files["profiles.json"] = json.dumps(model["profiles"], ensure_ascii=False, sort_keys=True)
    if own and out.exists():                            # files from an older write that this one does not make
        for f in out.iterdir():
            if f.name not in files:
                shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
        if not files:
            shutil.rmtree(out, ignore_errors=True)
    for name, text in files.items():
        io.write_atomic(out / name, text)
    return {"located": len(model["rows"]), "findings": len(model["findings"]) if files else 0}


def compute(root, I, pages: list[dict]) -> dict:
    conf = gconf.load(root)
    page = {p["body"]: p for p in pages}
    title = lambda b: (page.get(b) or {}).get("title") or b
    schema_of = lambda b: (page.get(b) or {}).get("schema") or ""
    live = [m for m in I.members if not m.problem]
    findings = [{"code": "geo.rules", "level": "warning", "message": f"{conf['file']}: {msg}"} for msg in conf["issues"]]

    def find(code, level, body=None, message=""):
        findings.append({"code": code, "level": level, **({"body": body, "title": title(body)} if body else {}),
                         "message": message})

    # ---- each entity's own properties, links resolved to bodies --------------------------------
    props: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    links: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for body, h in I.hs.items():
        if h.get("cluster") is None or body not in page:
            continue
        for er in I.clusters[h["cluster"]]:
            m, e = I.ents[er]
            sch = m.schemas.get(e["schema"]) or {}
            for p, vals in (e.get("properties") or {}).items():
                is_link = ((sch.get("props") or {}).get(p) or {}).get("type") == "entity"
                for v in vals:
                    if is_link:
                        b = I.link(m, v)
                        if b and b not in links[body][p]:
                            links[body][p].append(b)
                    elif v not in props[body][p]:
                        props[body][p].append(v)

    key_body = {}                                       # "osm:way/1" -> the body holding it
    for body, h in I.hs.items():
        for k in I.keys.get(h.get("cluster"), ()) if h.get("cluster") is not None else ():
            key_body.setdefault(k, body)
    keys_of = lambda b: I.keys.get((I.hs.get(b) or {}).get("cluster"), ()) or ()

    # ---- own geometry --------------------------------------------------------------------------
    own: dict[str, dict] = {}
    for body in sorted(props):
        pr = props[body]
        g = None
        for raw in pr.get("geometry") or []:
            g, bad = shapes.parse(raw)
            if g:
                break
            find("geo.invalid", "error", body, f"geometry: {bad}")
        via = "geometry"
        if g is None and pr.get("latitude") and pr.get("longitude"):
            g, via = shapes.point(_first(pr, "latitude"), _first(pr, "longitude")), "coordinates"
            if g is None:
                find("geo.invalid", "error", body,
                     f"latitude {_first(pr, 'latitude')}, longitude {_first(pr, 'longitude')} is not a place on Earth")
        if g:
            own[body] = {"geometry": g, "via": via, "precision": _first(pr, "precision") or "exact",
                         "radius": _first(pr, "radius")}
    for body in sorted(props):                          # an Address's osmId: the Feature holding that key
        if body in own:
            continue
        for oid in props[body].get("osmId") or []:
            fb = key_body.get(hkeys.text(I.keyconf, f"osm:{oid}") or "")
            if fb in own:
                own[body] = {**own[fb], "via": "osm", "feature": fb}
                break

    for body in sorted(props):                          # a Place known by key: its shape, kept in the archive (archive/upstream.py)
        if body in own or schema_of(body) != "Place":
            continue
        ks = sorted((k for k in keys_of(body) if k.split(":", 1)[0] in REGISTER_KEYS),
                    key=lambda k: REGISTER_KEYS.index(k.split(":", 1)[0]))
        if not ks:
            continue
        for k in ks:
            hit = upstream.entry(root, k)
            g = (hit or {}).get("shape")
            if g:
                town = hit["level"] == "settlement"
                own[body] = {"geometry": g, "via": "register", "key": hit["key"], "at": hit.get("at"),
                             "precision": "approximate" if town else "exact",
                             "radius": round(register.town_reach_km(hit.get("population") or 0) * 1000) if town else None}
                break

    for body in sorted(own):
        if schema_of(body) == "Feature":
            for k in keys_of(body):
                if k.startswith("wikidata:"):
                    find("geo.feature-key", "error", body,
                         f"a geometry holds {k}: a Q-id names the thing, not its shape. Put it on the entity, "
                         f"and keep OSM's wikidata= tag in osmTag")

    # ---- geo links ---------------------------------------------------------------------------------
    geolinks: dict[str, list[dict]] = defaultdict(list)
    for m in live:
        recs_of = defaultdict(list)
        for rid, sid in m.records.items():
            recs_of[sid].append(rid)
        for sid, e in m.entities.items():
            sch = m.schemas.get(e["schema"]) or {}
            if e["schema"] != "GeoLink" and "GeoLink" not in (sch.get("ancestors") or ()):
                continue
            pr = e.get("properties") or {}
            role = _first(pr, "role") or "location"
            ents = [(v, I.link(m, v)) for v in pr.get("entity") or []]
            locs = [(v, I.link(m, v)) for v in pr.get("location") or []]
            for v, b in ents + locs:
                if not b:
                    findings.append({"code": "geo.unlinked", "level": "warning", "record": sorted(recs_of[sid])[:1],
                                     "message": f"a geo link names '{v}', which is no record here"})
            for _, eb in ents:
                for _, lb in locs:
                    if eb and lb and eb != lb:
                        geolinks[eb].append({"location": lb, "role": role, "via": "geolink",
                                            "from": _first(pr, "startDate"), "to": _first(pr, "endDate"),
                                            "records": sorted(recs_of[sid]), "member": m.name})
            if role not in conf["roles"]:
                findings.append({"code": "geo.unknown-role", "level": "warning", "record": sorted(recs_of[sid])[:1],
                                 "message": f"role '{role}' is not in geo.yaml roles:"})

    iso_place = {}
    for k, b in key_body.items():
        if k.startswith("iso3166:"):
            iso_place[k.split(":", 1)[1].upper()] = b
    countries: dict[str, list[str]] = {}
    for body in sorted(props):
        sch = schema_of(body)
        if sch == "Feature":
            continue
        if body in own and conf["derive"]["coordinates"]:
            geolinks[body].append({"location": body, "role": "location", "via": own[body]["via"]})
        role = gconf.address_role(conf, sch)
        if role:
            for ab in links[body].get("addressEntity") or []:
                geolinks[body].append({"location": ab, "role": role, "via": "address"})
        codes = sorted({str(c).lower() for p in COUNTRY_PROPS for c in props[body].get(p) or [] if str(c).strip()})
        if codes:
            countries[body] = codes
            if conf["derive"]["country"]:
                for c in codes:
                    pb = iso_place.get(c.upper())
                    if pb and pb != body:
                        geolinks[body].append({"location": pb, "role": CONTEXT, "via": "country"})

    # ---- geometry of a location, primary of an entity -------------------------------------------
    picks = chosen(root)
    prim_memo: dict[str, tuple] = {}

    def geoms(body, depth=0, seen=()) -> list[tuple[str, dict]]:
        """[(body that has the shape, geometry)] a location is drawn with: its own, else its primary's."""
        if body in own:
            return [(body, own[body]["geometry"])]
        if depth >= DEPTH or body in seen:
            return []
        prim, _ = primary(body, depth + 1, (*seen, body))
        return [x for p in prim for x in geoms(p["location"], depth + 1, (*seen, body))]

    def primary(body, depth=0, seen=()) -> tuple[list[dict], str | None]:
        if body in prim_memo:
            return prim_memo[body]
        if schema_of(body) == "Feature":
            res = ([{"location": body, "role": "shape", "via": own[body]["via"]}], "own") if body in own else ([], None)
            prim_memo[body] = res
            return res
        mine = sorted(geolinks.get(body, ()), key=lambda s: (s["via"] != "geolink", s["location"]))
        res = ([], None)
        if body in picks:
            got = [next((s for s in mine if s["location"] == lb),
                        {"location": lb, "role": "chosen", "via": "chosen"}) for lb in picks[body]]
            got = [s for s in got if geoms(s["location"], depth, seen)]
            if got:
                res = ([{"location": s["location"], "role": s["role"], "via": s["via"]} for s in got], "chosen")
        if not res[0]:
            for role in gconf.primary_roles(conf, schema_of(body)):
                got = [s for s in mine if s["role"] == role and geoms(s["location"], depth, seen)]
                if got:
                    uniq = list(dict.fromkeys(s["location"] for s in got))
                    res = ([next({"location": lb, "role": role, "via": s["via"]} for s in got if s["location"] == lb)
                            for lb in uniq], "inferred")
                    break
        if depth == 0:
            prim_memo[body] = res
        return res

    # ---- rows -------------------------------------------------------------------------------------
    boxes: dict[int, tuple] = {}                        # one bbox per geometry, however many rows ask (it holds g, so the id stays its own)

    def bbox_of(g):
        if id(g) not in boxes:
            boxes[id(g)] = (g, shapes.bbox(g))
        return boxes[id(g)][1]

    edges = {}
    for m in live:
        for s, d in m.schemas.items():
            if d.get("edge") and s not in edges:
                edges[s] = d["edge"]
    bodies = sorted(set(own) | set(geolinks) | set(countries))
    rows, by_body = [], {}
    for body in bodies:
        prim, how = primary(body)
        pgb = [(b, g) for p in prim for b, g in geoms(p["location"])]
        pg = [g for _, g in pgb]
        sits = []
        for s in sorted(geolinks.get(body, ()), key=lambda s: (s["role"], s["location"], s.get("from") or "")):
            gs = geoms(s["location"])
            kinds = sorted({shapes.kind(g) for _, g in gs})
            sits.append({**{k: v for k, v in s.items() if v not in (None, [], "")},
                         "title": title(s["location"]), "schema": schema_of(s["location"]),
                         **({"shape": kinds} if kinds else {}),
                         "primary": any(p["location"] == s["location"] for p in prim)})
            role = conf["roles"].get(s["role"])
            if s["role"] == CONTEXT or s["via"] in ("coordinates", "geometry", "osm"):
                pass
            elif not gs:
                find("geo.no-geometry", "warning", body,
                     f"linked to {title(s['location'])} ({s['role']}), which has no geometry yet")
            elif role and any(k not in role["shapes"] for k in kinds):
                find("geo.role-shape", "warning", body,
                     f"{s['role']} takes {', '.join(role['shapes'])}; {title(s['location'])} is {', '.join(kinds)}")
        row = {"body": body, "title": title(body), "schema": schema_of(body),
               "in_scope": ((page.get(body) or {}).get("scope") or {}).get("in", True),
               "primary": prim, "how": how, "geolinks": sits}
        if body in own:
            o = own[body]
            row["own"] = {"shape": shapes.kind(o["geometry"]), "via": o["via"], "precision": o["precision"],
                          **({"radius": o["radius"]} if o.get("radius") else {}),
                          **({"feature": o["feature"]} if o.get("feature") else {}),
                          **({"key": o["key"]} if o.get("key") else {})}
        if countries.get(body):
            row["countries"] = countries[body]
        if pg:
            pins = [_pin(own.get(b), g) for b, g in pgb]
            row["centroid"] = pins[0] if len(pins) == 1 else \
                [round(sum(c[i] for c in pins) / len(pins), shapes.DECIMALS) for i in (0, 1)]
            row["bbox"] = shapes.bbox_union(bbox_of(g) for g in pg)
            far = [(a, b) for a, b in combinations(pg, 2)
                   if shapes.distance_km(shapes.centroid(a), shapes.centroid(b)) > FAR_KM]
            if far and len(prim) > 1:
                find("geo.far-apart", "warning", body,
                     f"its primary places are more than {FAR_KM} km apart: check each one is this entity's")
        every = [g for s in geolinks.get(body, ()) if s["role"] != CONTEXT for _, g in geoms(s["location"])]
        if every:
            row["extent"] = shapes.bbox_union(bbox_of(g) for g in every)
        ks = [k for k in keys_of(body) if k.startswith(("osm:", "iso3166:", "geonames:", "wikidata:"))]
        if ks:
            row["keys"] = sorted(ks)
        exp = gconf.expect(conf, row["schema"])
        if exp and not prim and row["in_scope"]:
            find("geo.no-geometry", "info", body, f"{article(row['schema'])} is expected to have {article(exp)}; it has "
                 + ("only a country" if countries.get(body) else "no place at all"))
        rows.append(row)
        by_body[body] = row

    # ---- reach, and the places that contain each primary ---------------------------------------
    for p in pages:
        for r in p.get("relations") or ():
            rule, o = conf["reach"].get(r.get("edge")), r.get("other")
            e = edges.get(r.get("edge"))
            if not rule or not o or not e or not (by_body.get(o) or {}).get("primary"):
                continue
            end = e["source"] if r.get("side") == "source" else e["target"]
            if end != rule["to"]:
                continue
            row = by_body.get(p["body"])
            if row is None:
                row = {"body": p["body"], "title": p["title"], "schema": p["schema"],
                       "in_scope": (p.get("scope") or {}).get("in", True), "primary": [], "how": None, "geolinks": []}
                rows.append(row)
                by_body[p["body"]] = row
            item = {"other": o, "title": title(o), "edge": r["edge"], "role": rule["role"],
                    **({"from": r["startDate"]} if r.get("startDate") else {}),
                    **({"to": r["endDate"]} if r.get("endDate") else {})}
            if item not in row.setdefault("reach", []):
                row["reach"].append(item)
    for child in sorted(links):                         # members: what sits under an entity (RealEstate.parent)
        for parent in links[child].get("parent") or ():
            if (by_body.get(child) or {}).get("primary") and parent in page and schema_of(child) != "Place":
                row = by_body.get(parent)
                if row is None:
                    row = {"body": parent, "title": title(parent), "schema": schema_of(parent),
                           "in_scope": ((page.get(parent) or {}).get("scope") or {}).get("in", True),
                           "primary": [], "how": None, "geolinks": []}
                    rows.append(row)
                    by_body[parent] = row
                row.setdefault("members", []).append({"body": child, "title": title(child)})
    areas = [(b, g) for b in sorted(own) if schema_of(b) == "Place" or any(
        s["location"] == b for ss in geolinks.values() for s in ss if s["role"] in ("boundary", "jurisdiction"))
        for g in [own[b]["geometry"]] if shapes.kind(g) == "area"]
    place_of = {}                                       # an area Feature -> the Place it bounds, when one does
    for b, ss in geolinks.items():
        if schema_of(b) == "Place":
            for s in ss:
                if s["role"] == "boundary":
                    place_of.setdefault(s["location"], b)
    for row in rows:
        c = row.get("centroid")
        if not c:
            continue
        inside = sorted({place_of.get(b, b) for b, g in areas
                         if place_of.get(b, b) != row["body"] and b != row["body"]
                         and shapes.box_hits(bbox_of(g), [c[0], c[1], c[0], c[1]]) and shapes.contains(g, c)
                         and schema_of(place_of.get(b, b)) == "Place"})
        if inside:
            row["in"] = inside
    rows.sort(key=lambda r: r["body"])
    for row in rows:
        row.get("reach", []).sort(key=lambda x: (x["edge"], x["other"], x.get("from") or ""))
        row.get("members", []).sort(key=lambda x: x["body"])

    features = [{"type": "Feature", "id": b, "geometry": own[b]["geometry"],
                 "properties": {"body": b, "title": title(b), "schema": schema_of(b), "via": own[b]["via"],
                                "precision": own[b]["precision"],
                                **({"radius": own[b]["radius"]} if own[b].get("radius") else {}),
                                **({"osm": sorted(k for k in keys_of(b) if k.startswith("osm:"))}
                                   if any(k.startswith("osm:") for k in keys_of(b)) else {})}}
                for b in sorted(own) if own[b]["via"] != "osm"]
    for body, picked in sorted(picks.items()):
        if body in page and not (by_body.get(body) or {}).get("how") == "chosen":
            find("geo.dead-primary", "warning", body,
                 f"the primary chosen for it ({', '.join(picked)}) is no located place any more; the default applies")
    prof, flagged = _context_check(root, page, own, geolinks, countries, schema_of, title, keys_of, props)
    findings += flagged
    findings.sort(key=lambda f: (f["code"], f.get("body") or "", f["message"]))
    return {"rows": rows, "features": features, "findings": findings, "profiles": prof}


def _strings(x) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, (list, tuple)):
        return [s for v in x for s in _strings(v)]
    return []


def _text_of(pg: dict | None) -> str:
    """What a page says of itself and what its records quote: names, notes and the citations' quotes."""
    pg = pg or {}
    return " ".join(_strings([pg.get("title"), pg.get("aliases"), pg.get("lead"), pg.get("notes"),
                              [c.get("quote") for c in pg.get("citations") or ()]]))


class _Context:
    """What `fit.outliers` asks of the build: the register's namesakes, the words the sources say, a person's "Keep"."""

    def __init__(self, root, page, text_of, reg):
        self.reg, self._kept, self._text, self._memo = reg, fit.kept(root), text_of, {}
        self.page = page

    def kept(self, body):
        return body in self._kept

    def country_name(self, cc):
        return fit._cc_name(cc)

    def stated(self, body, cc, region):
        t = fit._fold(self._text(body))
        return fit._in(t, self.country_name(cc)) or bool(region and fit._in(t, region))

    def region_text(self, body, region):
        return fit._in(fit._fold(self._text(body)), region)

    def namesakes(self, name, cc):
        k = (register.norm_name(name), cc)
        if k not in self._memo:
            out = []
            try:
                hits = self.reg.match(name, f"iso3166:{cc.upper()}")
            except register.RegisterError:
                hits = []
            for c in hits:
                if register.norm_name(c["name"]) != k[0]:
                    continue
                info = fit.chain_parts(self.reg, c)
                out.append({"key": c["key"], "where": " · ".join(info["parts"]), "region": info["region"]})
            self._memo[k] = out
        return self._memo[k]


def _context_check(root, page, own, geolinks, countries, schema_of, title, keys_of, props):
    """The documents' profiles (where each source's places are) and the places set against theirs (geo/fit.py)."""
    docs_of = {b: {d["h"] for c in p.get("citations") or () for d in c.get("docs") or () if d.get("h")}
               for b, p in page.items()}
    cand = [b for b in sorted(own) if schema_of(b) == "Place" and "country" not in (props.get(b, {}).get("placeType") or [])]
    if not cand:
        return {}, []
    reg = register.store()
    placed = []
    for b in cand:
        o = own[b]
        try:
            if o["via"] == "register":
                hit = upstream.entry(root, o["key"])
                if not hit or hit["level"] == "adm0":
                    continue
                info = fit.chain_parts(None, hit)
            else:
                chain = reg.contains(_pin(o, o["geometry"]))
                by = {c["level"]: c for c in chain}
                a0 = by.get("adm0")
                info = {"cc": a0["key"].split(":", 1)[1][:2].lower() if a0 and a0["key"].startswith("iso3166:") else None,
                        "region": (by.get("adm1") or {}).get("name")}
        except Exception:                                   # no layer for it: the place is not judged
            continue
        if not info.get("cc"):
            continue
        placed.append({"body": b, "name": title(b), "cc": info["cc"], "region": info.get("region"), "docs": set(docs_of.get(b, ()))})
    at = {x["body"]: x for x in placed}
    about: dict[str, set] = defaultdict(set)                # place -> the bodies whose words describe it
    for eb, ss in geolinks.items():
        for s in ss:
            if s["via"] == "geolink" and s["role"] != CONTEXT and s["location"] in at and eb != s["location"]:
                at[s["location"]]["docs"] |= docs_of.get(eb, set())
                about[s["location"]].add(eb)
    cc_docs: dict[str, set] = defaultdict(set)
    for b, ccs in countries.items():
        for d in () if b in at else docs_of.get(b, ()):
            cc_docs[d] |= set(ccs)
    for x in placed:
        x["docs"] = sorted(x["docs"])
    prof = fit.profiles(placed, {d: sorted(c) for d, c in cc_docs.items()})
    text = lambda b: " ".join([_text_of(page.get(b)), *(_text_of(page.get(e)) for e in sorted(about.get(b, ())))])
    ctx = _Context(root, page, text, reg)
    out = []
    for f in fit.outliers(placed, prof, ctx):
        out.append({**f, "title": title(f["body"])})
    return prof, out


def read(root) -> dict:
    """What the last build wrote: {"rows": {body: located row}, "own": {id: its own geometry}, "findings": [...]}, each
    empty when it wrote none. Read anew on every call: the caller keeps it (geo/query.load_kept)."""
    d = Path(root) / layout.GEO_PARSED
    out: dict = {"rows": {}, "own": {}, "findings": []}
    f = d / "located.jsonl"
    if not f.is_file():
        return out
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out["rows"][r["body"]] = r
    fc = json.loads((d / "features.geojson").read_text(encoding="utf-8"))
    out["own"] = {x["id"]: x["geometry"] for x in fc.get("features") or ()}
    out["findings"] = json.loads((d / "findings.json").read_text(encoding="utf-8"))
    return out


def profiles(root) -> dict:
    """profiles.json (where each source's places are, by country and region; written by the build), {} when none. Read
    without a build (`geo_resolve`, the site)."""
    try:
        doc = json.loads((Path(root) / layout.GEO_PARSED / "profiles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def retitle(root, titles: dict) -> None:
    """Refresh the names in the located places a build kept (`universe build --keep-geo`: a change that cannot move a
    place, such as a rename): every `title` beside the id it names (`body`, `location`, `other`) takes that entity's
    title now, in located.jsonl, features.geojson and findings.json. The places themselves are not recomputed."""
    d = Path(root) / layout.GEO_PARSED

    def walk(x):
        if isinstance(x, dict):
            if "title" in x:
                for k in ("body", "location", "other"):
                    if x.get(k) in titles:
                        x["title"] = titles[x[k]]
                        break
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    f = d / "located.jsonl"
    if f.is_file():
        rows = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
        walk(rows)
        io.write_atomic(f, "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))
    for name in ("features.geojson", "findings.json"):
        g = d / name
        if g.is_file():
            doc = json.loads(g.read_text(encoding="utf-8"))
            walk(doc)
            io.write_atomic(g, json.dumps(doc, ensure_ascii=False, sort_keys=True))
