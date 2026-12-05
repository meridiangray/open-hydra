"""bind.py — writing where things are: Feature and GeoLink records, and a person's choice of primary geometry.

Every writer previews unless `confirm`, writes records to a collection (default `geo`) with
collections_io, and rebuilds the archive and its universe. Record ids are
derived from what they say (`geo-…`, `fea-…`), so linking the same thing twice replaces, never doubles.

    site(root, items, collection="geo", confirm=False, who=None)
        items: [{entity, location, role?, kind?, startDate?, endDate?, primary?, sources?, notes?, name?}]
        kind: a GeoLink kind of geo.yaml `kinds:` (office, home, port, vessel...): its role and shape are checked
            against the kind, its `require` (dates) is needed, and unless the shape is drawn a kept source and a quote
            it states word for word are needed. The kind is kept on the GeoLink (`GeoLink.kind`).
        location, the simplest true form:
            {"place" | "feature" | "entity" | "address": ref}   an entity that exists (H, key, record id, title)
            {"osm": "way/123"}                                   the Feature holding that key (or, with a
                                                                 geometry, a new Feature holding it)
            {"point": [lon, lat], "precision"?, "radius"?}      a new point Feature
            {"bbox": [w, s, e, n]}                               a new area Feature, precision "area"
            {"geometry": {GeoJSON}}                              a new Feature of that shape
            {"register": "iso3166:SA-01" | "geonames:108410" | "geoboundaries:…"}
            {"register": {"point": [lon, lat], "level": "adm2"}}            the unit of that level holding it
            {"register": {"name": "Riyadh", "scope": "iso3166:SA", "level"?: "settlement"}}   only when one fits
                                                                 a place from this machine's register: the
                                                                 archive's Place holding its key, else a new
                                                                 Place (name, placeType, keys, country, parent);
                                                                 its outline is read from the register by key
    resolve(root, point=, entity=, name=, scope=, level=) -> the register's places for a point or a name
    set_primary(root, entity, locations | "auto", confirm, who)
    edit_geolink(root, record, changes, confirm, who)             role, startDate, endDate, entity, location, remove
    transform(root, feature, op, args, as_, confirm, who)         simplify, to_point, to_bbox, circle, fix
"""
from __future__ import annotations

from hydra.text import a as article

import copy
import hashlib
import json
from pathlib import Path

from hydra.machine import (
    packages,
)
from hydra.build import (
    run as build,
)
from hydra.records import (
    entities,
    ingest as hingest,
)
from hydra.sources import (
    citations as hcite,
)
from hydra.schema import (
    dates,
    loader as schema,
)
from hydra.archive import (
    collections_io,
    layout,
    resources,
)
from hydra.geo import conf as gconf, fit, located, shapes, register
from hydra.geo import query                    # the module, not its names: query -> records -> review -> bind comes back here mid-import
from hydra.review import verdicts as vd
from hydra.universe import build as ubuild
from hydra.records.ingest import schema_name as current

CAP = 256 * 1024                      # a geometry kept inline above this is refused: simplify it first
COLLECTION = "geo"
OPS = ("simplify", "to_point", "to_bbox", "circle", "fix")


def keep_upstream(root, records) -> None:
    """The archive's upstream entry of every register key the Place records hold (hydra/archive/upstream.py), written with them."""
    keys = [k for r in records if r.get("schema") == "Place" for k in (r.get("properties") or {}).get("upstream") or ()
            if str(k).split(":", 1)[0].lower() in located.REGISTER_KEYS]
    if keys:
        register.store().keep(root, keys)


def _rebuild(root) -> None:
    cap: dict = {}                                      # the archive is compiled once; the universe reads that result
    build.build_archive(root, capture=cap)
    ubuild.build(root, capture=cap)


def require_schema(root) -> None:
    """An archive made before geo carries its own FtM types without Place, Feature and GeoLink."""
    schema.ensure_for(root)
    missing = [t for t in ("Place", "Feature", "GeoLink") if t not in schema.SCHEMA]
    if missing:
        raise query.GeoError(f"this archive has no {', '.join(missing)} type yet (it was made before geo): "
                       "install them with `hydra-ctl defaults restore geo`")


def _hash(*parts) -> str:
    """10 Crockford base32 characters from what a record says: ids as hydra-mcp mints them (`fea-…`,
    `geo-…`), but derived, so linking the same thing twice gives the same id and replaces it."""
    n = int.from_bytes(hashlib.sha1("|".join(json.dumps(p, sort_keys=True, ensure_ascii=False) for p in parts)
                                    .encode("utf-8")).digest()[:7], "big") >> 6
    return "".join("0123456789abcdefghjkmnpqrstvwxyz"[(n >> (5 * i)) & 31] for i in range(9, -1, -1))


def _record_of(m, body):
    return query.record_of(m, body)


def _geometry(loc: dict) -> tuple[dict | None, str]:
    if loc.get("point") is not None:
        p = loc["point"]
        if not (isinstance(p, (list, tuple)) and len(p) >= 2):
            return None, "a point is [longitude, latitude] (GeoJSON order)"
        g = shapes.point(p[1], p[0])
        if g is None:
            swapped = shapes.point(p[0], p[1])
            return None, "not a place on Earth" + ("; written [lat, lon]? a point is [lon, lat]" if swapped else "")
        return g, ""
    if loc.get("bbox") is not None:
        b = loc["bbox"]
        try:
            b = [float(x) for x in b]
        except (TypeError, ValueError):
            return None, "a bbox is [west, south, east, north]"
        if len(b) != 4 or b[0] >= b[2] or b[1] >= b[3]:
            return None, "a bbox is [west, south, east, north], west < east and south < north"
        g = shapes.bbox_polygon(b)
        bad = shapes.problems(g)
        return (None, bad[0]) if bad else (g, "")
    if loc.get("geometry") is not None:
        g, bad = shapes.parse(loc["geometry"])         # says "written [lat, lon]?" when that is why it fails
        if not g:
            return None, bad
        return shapes.fix(g), ""                       # closed rings, RFC 7946 winding, 7 decimals
    return None, ""


def _source_docs(root) -> dict[str, dict]:
    """{source id or local id: doc record} from .hydra/sources/entries/."""
    out = {}
    for f in resources.record_files(root)[1]:
        try:
            recs = hingest.raw_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            recs = []
        for r in recs:
            rid = str(r.get("id") or "")
            if rid:
                out[rid] = r
                out.setdefault(rid.split(":", 1)[-1], r)
    return out


def plan_site(root, items: list[dict], collection: str = COLLECTION) -> dict:
    """What `site` would write, every check run, nothing written."""
    if not isinstance(items, list) or not items:
        raise query.GeoError("geolinks: [{entity, location, role}]")
    require_schema(root)
    m = query.load(root)
    conf = gconf.load(root)
    src_docs = _source_docs(root)
    rows, records, errors, flags = [], {}, [], []
    for i, it in enumerate(items):
        row = {"item": i, "warnings": []}
        try:
            if not isinstance(it, dict):
                raise query.GeoError("each geo link is {entity, location, role}")
            eb = m.resolve(it.get("entity"), "entity")
            ent_schema = m.pages[eb]["schema"]
            row["entity"] = {"body": eb, "title": m.title(eb), "schema": ent_schema}
            loc = it.get("location")
            if isinstance(loc, str):
                loc = {"entity": loc}
            if not isinstance(loc, dict) or not loc:
                raise query.GeoError("location: {place|feature|entity|address: ref}, {osm: …}, {point: [lon, lat]}, "
                               "{bbox: [w, s, e, n]} or {geometry: {…}}")
            roles = gconf.primary_roles(conf, ent_schema)
            role = str(it.get("role") or (roles[0] if roles else "location"))
            if role not in conf["roles"]:
                row["warnings"].append(f"role '{role}' is not in geo.yaml roles: ({', '.join(conf['roles'])})")
            row["role"] = role
            g, bad = _geometry(loc)
            if bad:
                raise query.GeoError(bad)
            target_rec, target_body, new_feature, flag_hit = None, None, None, None
            if loc.get("register") is not None:
                if g is not None or any(loc.get(k) for k in ("place", "feature", "entity", "address", "osm")):
                    raise query.GeoError("give a register place alone, not with another location")
                hit = _register_hit(loc["register"])
                row["register"] = {k: hit[k] for k in ("key", "name", "level", "placeType", "km") if hit.get(k)}
                if hit.get("km"):
                    row["warnings"].append(f"the point is {hit['km']} km outside {hit['name']}'s outline (a coarse coast)")
                target_body = _place_holding(m, hit["keys"])
                if target_body:
                    target_rec = _record_of(m, target_body)
                else:
                    place = _new_place(m, hit)
                    records[place["id"]] = place
                    target_rec = place["id"]
                    row["place"] = {"id": place["id"], "new": True, "name": hit["name"], "keys": hit["keys"]}
                kinds = ["point" if hit["level"] == "settlement" else "area"]
                flag_hit = hit
            how = next((k for k in ("place", "feature", "entity", "address") if loc.get(k)), None)
            ref = loc.get(how) if how else None
            if target_rec is not None:
                pass
            elif ref is not None:
                if g is not None:
                    raise query.GeoError("give either an existing location or a new shape, not both")
                target_body = m.resolve(ref, {"place": "place", "feature": "feature",
                                              "entity": "location", "address": "location"}.get(how, "location"))
                target_rec = _record_of(m, target_body)
                gs = m.geometries(target_body)
                if not gs:
                    row["warnings"].append(f"{m.title(target_body)} has no geometry yet: the geo link is kept, "
                                           "and the map draws it once that place has one")
                kinds = sorted({shapes.kind(x) for _, x in gs})
            else:
                osm = str(loc.get("osm") or "").strip().removeprefix("osm:")
                if osm:
                    try:
                        target_body = m.resolve(f"osm:{osm}")
                    except query.GeoError:
                        target_body = None
                    if target_body and g is None:
                        target_rec = _record_of(m, target_body)
                        kinds = sorted({shapes.kind(x) for _, x in m.geometries(target_body)})
                    elif g is None:
                        raise query.GeoError(f"no geometry holds osm:{osm} yet: fetch it (fetch_geometry), or give "
                                       "its geometry with the osm key")
                if target_rec is None:
                    if g is None:
                        raise query.GeoError("location names nothing: give a place, feature or entity, an osm key, "
                                       "a point, a bbox or a geometry")
                    if shapes.size(g) > CAP:
                        raise query.GeoError(f"the geometry is {shapes.size(g) // 1024} KB, over the {CAP // 1024} KB kept "
                                       f"inline: simplify it (transform op `simplify`, e.g. 5 metres) first")
                    precision = str(loc.get("precision") or it.get("precision") or ("area" if loc.get("bbox") is not None else "exact"))
                    if precision not in ("exact", "approximate", "area", "drawn"):
                        raise query.GeoError("precision is exact, approximate, area or drawn")
                    props = {"name": [str(it.get("name") or f"{m.title(eb)}: {(conf['roles'].get(role) or {}).get('label') or role}")],
                             "geometry": [json.dumps(g, separators=(",", ":"))], "precision": [precision]}
                    radius = loc.get("radius") if loc.get("radius") is not None else it.get("radius")
                    if radius is not None:
                        props["radius"] = [str(radius)]
                    if osm:
                        props["upstream"] = [f"osm:{osm}"]
                    tags = loc.get("osmTag") or loc.get("tags")
                    if isinstance(tags, dict):
                        tags = [f"{k}={v}" for k, v in tags.items()]
                    if tags:                                # OSM's wikidata= stays here as text, never a key
                        props["osmTag"] = [str(t) for t in tags]
                    for p in ("sources", "sourceUrl"):
                        if it.get(p):
                            props[p] = list(it[p]) if isinstance(it[p], list) else [it[p]]
                    fid = f"fea-{_hash(osm or g)}"
                    new_feature = {"id": fid, "schema": "Feature", "properties": props}
                    target_rec = fid
                    kinds = [shapes.kind(g)]
                    row["feature"] = {"id": fid, "shape": kinds[0], "precision": precision,
                                      **({"osm": f"osm:{osm}"} if osm else {}), **_summary(g)}
            kind = str(it.get("kind") or "").strip()
            if kind:
                _check_kind(root, conf, it, kind, role, kinds, new_feature, row)
            spec = conf["roles"].get(role)
            if spec and kinds and any(k not in spec["shapes"] for k in kinds):
                row["warnings"].append(f"{role} takes {', '.join(spec['shapes'])}; this location is {', '.join(kinds)}")
            ent_rec = _record_of(m, eb)
            sp = {"entity": [ent_rec], "location": [target_rec], "role": [role]}
            for p in ("startDate", "endDate", "notes", "sourceUrl", "description"):
                v = it.get(p)
                if v not in (None, "", []):
                    sp[p] = [str(x) for x in v] if isinstance(v, list) else [str(v)]
            if kind and "kind" in (schema.SCHEMA.get("GeoLink") or {}).get("properties", {}):
                sp["kind"] = [kind]                       # an archive older than `kind` keeps the link without it
            # GeoLink extends Interval (no `sources` property in FtM): resolve kept sources' URLs onto
            # `sourceUrl`, and record `cite_sources` so `site` writes citations.jsonl entries on confirm.
            cite_sources = []
            if it.get("sources"):
                sids = [str(x).strip() for x in (it["sources"] if isinstance(it["sources"], list) else [it["sources"]]) if str(x).strip()]
                urls = list(sp.get("sourceUrl") or [])
                for sid in sids:
                    doc = src_docs.get(sid)
                    if doc is None:
                        raise query.GeoError(f"sources: '{sid}' is no kept source in the archive")
                    cite_sources.append(doc["id"])
                    urls.extend((doc.get("properties") or {}).get("sourceUrl") or ())
                if urls:
                    sp["sourceUrl"] = list(dict.fromkeys(urls))
                if new_feature and cite_sources:
                    new_feature["properties"]["sources"] = list(dict.fromkeys(
                        (new_feature["properties"].get("sources") or []) + cite_sources))
            flag = _fit_flag(root, m, flag_hit, src_docs, it)     # geo-context: a place set against its document
            if flag:
                row["warnings"].append(flag["message"])
                row.setdefault("flags", []).append(flag)
                flags.append({**flag, "item": i})
            sid = f"geo-{_hash(eb, target_body or target_rec, role, sp.get('startDate'), sp.get('endDate'))}"
            if new_feature:
                records[new_feature["id"]] = new_feature
            records[sid] = {"id": sid, "schema": "GeoLink", "properties": sp,
                            **({"_meta": {"wd": {"location": str(it["wd"])}}} if it.get("wd") else {})}   # L2: the aspect's standard code
            row.update({"geolink": sid, "location": {"body": target_body, "record": target_rec,
                                                    "title": m.title(target_body) if target_body
                                                    else (new_feature or records[target_rec])["properties"]["name"][0]},
                        "primary": bool(it.get("primary"))})
            if cite_sources:
                row["cite_sources"] = cite_sources
                if it.get("pages"):
                    row["pages"] = str(it["pages"])
                if it.get("pdfPages"):
                    row["pdfPages"] = str(it["pdfPages"])
                if it.get("locator"):
                    row["locator"] = str(it["locator"])
                if sp.get("notes"):
                    row["quote"] = sp["notes"][0]
            before = m.rows.get(eb) or {}
            row["primary_now"] = [{"location": x["location"], "title": m.title(x["location"]), "role": x["role"]}
                                  for x in before.get("primary") or ()]
            if not before.get("primary") and not it.get("primary") and role in roles:
                row["note"] = f"this becomes its primary place ({role} is the first it has, by geo.yaml)"
        except query.GeoError as e:
            row["error"] = str(e)
            errors.append({"item": i, "error": str(e)})
        rows.append(row)
    return {"geolinks": rows, "records": list(records.values()), "errors": errors, "collection": collection,
            **({"warnings": flags} if flags else {})}


def _check_kind(root, conf: dict, it: dict, kind: str, role: str, kinds: list[str], new_feature, row: dict) -> None:
    """A GeoLink saved with a kind: its role and place fit the kind, its dates are there when the kind needs them, and a
    place not drawn rests on a kept source and a quote (geo-functions.md §4.2). Raises query.GeoError."""
    bad = next((why for k in (kinds or [None]) if (why := gconf.check_kind(conf, kind, role, k))), "")
    if bad:
        raise query.GeoError(bad)
    spec = conf["kinds"][kind]
    for field in ("startDate", "endDate"):
        for v in it.get(field) if isinstance(it.get(field), list) else [it.get(field)]:
            if v not in (None, "") and dates.exact(str(v))[0] is None:
                raise query.GeoError(f"{field}: '{v}' is not a valid date (use YYYY, YYYY-MM or YYYY-MM-DD)")
    if "dates" in spec["require"] and not str(it.get("startDate") or "").strip():
        raise query.GeoError(f"{spec['label']} needs a date: where was it, and when")
    drawn = bool(new_feature) and new_feature["properties"]["precision"] == ["drawn"]
    if drawn:
        return
    sids = [str(x).strip() for x in (it["sources"] if isinstance(it.get("sources"), list) else [it.get("sources")]) if str(x or "").strip()]
    quote = str((it.get("notes")[0] if isinstance(it.get("notes"), list) and it["notes"] else it.get("notes")) or "").strip()
    if not sids:
        raise query.GeoError(f"{spec['label']} needs a kept source: the place is not drawn, so a source states it")
    if not quote:
        raise query.GeoError("a quote from the source is needed: the words that state the place")
    row["kind"] = kind                       # that the quote stands in the source is asked of the source's text, by the caller (api/geolinks, pages/geopost)


def _fit_flag(root, m, hit, src_docs, it) -> dict | None:
    """The `geo.outlier` finding a register place would earn against the documents the item cites (geo/fit.py)."""
    if not hit or hit.get("level") == "adm0" or not it.get("sources"):
        return None
    sids = it["sources"] if isinstance(it["sources"], list) else [it["sources"]]
    docs = [b for b in (_body_of_record(m, src_docs[str(s).strip()]["id"]) for s in sids if str(s).strip() in src_docs) if b]
    info = fit.chain_parts(register.store(), hit)
    return fit.would_flag(root, hit["name"], info["cc"], info["region"], docs)


def _register_hit(spec) -> dict:
    """A register location -> the one register place it names, or a query.GeoError listing what it could be."""
    reg = register.store()
    usage = 'register: a key, {"point": [lon, lat], "level": …} or {"name": …, "scope": …, "level"?: …}'
    try:
        if isinstance(spec, str):
            hit = reg.entry(spec)
            if not hit:
                raise query.GeoError(f"the register holds nothing with the key {spec} (geo_resolve lists what it holds)")
            return hit
        if not isinstance(spec, dict):
            raise query.GeoError(usage)
        level = spec.get("level")
        if spec.get("point") is not None:
            p = spec["point"]
            if not (isinstance(p, (list, tuple)) and len(p) >= 2 and shapes.point(p[1], p[0])):
                raise query.GeoError("a point is [longitude, latitude] (GeoJSON order)")
            chain = reg.contains(p)
            if not chain:
                raise query.GeoError("the register holds no place at that point")
            if not level:
                raise query.GeoError("say which level to take: " + ", ".join(f"{c['level']} ({c['name']})" for c in chain))
            hit = next((c for c in chain if c["level"] == level), None)
            if not hit:
                raise query.GeoError(f"no {level} holds that point; it lies in "
                               + ", ".join(f"{c['level']} {c['name']}" for c in chain))
            return hit
        if spec.get("name"):
            got = reg.match(str(spec["name"]), spec.get("scope"), level)
            if len(got) == 1:
                return got[0]
            if not got:
                raise query.GeoError(f"the register has no place called {spec['name']!r} there")
            raise query.GeoError("more than one place fits; give its key: "
                           + "; ".join(f"{c['key']} ({c['name']}, {c['level']})" for c in got))
        raise query.GeoError(usage)
    except register.RegisterError as e:
        raise query.GeoError(str(e)) from None


def _place_holding(m, keys) -> str | None:
    for k in keys:
        try:
            b = m.resolve(k, "place")
        except query.GeoError:
            continue
        if b and m.pages[b]["schema"] == "Place":
            return b
    return None


def _new_place(m, hit: dict) -> dict:
    """A Place record for a register place: what the register states of it, and the Place holding it, if any."""
    props = {"name": [hit["name"]], "placeType": [hit.get("placeType") or hit["level"]], "upstream": list(hit["keys"])}
    if hit["level"] == "adm0":
        props["adminLevel"] = ["2"]
    cc = next((k.split(":", 1)[1][:2] for k in [*hit["keys"], *(hit.get("within") or [])] if k.startswith("iso3166:")), "")
    if cc:
        props["country"] = [cc.lower()]
    parent = None
    for k in reversed(hit.get("within") or ()):
        parent = _place_holding(m, [k])
        if parent:
            break
    if parent is None and hit["level"] == "settlement" and hit.get("at"):
        for c in reversed([c for c in register.store().contains(hit["at"]) if c["level"] != "settlement"]):
            parent = _place_holding(m, c["keys"])
            if parent:
                break
    if parent:
        props["parent"] = [_record_of(m, parent)]
    return {"id": f"pla-{_hash(hit['key'])}", "schema": "Place", "properties": props}


def _with_context(root, chain: list, point) -> list:
    """The register's chain with the places of this archive's geographic-context packages (packages.context) that hold the
    point added after the last region or district; one that shares a key with a register place marks it instead."""
    got = packages.context_chain(root, point)
    if not got:
        return chain
    have = {k: c for c in chain for k in c["keys"]}
    for h in got:
        twin = next((have[k] for k in h["keys"] if k in have), None)
        if twin:
            twin["context"] = h["context"]
            continue
        i = max((j for j, c in enumerate(chain) if c["level"] != "settlement"), default=-1) + 1
        chain.insert(i, h)
    return chain


def _where(reg, c: dict) -> str:
    """A candidate told apart from its namesakes: "Newark · California · United States" (its name, then the region
    and country that hold it, as far as the installed layers know)."""
    return " · ".join(fit.chain_parts(reg, c)["parts"])


def resolve(root, point=None, entity=None, name=None, scope=None, level=None, context=None) -> dict:
    """The register's places for a point (the chain holding it) or a name (at most three, inside a scope), and
    which of them the archive already holds as a Place. An entity gives its own centre and its country.

    `context` {quote, source, near, country, guessed} is what the document says around the name: each candidate then
    carries its `fit` and `why` (geo/fit.py), and the result says `pick` (the key of the one that clearly fits) or
    `ask: true` (none does: no link without asking). Without it the same ranking runs on what the call holds."""
    m = query.load(root)
    out = {}
    if entity is not None:
        eb = m.resolve(entity, "entity")
        row = m.rows.get(eb) or {}
        out["entity"] = {"body": eb, "title": m.title(eb)}
        if point is None and row.get("primary"):
            point = row.get("centroid")
        if scope is None and row.get("countries"):
            scope = f"iso3166:{row['countries'][0].upper()}"
    if point is None and not name:
        raise query.GeoError("give a point, a name (with a scope for anything finer than a country), "
                       "or an entity that has a place")
    reg = register.store()
    try:
        if point is not None:
            out["point"] = list(point)
            out["chain"] = _with_context(root, reg.contains(point), point)
        if name:
            out["scope"] = scope
            out["candidates"] = reg.match(str(name), scope, level)
    except register.RegisterError as e:
        raise query.GeoError(str(e)) from None
    cands = out.get("candidates") or []
    for c in cands:
        info = fit.chain_parts(reg, c)
        c["where"] = " · ".join(info["parts"])
    if name and cands:
        sig = fit.signals_for(root, context, scope=scope, entity_row=(m.rows.get(out["entity"]["body"]) if entity is not None else None),
                              name=str(name))
        ranked = fit.rank([{**c, **fit.chain_parts(reg, c), "name": c["name"]} for c in cands], sig)
        by_key = {c["key"]: c for c in ranked["ranked"]}
        for c in cands:
            r = by_key.get(c["key"])
            if r:
                c["fit"], c["why"] = r["fit"], r["why"]
        out["pick"] = ranked["pick"]["key"] if ranked["pick"] else None
        out["ask"] = ranked["ask"]
        out["fit_why"] = ranked["why"]
    for c in [*out.get("chain", ()), *out.get("candidates", ())]:
        c.pop("at", None)
        held = _place_holding(m, c["keys"])
        if held:
            c["place"] = {"body": held, "title": m.title(held)}
    out["layers"] = {k: v["installed"] or v["packaged"] for k, v in reg.status()["layers"].items()}
    return out


def _summary(g: dict) -> dict:
    out = {"centroid": shapes.centroid(g)}
    if shapes.kind(g) == "area":
        out["area_ha"] = round(shapes.area_km2(g) * 100, 2)
        out["area_text"] = shapes.area_text(shapes.area_km2(g))
    return out


def site(root, items: list[dict], collection: str = COLLECTION, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    plan = plan_site(root, items, collection)
    if plan["errors"] or not confirm:
        return {**plan, "written": 0}
    collections_io.upsert(root, collection, plan["records"])
    keep_upstream(root, plan["records"])
    _rebuild(root)
    cite_rows = [{"record": r["geolink"], "source": sid,
                  **({"pages": r["pages"]} if r.get("pages") else {}),
                  **({"pdfPages": r["pdfPages"]} if r.get("pdfPages") else {}),
                  **({"locator": r["locator"]} if r.get("locator") else {}),
                  **({"quote": r["quote"][:2000]} if r.get("quote") else {})}
                 for r in plan["geolinks"] for sid in r.get("cite_sources") or ()]
    if cite_rows:
        hcite.add(root, cite_rows)
    chose = [r for r in plan["geolinks"] if r.get("primary")]
    if chose:
        m = query.load(root)
        for r in chose:
            loc = r["location"]["body"] or _body_of_record(m, r["location"]["record"])
            if loc:
                eb = r["entity"]["body"]                # added to what the person already chose, in order
                _write_choice(root, eb, list(dict.fromkeys([*(located.chosen(root).get(eb) or []), loc])))
        ubuild.build(root)
    elif cite_rows:
        ubuild.build(root)
    n = len(plan["records"])
    after = query.load(root)
    for r in plan["geolinks"]:
        row = after.rows.get(r["entity"]["body"]) or {}
        r["primary_after"] = [{"location": x["location"], "title": after.title(x["location"]), "role": x["role"]}
                              for x in row.get("primary") or ()]
    return {**plan, "written": n,
            "findings": [f for f in after.findings if f.get("body") in {r["entity"]["body"] for r in plan["geolinks"]}]}


def _body_of_record(m, rid: str) -> str | None:
    local = rid.split(":", 1)[-1]
    for b, p in m.pages.items():
        for x in p.get("members") or ():
            rec = x.split("/", 1)[-1]
            if rec == rid or rec.split(":", 1)[-1] == local:
                return b
    return None


def _write_choice(root, entity_body: str, locations: list[str] | None) -> str | None:
    """`geo-H-<entity>: <location>,<location>`: the entity's body and each location body in the value are kept
    (`entities.keep`), so none of them can move under the choice."""
    key = located.choice_key(entity_body)
    if locations:
        entities.keep(root, entity_body, by="geo")
        locations = list(dict.fromkeys(entities.keep(root, b, by="geo") for b in locations))
    if not locations:
        for f in vd.files(root) or [Path(root) / layout.VERDICTS]:
            if key in (vd._yaml(f) or {}):
                vd.set_verdict(f, key, None)
        return None
    return vd.set_verdict(Path(root) / layout.VERDICTS, key, ",".join(locations))


def set_primary(root, entity, locations, confirm: bool = False, who: str | None = None) -> dict:
    """Choose an entity's primary places, in order ("auto", "clear" or [] goes back to geo.yaml's order)."""
    root = Path(root)
    m = query.load(root)
    eb = m.resolve(entity, "entity")
    row = m.rows.get(eb) or {}
    auto = locations in (None, "", "auto", "clear", []) or locations == ["auto"]
    chosen = []
    if not auto:
        refs = locations if isinstance(locations, list) else [x for x in str(locations).split(",") if x.strip()]
        for ref in refs:
            lb = m.resolve(ref, "location")
            if not m.geometries(lb):
                raise query.GeoError(f"{m.title(lb)} has no geometry, so it cannot be drawn as the primary place")
            chosen.append(lb)
        linked = {s["location"] for s in row.get("geolinks") or ()}
        stray = [m.title(b) for b in chosen if b not in linked]
    out = {"entity": {"body": eb, "title": m.title(eb)},
           "now": [{"location": x["location"], "title": m.title(x["location"]), "role": x["role"]}
                   for x in row.get("primary") or ()], "how_now": row.get("how"),
           "to": "auto (geo.yaml's order)" if auto else [{"location": b, "title": m.title(b)} for b in chosen]}
    if not auto and stray:
        out["warning"] = (f"{', '.join(stray)} {'is' if len(stray) == 1 else 'are'} not linked for it: "
                          "site it first if it is this entity's place, or the choice draws a place it has no link to")
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    line = _write_choice(root, eb, None if auto else chosen)
    ubuild.build(root)
    after = query.load(root).rows.get(eb) or {}
    return {**out, "written": line or "cleared",
            "primary_after": [{"location": x["location"], "title": m.title(x["location"]), "role": x["role"]}
                              for x in after.get("primary") or ()], "how_after": after.get("how")}


def _one_record(root, record: str, schema_name: str) -> tuple[str, dict]:
    got = [(c, r) for c, r in collections_io.find(root, record) if current(r.get("schema")) == schema_name]
    if not got:
        raise query.GeoError(f"no {schema_name} record '{record}' in this archive's collections")
    if len(got) > 1:
        raise query.GeoError(f"'{record}' is {article(schema_name)} in {len(got)} collections ({', '.join(c for c, _ in got)}); "
                       "give its prefixed id")
    return got[0]


def edit_geolink(root, record: str, changes: dict, confirm: bool = False, who: str | None = None) -> dict:
    """Change one GeoLink record: role, startDate, endDate (empty clears), entity or location (any ref),
    or remove it (`remove: true`)."""
    root = Path(root)
    name, rec = _one_record(root, record, "GeoLink")
    changes = dict(changes or {})
    allowed = {"role", "startDate", "endDate", "entity", "location", "remove", "notes"}
    bad = set(changes) - allowed
    if bad or not changes:
        raise query.GeoError(f"change any of: {', '.join(sorted(allowed))}")
    new = json.loads(json.dumps(rec))
    new["schema"] = "GeoLink"
    props = new.setdefault("properties", {})
    if not changes.get("remove"):
        m = None
        for p, v in changes.items():
            if p in ("entity", "location"):
                m = m or query.load(root)
                props[p] = [_record_of(m, m.resolve(v))]
            elif v in (None, ""):
                props.pop(p, None)
            else:
                props[p] = [str(x) for x in v] if isinstance(v, list) else [str(v)]
        conf = gconf.load(root)
        role = (props.get("role") or ["location"])[0]
        warn = [] if role in conf["roles"] else [f"role '{role}' is not in geo.yaml roles:"]
    else:
        warn = []
    out = {"record": rec["id"], "collection": name, "before": rec.get("properties"),
           "after": None if changes.get("remove") else props, "warnings": warn}
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    if changes.get("remove"):
        collections_io.remove(root, name, [rec["id"]])
    else:
        collections_io.upsert(root, name, [new])
    _rebuild(root)
    return {**out, "written": True}


def transform(root, feature, op: str, args: dict | None = None, as_: str = "replace", confirm: bool = False,
              who: str | None = None) -> dict:
    """One geometry operation on a Feature: `replace` its geometry (the old one stays in history), or make a
    `new` Feature that cites the original. Ops: simplify {metres}, to_point, to_bbox, circle {metres}, fix."""
    root = Path(root)
    if op not in OPS:
        raise query.GeoError(f"op is one of {', '.join(OPS)}")
    if as_ not in ("replace", "new"):
        raise query.GeoError("as is replace or new")
    args = dict(args or {})
    m = query.load(root)
    fb = m.resolve(feature)
    if m.pages[fb]["schema"] != "Feature":
        raise query.GeoError(f"{m.title(fb)} is {article(m.pages[fb]['schema'])}, not a geometry: transform the Feature it is at")
    if fb not in m.own:
        raise query.GeoError(f"{m.title(fb)} has no geometry to transform")
    g = m.own[fb]
    if op == "simplify":
        metres = float(args.get("metres") or 0)
        if metres <= 0:
            raise query.GeoError("simplify needs metres > 0 (how far a point may move)")
        new_g = shapes.simplify(g, metres)
    elif op == "to_point":
        c = shapes.centroid(g)
        new_g = {"type": "Point", "coordinates": c}
    elif op == "to_bbox":
        new_g = shapes.bbox_polygon(shapes.bbox(g))
    elif op == "circle":
        metres = float(args.get("metres") or 0)
        if metres <= 0 or shapes.kind(g) != "point":
            raise query.GeoError("circle turns a point into an approximate area: give metres > 0, on a point")
        new_g = shapes.circle(g["coordinates"], metres)
    else:
        new_g = shapes.fix(g)
    bad = shapes.problems(new_g)
    if bad:
        raise query.GeoError(f"the result is not a valid geometry: {bad[0]}")
    count = lambda x: sum(1 for _ in shapes._positions(x))
    out = {"feature": {"body": fb, "title": m.title(fb)}, "op": op, "as": as_,
           "before": {"points": count(g), "kb": round(shapes.size(g) / 1024, 1), **_summary(g)},
           "after": {"points": count(new_g), "kb": round(shapes.size(new_g) / 1024, 1), **_summary(new_g)}}
    rid = _record_of(m, fb)
    name, rec = _one_record(root, rid, "Feature")
    if as_ == "replace":
        new = json.loads(json.dumps(rec))
        props = new.setdefault("properties", {})
        props["geometry"] = [json.dumps(new_g, separators=(",", ":"))]
        props.pop("latitude", None)
        props.pop("longitude", None)
        if op in ("to_bbox", "circle"):
            props["precision"] = ["area" if op == "to_bbox" else "approximate"]
            if op == "circle":
                props["radius"] = [str(args["metres"])]
        records = [new]
    else:
        fid = f"fea-{_hash(rid, op, args)}"
        props = {"name": [f"{m.title(fb)} ({op.replace('_', ' ')})"],
                 "geometry": [json.dumps(new_g, separators=(",", ":"))],
                 "precision": ["area" if op == "to_bbox" else "approximate" if op == "circle" else "exact"],
                 "notes": [f"derived from {rid} by {op}" + (f" ({args})" if args else "")]}
        if op == "circle":
            props["radius"] = [str(args["metres"])]
        src = (rec.get("properties") or {}).get("sources")
        if src:
            props["sources"] = list(src)
        records = [{"id": fid, "schema": "Feature", "properties": props}]
        out["new_feature"] = fid
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    collections_io.upsert(root, name if as_ == "replace" else COLLECTION, records)
    _rebuild(root)
    return {**out, "written": True}


def choice_value(root, key: str, choice: str) -> str | None:
    """`hydra-ctl answer <dir> geo-H-<body> <locations>`: the verdict value for a choice of primary places
    (a comma list of H, key, record id or title); `auto` puts geo.yaml's order back (as `clear` does)."""
    if choice in ("auto", "clear"):
        return None
    if not key.startswith(located.GEO_KEY):
        raise query.GeoError(f"a primary choice is keyed {located.GEO_KEY}<body>")
    m = query.load(root)
    body = key[len(located.GEO_KEY):]
    if body not in m.pages:
        raise query.GeoError(f"no entity H-{body} in the last build")
    got = []
    for ref in (x.strip() for x in choice.split(",") if x.strip()):
        lb = m.resolve(ref)
        if not m.geometries(lb):
            raise query.GeoError(f"{m.title(lb)} has no geometry, so it cannot be drawn as the primary place")
        got.append(lb)
    if not got:
        raise query.GeoError("name the places to draw it by, or `auto`")
    entities.keep(root, body, by="geo")                 # the answer is written next, under these bodies
    return ",".join(dict.fromkeys(entities.keep(root, b, by="geo") for b in got))


# ---- acting on a geo-fit flag (geo/fit.py finds them; these write) -------------------------------------------------

def repoint(root, body: str, key: str, who: str | None = None, confirm: bool = True) -> dict:
    """Point a Place at another register place: its `upstream` register keys are replaced (its other keys stay), the
    coordinates marked `assumed` go, and every GeoLink to it follows, since they name the Place."""
    root = Path(root)
    m = query.load(root)
    if body not in m.pages or m.pages[body]["schema"] != "Place":
        raise query.GeoError(f"{body} is no Place in the last build")
    rid = _record_of(m, body)
    got = [(c, r) for c, r in collections_io.find(root, rid) if r.get("schema") == "Place"]
    if not got:
        raise query.GeoError(f"no Place record {rid} in the collections")
    name, rec = got[0]
    hit = _register_hit(key)
    new = copy.deepcopy(rec)
    props = new.setdefault("properties", {})
    own = [k for k in props.get("upstream") or () if k.split(":", 1)[0] not in ("iso3166", "geonames", "geoboundaries")]
    props["upstream"] = own + [k for k in hit["keys"] if k not in own]
    cc = next((k.split(":", 1)[1][:2].lower() for k in [*hit["keys"], *(hit.get("within") or [])]
               if k.startswith("iso3166:")), "")
    if cc:
        props["country"] = [cc]
    basis = new.get("basis") if isinstance(new.get("basis"), dict) else {}
    for f in ("latitude", "longitude"):                 # a point nobody stated goes with the place it belonged to
        if basis.get(f) == "assumed":
            props.pop(f, None)
            basis.pop(f)
    if "basis" in new and not new["basis"]:
        new.pop("basis")
    out = {"place": body, "record": rid, "collection": name, "key": hit["key"], "name": hit["name"],
           "before": rec.get("properties", {}).get("upstream")}
    if not confirm:
        return out
    collections_io.upsert(root, name, [new])
    keep_upstream(root, [new])
    _rebuild(root)
    return out


def keep(root, body: str, who: str | None = None) -> dict:
    """Write the answer "Keep": the place stays as it is, and the check does not flag it again."""
    line = vd.set_verdict(Path(root) / layout.VERDICTS, fit.keep_key(body), "keep")
    ubuild.build(root)
    return {"place": body, "written": line}


def run_action(root, action: dict, who: str | None = None) -> dict:
    """What a Review option does: {do: repoint, body, key} or {do: keep, body}."""
    do = (action or {}).get("do")
    if do == "repoint":
        return repoint(root, action["body"], action["key"], who=who)
    if do == "keep":
        return keep(root, action["body"], who=who)
    raise ValueError(f"no action {do!r}")
