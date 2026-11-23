"""viewcheck.py — per-collection view toggles, effective view config, and per-view readiness checks.

Every wiki view reads the built universe (and `wiki.yaml` / `rules/*.yaml`). This module
exposes three capabilities shared by `hydra-ctl view` and `hydra-mcp`:

    collections_overview(root)                  collections with prefix, counts, overrides and `views:`
    set_collection_views(root, coll, views, confirm=False)
                                                preview or write `collections.<name>.views` in hydra.yaml
    view_config(root, collection=None)          effective `radial:`, `map:`, `panel:`, icons and badges
    check_view(root, view, collection=None)     what `org`, `links`, `radial`, `map`, `timeline`, `graph` or `panel`
                                                cannot draw or draws poorly for that collection
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import yaml

from hydra import collmeta, dates, history, kinship, layout, resources, schema, yamlcache
from hydra.ingest import parse_records, resolve_prefixes
from hydra.review import cutoffs
from hydra.shape import rules
from hydra.universe import build as ubuild, layer
from hydra.wiki import badges as wbadges, conf as wconf, deals, graph as wgraph, org as worg, radial as wradial, readiness, site

VIEWS = ("org", "links", "radial", "map", "timeline", "graph", "panel")
COLLECTION_VIEWS = ("org", "links", "radial", "map", "timeline", "graph")


class ViewError(ValueError):
    pass


def _ensure_pages(root: Path) -> None:
    if not layer.is_universe(root):
        raise ViewError("this archive has no universe layer: `hydra-ctl universe init` adds one")
    if not ubuild.pages_current(root):
        ubuild.build(root)


def _manifest(root: Path) -> dict:
    p = Path(root) / layout.MANIFEST
    if not p.is_file():
        return {}
    from hydra import yamlcache
    doc = yamlcache.parse_kept(p.read_text(encoding="utf-8"))      # once per distinct text; a copy each time
    return doc if isinstance(doc, dict) else {}


_COUNTS: dict = {}                                  # collection file -> ((size, time), records): Collections asks on every visit


def _count(f: Path, root=None) -> int:
    """len(parse_records(f)), parsed again only when the file changes: compared once per request under a live wiki of
    `root` (gencache), on every call otherwise."""
    from hydra import gencache
    return gencache.kept(root if root is not None else f.parent, f"viewcheck.count:{f}",
                         lambda: len(parse_records(f.read_text(encoding="utf-8"))),
                         authored=lambda: gencache.files_stamp([f]))


def collections_overview(root) -> list[dict]:
    """Each collection in the archive: prefix, prefix source, record count, wiki override flag, and views toggles."""
    root = Path(root)
    files, _ = resources.record_files(root)
    cols = {f.stem: f for f in files}
    meta = _manifest(root)
    from hydra import manifest as manifest_mod
    cman = manifest_mod.prefix_conf(root)
    prefixes = resolve_prefixes(cols, cman, resources.archive_prefix(root))
    chosen = {c for c, v in (cman.get("collections") or {}).items() if isinstance(v, dict) and v.get("prefix")}
    meta_colls = meta.get("collections") if isinstance(meta.get("collections"), dict) else {}
    all_names = sorted(set(cols) | set(meta_colls))
    out = []
    for name in all_names:
        spec = meta_colls.get(name) if isinstance(meta_colls.get(name), dict) else {}
        raw_views = spec.get("views") if isinstance(spec.get("views"), dict) else {}
        views = {v: collmeta.enabled(raw_views.get(v)) for v in COLLECTION_VIEWS}
        recs = _count(cols[name], root) if name in cols else 0
        src = ("archive" if prefixes.get(name) == resources.archive_prefix(root)
               else "manifest" if name in chosen else "name") if name in cols else None
        out.append({
            "collection": name,
            "prefix": prefixes.get(name),
            "prefix_source": src,
            "records": recs,
            "has_wiki_overrides": bool(spec.get("wiki")),
            "title": collmeta.collection_title(meta, name),
            "views": views,
            "view_specs": {v: collmeta.specs(raw_views.get(v)) for v in COLLECTION_VIEWS if views[v]},
            "enabled_views": [v for v in COLLECTION_VIEWS if views[v]],
        })
    return out


def _resolve_focus(root, views: dict) -> dict:
    """A spec's `focus` given as a record id or an exact title becomes the entity's H (several entities: refused)."""
    from hydra import layout as _l
    pf = Path(root) / _l.UNIVERSE_PARSED / "pages.jsonl"
    if not pf.is_file():
        return views
    pages = []
    for line in pf.read_text(encoding="utf-8").splitlines():
        if line.strip():
            pages.append(json.loads(line))

    def one(f):
        if not isinstance(f, str) or f.startswith("H-"):
            return f
        hits = [p for p in pages if any(str(m).split("/", 1)[-1].split(":", 1)[-1] == f.split(":", 1)[-1]
                                        for m in p.get("members") or ())]
        if not hits:
            hits = [p for p in pages if (p.get("title") or "").casefold() == f.strip().casefold()]
        if len(hits) > 1:
            raise ViewError(f"focus {f!r} names {len(hits)} entities: " + ", ".join(
                f"{p.get('title')} ({p.get('schema')}, {p.get('h')})" for p in hits[:6]) + "; give the H")
        return hits[0]["h"] if hits and hits[0].get("h") else f

    out = {}
    for v, raw in views.items():
        if isinstance(raw, dict):
            raw = {**raw, **({"focus": one(raw["focus"])} if "focus" in raw else {})}
        elif isinstance(raw, list):
            raw = [{**x, **({"focus": one(x["focus"])} if "focus" in x else {})} if isinstance(x, dict) else x for x in raw]
        out[v] = raw
    return out


def set_collection_views(root, collection: str, views: dict | None = None, confirm: bool = False,
                         who: str | None = None, title: str | None = None) -> dict:
    """Preview (default) or write `collections.<collection>.views` and `.title` in hydra.yaml.
    Each view is true, false, a spec mapping or a list of specs (collmeta.SPEC_KEYS)."""
    root = Path(root)
    files, _ = resources.record_files(root)
    known_colls = {f.stem for f in files}
    meta = _manifest(root)
    meta_colls = meta.get("collections") if isinstance(meta.get("collections"), dict) else {}
    if collection not in known_colls and collection not in meta_colls:
        raise ViewError(f"no collection '{collection}'; have: {', '.join(sorted(known_colls)) or 'none'}")
    if title is not None and not (isinstance(title, str) and title.strip()):
        raise ViewError("title must be text (the collection's name as readers see it)")
    if views is None and title is None:
        raise ViewError(f"give a title, or views as a mapping of {{{', '.join(COLLECTION_VIEWS)}: true|false|spec}}")
    if views is not None and not isinstance(views, dict):
        raise ViewError(f"give views as a mapping of {{{', '.join(COLLECTION_VIEWS)}: true|false|spec}}")
    views = views or {}
    bad = [k for k in views if k not in COLLECTION_VIEWS]
    if bad:
        raise ViewError(f"unknown view(s): {', '.join(map(str, bad))}; valid: {', '.join(COLLECTION_VIEWS)}")
    views = _resolve_focus(root, views)
    col_entry = dict(meta_colls.get(collection) or {}) if isinstance(meta_colls.get(collection), dict) else {}
    now_raw = col_entry.get("views") if isinstance(col_entry.get("views"), dict) else {}
    now = {v: now_raw.get(v, False) for v in COLLECTION_VIEWS}
    after = dict(now)
    for k, val in views.items():
        after[k] = val
    found = collmeta.problems({k: after[k] for k in views}, collmeta.focus_checker(root))
    if found:
        raise ViewError("; ".join(found))
    on = collmeta.enabled_views(after)
    out = {"collection": collection, "title": title if title is not None else collmeta.collection_title(meta, collection),
           "now": now, "to": after, "enabled": on}
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    if views or "views" in col_entry:
        col_entry["views"] = after
    if title is not None:
        col_entry["title"] = title.strip()
    meta.setdefault("collections", {})[collection] = col_entry
    p = root / layout.MANIFEST
    p.write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    snap = history.auto(root, f"collection {collection}: {', '.join(on) or 'no views'}"
                              + (f"; title {title.strip()!r}" if title is not None else ""), who=who)
    return {**out, "written": p.relative_to(root).as_posix(), "snapshot": snap}


def view_config(root, collection: str | None = None) -> dict:
    """Effective view configuration (`radial`, `map`, `panel`, `icons`, `badge_rules`, `link_colours`, `timeline_marks`)."""
    root = Path(root)
    base = wconf.conf_doc(root)
    if collection:
        cconf = wconf.collection_conf(root, base)
        if collection not in cconf:
            # merge even if hydra.yaml has no wiki override so caller gets effective config
            conf = base
        else:
            conf = cconf[collection]
    else:
        conf = base
    from hydra.wiki import geomap, panel
    rad = {**wradial.CONF, **(conf.get("radial") or {})} if isinstance(conf.get("radial"), dict) else dict(wradial.CONF)
    map_raw = conf.get("map") if isinstance(conf.get("map"), dict) else {}
    map_cfg = {"national": list(map_raw.get("national", geomap.NATIONAL)),
               "hide": list(map_raw.get("hide", geomap.HIDE)),
               "lang": str(map_raw.get("lang") or "en")}
    panel_cfg = conf.get("panel") or [{"label": t["label"], "icon": t.get("icon"), "sections": list(t["sections"])}
                                      for t in panel.TABS]
    return {"collection": collection,
            "radial": rad,
            "map": map_cfg,
            "panel": panel_cfg,
            "link_colours": conf.get("link_colours") or {},
            "timeline_marks": conf.get("timeline_marks") or {},
            "icons": conf.get("icons") or {},
            "derived_badges": conf.get("derived_badges", True),
            "custom_badge_rules": sorted((conf.get("badge_rules") or {}).keys())}


def _in_collection(p: dict, collection: str) -> bool:
    if collection in (p.get("collection") or ()):
        return True
    return any(c.get("collection") == collection for c in p.get("citations") or ())


def _f(code: str, level: str, items: list[str], what: str, do: str) -> dict | None:
    return {"code": code, "level": level, "count": len(items), "what": what,
            "examples": items[:8], "do": do} if items else None


def check_view(root, view: str, collection: str | None = None) -> dict:
    """Check how well the archive (or one collection) is modeled for `view`."""
    root = Path(root)
    if view not in VIEWS:
        raise ViewError(f"view must be one of {', '.join(VIEWS)}")
    _ensure_pages(root)
    schema.load(root=root)
    w = site.Wiki(root)
    pages = [w.pages[b] for b in w.listed if not collection or _in_collection(w.pages[b], collection)]
    bodies = {p["body"] for p in pages}
    findings: list[dict | None] = []

    if view == "org":
        findings = _check_org(root, w, pages, bodies)
    elif view == "links":
        findings = _check_links(w, pages, bodies)
    elif view == "radial":
        findings = _check_radial(w, pages, bodies)
    elif view == "map":
        findings = _check_map(root, w, pages, bodies, collection)
    elif view == "timeline":
        findings = _check_timeline(w, pages)
    elif view == "panel":
        findings = _check_panel(root, w, pages)
    elif view == "graph":
        findings = _check_graph(w, pages, bodies)

    if collection and view in COLLECTION_VIEWS:
        raw = ((_manifest(root).get("collections") or {}).get(collection) or {}).get("views")
        if isinstance(raw, dict) and view in raw:
            bad = collmeta.problems({view: raw[view]}, collmeta.focus_checker(root))
            findings.append(_f("view-spec", "warning", bad, f"the {view} handle in hydra.yaml is not usable",
                               "fix `collections.<name>.views` (spec keys: " + ", ".join(collmeta.SPEC_KEYS)
                               + "; a focus is a record id that exists)"))
    clean = [x for x in findings if x]
    return {"view": view, "collection": collection, "pages_checked": len(pages),
            "ok": not any(x["level"] in ("error", "warning") for x in clean),
            "findings": clean}


def _check_org(root: Path, w: site.Wiki, pages: list[dict], bodies: set[str]) -> list[dict | None]:
    post = w.reg.roles.POST
    tenure = set(readiness.tenure(w.reg))
    no_org = [p["title"] for p in pages if p["schema"] == post
              and not any(b["prop"] == "organization" for b in p.get("infobox") or ())]
    no_role_badge = [w.title(p["body"], qualified=False) for p in pages if p["schema"] == post
                     and worg._role(w.reg, w.title(p["body"], qualified=False)) is None]
    undated_tenures = [f"{p['title']}: {r.get('verb')} {w.title(r['other']) if r.get('other') in w.pages else r.get('name', '')}"
                       for p in pages for r in p.get("relations") or ()
                       if r.get("edge") in tenure and r.get("side") == "source"
                       and not (r.get("startDate") or r.get("endDate") or r.get("date"))]
    bodies_with_posts = {v["body"] for p in pages if p["schema"] == post
                         for b in p.get("infobox") or () if b["prop"] == "organization"
                         for v in b.get("values") or () if v.get("body") in w.pages}
    # A body with posts but no parent in the tree sits as its own root unless it has sub-bodies
    kids = {p["parents"][-1] for p in w.pages.values() if p.get("parents") and p["parents"][-1] in w.listed}
    orphan_bodies = [w.title(b) for b in sorted(bodies_with_posts)
                     if b in bodies and not (w.pages[b].get("parents") or ()) and b not in kids]
    off = resources.defaults_off(root)
    compiled = rules.compile_rules(
        None if "generic" in off else (yamlcache.load(root / layout.DEFAULT_POSITIONS) or None),
        None if "hierarchy" in off else (yamlcache.load(root / layout.POSITIONS) or None),
    )
    pos_rules = compiled["positions"]
    unranked_roles: Counter[str] = Counter()
    ranked_edges = tenure | {"Membership", "Employment", "Directorship"}     # a GeoLink's role (seat, born) is no rank
    for p in pages:
        for r in p.get("relations") or ():
            if r.get("edge") not in ranked_edges:
                continue
            val = str(r.get("role") or "").strip()
            if val and rules.canonical(val, pos_rules) is None:
                unranked_roles[val] += 1
    return [
        _f("org.post-no-org", "warning", no_org, "Position entries with no `organization`",
           "add `organization` on each Position record so it sits under its body"),
        _f("org.post-no-badge", "info", no_role_badge, "post titles matching no role badge rule",
           "check post titles or add a `badge_rules:` rule (group: role) in wiki.yaml"),
        _f("org.body-no-parent", "info", orphan_bodies, "bodies holding posts with no parent body in the placement tree",
           "add a Membership (`role: unit`) to the parent body if one is stated, or verify it is a top-level root"),
        _f("org.undated-tenure", "warning", undated_tenures, "tenure edges with no startDate, endDate or date",
           "add `startDate` / `endDate` from the source so incumbents and ordering are accurate"),
        _f("org.unranked-roles", "info", [f"{k} ({n}x)" for k, n in unranked_roles.most_common()],
           "role titles that match no position in positions.yaml",
           "keep the source's exact role words, and propose `set_positions` if the owner wants them ranked"),
    ]


def _check_links(w: site.Wiki, pages: list[dict], bodies: set[str]) -> list[dict | None]:
    isolated = []
    bare_names = []
    for p in pages:
        rels = p.get("relations") or ()
        linked_in_set = [r for r in rels if r.get("other") in bodies and r.get("other") != p["body"]]
        if not linked_in_set:
            isolated.append(f"{p['title']} ({p['schema']})")
        for r in rels:
            if r.get("red") or r.get("unresolved"):
                bare_names.append(f"{p['title']}: {r.get('verb')} {r.get('name')}")
    return [
        _f("links.isolated", "info", isolated, "entries with no link to another entry in this set",
           "check whether relationships or memberships are missing from the source"),
        _f("links.bare-names", "warning", bare_names, "links resolved to bare names (red or ambiguous)",
           "write records for missing stubs (`stubs`) or answer reference questions (`open_questions`)"),
    ]


def _check_radial(w: site.Wiki, pages: list[dict], bodies: set[str]) -> list[dict | None]:
    rad = wradial.model(w, site.Links(static=False))
    unplaced_set = set(rad.get("unplaced") or ())
    unplaced = [f"{w.title(p['body'])} ({p['schema']})" for p in pages if p["body"] in unplaced_set]
    hub_lim = (rad.get("conf") or {}).get("hub", 12)
    hide_links = set((rad.get("conf") or {}).get("hide_links") or ())
    deg: Counter[str] = Counter()
    edge_counts: Counter[str] = Counter()
    for a, b, edge, _, _ in rad.get("edges") or ():
        if a in bodies or b in bodies:
            edge_counts[edge] += 1
        if a in bodies:
            deg[a] += 1
        if b in bodies:
            deg[b] += 1
    hubs = [f"{w.title(b)} ({n} links)" for b, n in deg.most_common() if n > hub_lim]
    hidden_dominant = [f"{e} ({n} edges)" for e, n in edge_counts.most_common() if e in hide_links and n > 0]
    return [
        _f("radial.unplaced", "info", unplaced, "entries in no placement tree (shown only when centred)",
           "add parent/membership/position relationships when the source states them"),
        _f("radial.hubs", "info", hubs, f"entries with more than hub ({hub_lim}) links (capped when centred)",
           "expected for hubs; adjust `radial: hub:` in wiki.yaml if needed"),
        _f("radial.hidden-links", "info", hidden_dominant,
           "link types present in this set that `radial: hide_links:` starts switched off",
           "note that readers must toggle those link types on in `/radial`, or update `wiki.yaml`"),
        _f("radial.dominant-ribbon", "info", _dominant_ribbons(rad, bodies),
           "ribbons in the grouped Radial that carry more than half of the links between groups",
           _shape(9, "give the entries behind the big ribbon a finer group (a house, a body), and record the "
                     "other link types the sources state")),
    ]


def _shape(n: int, what: str) -> str:
    """A finding's `do`: the practice and the section of views/shaping that describes it."""
    return f'{what} (practice: guide("views/shaping", "{n}"))'


RIBBON_SHARE = 0.5          # a ribbon carrying more than this share of the between-group links drowns the others
RIBBON_MIN = 6              # between-group links needed before a share means anything


def _dominant_ribbons(rad: dict, bodies: set[str]) -> list[str]:
    """The ribbons of the grouped Radial as it first opens: links between two different groups, the
    families it starts off (Family, when over half) and the link types `radial: hide_links:` hides left out.
    Those that hold more than RIBBON_SHARE of them."""
    conf = rad.get("conf") or {}
    hide_types = set(conf.get("hide") or ())
    nodes = rad.get("nodes") or {}
    arcs = (rad.get("grouping") or {}).get("arcs") or {}
    of = (rad.get("grouping") or {}).get("of") or {}
    skip_links = set(conf.get("hide_links") or ())
    keep = [e for e in rad.get("edges") or ()
            if e[0] in bodies and e[1] in bodies and e[0] != e[1] and e[2] not in skip_links
            and nodes.get(e[0], {}).get("s") not in hide_types and nodes.get(e[1], {}).get("s") not in hide_types]
    fam: Counter[str] = Counter(wradial.family_of(e[2]) for e in keep)
    off = set(wradial.default_off(dict(fam)))
    ribbons: Counter[tuple[str, str]] = Counter()
    for a, b, edge, *_ in keep:
        if wradial.family_of(edge) in off or of.get(a) == of.get(b) or a not in of or b not in of:
            continue
        ribbons[tuple(sorted((of[a], of[b])))] += 1
    total = sum(ribbons.values())
    if total < RIBBON_MIN or len(ribbons) < 2:
        return []
    name = lambda k: (arcs.get(k) or {}).get("t") or k
    return [f"{name(a)} - {name(b)} ({n} of {total} links)" for (a, b), n in ribbons.most_common()
            if n > RIBBON_SHARE * total]


def _check_map(root: Path, w: site.Wiki, pages: list[dict], bodies: set[str], collection: str | None = None) -> list[dict | None]:
    from hydra.geo import located, query as gquery
    from hydra.wiki import geomap
    try:
        m = gquery.load(root)
    except gquery.GeoError:
        m = None
    extra = [_f("map.feature-no-archetype", "info", _features_no_archetype(root, [p for p in w.pages.values() if not collection or _in_collection(p, collection)]),
                "drawn shapes (Features) that fit no archetype, so the Atlas gives them no icon or colour",
                _shape(7, "give each Feature an archetype that fits it (a real one from `archetypes`, or a "
                          "`decisions` confirmation), never one made up to fill the gap")),
             _f("map.context-available", "info", _contexts_available(root),
                "geographic context layers in installed packages that this archive does not carry",
                _shape(8, "tell the person which context layer fits; adding a package is theirs to confirm"))]
    if m is None:
        return [_f("map.no-geo", "info", [f"{len(pages)} pages"], "no geo build output yet",
                   "run `geo_enable` if needed and `site` entities with places"), *extra]
    national = set(geomap._types(w, "national", geomap.NATIONAL))
    hide = set(geomap._hide(w))
    from hydra.geo import conf as gconf
    gc = gconf.load(root)

    def _place_expected(sch: str) -> bool:
        """The archive's geo rules expect a place for this type (a seat, a footprint, a location); persons, vessels,
        aircraft and events may well have none stated."""
        if schema.is_a(sch, "Vessel") or schema.is_a(sch, "Airplane") or schema.is_a(sch, "Event"):
            return False
        return bool(gconf.primary_roles(gc, sch) or gconf.expect(gc, sch))
    no_place, no_place_optional, country_hidden, posts_hidden = [], [], [], []
    for p in pages:
        b, s = p["body"], p["schema"]
        if s in ("Place", "Feature") or schema.is_a(s, "Document"):
            continue
        row = m.rows.get(b) or {}
        if s in hide or w.type_label(s) in hide or s == w.reg.roles.POST:
            posts_hidden.append(f"{p['title']} ({s})")
            continue
        if not row.get("primary"):
            if row.get("countries"):
                if s not in national and w.type_label(s) not in national:
                    country_hidden.append(f"{p['title']} ({s}: {', '.join(row['countries'])})")
            elif not [x for x in row.get("geolinks") or () if x.get("role") != "country"]:
                (no_place if _place_expected(s) else no_place_optional).append(f"{p['title']} ({s})")
    no_primary = []
    for p in pages:
        b, sch = p["body"], p["schema"]
        row = m.rows.get(b) or {}
        sits = [x for x in row.get("geolinks") or () if x.get("role") != "country"]
        if sits and not row.get("primary") and sch not in ("Place", "Feature") and not schema.is_a(sch, "Document"):
            roles = sorted({str(x.get("role") or "") for x in sits if x.get("role")})
            no_primary.append(f"{p['title']} ({sch}: {len(sits)} place{'s' if len(sits) != 1 else ''}"
                              + (f", {', '.join(roles)}" if roles else "") + ")")
    refs = gquery.place_references(root, bodies)
    ref_items = [f"{r['title']} ({r['schema']}): {r['prop']} = {r['value']}" for r in refs]
    own_f = [f for f in m.findings if not f.get("body") or f["body"] in bodies]
    own_findings = [f"{f.get('title') or f.get('code')}: {f['message']}" for f in own_f]
    return [
        _f("map.no-place", "warning", no_place, "entries of a type that should have a place, with no place and no country",
           "check kept sources and `site` stated locations (`geo_resolve` + `site`)"),
        _f("map.no-place-optional", "info", no_place_optional,
           "persons, vessels, aircraft and events with no place and no country stated",
           "site one only when a kept source states it; otherwise leave it, nothing is missing"),
        _f("map.country-only-hidden", "info", country_hidden,
           "entries known only by country that start hidden (non-national types)",
           "resolve stated city/address/coordinates from sources (`site`), or leave hidden if only country is stated"),
        _f("map.place-references", "warning", ref_items,
           "entries with raw geographic text (`birthPlace`, `address`, `location`, `registrationPort`) and no GeoLink",
           "verify against kept sources, resolve via `geo_resolve`, and bind with `site` (`{\"register\": key}` or point)"),
        _f("map.hidden-by-default", "info", posts_hidden,
           "posts or hidden types switched off by default on `/map`",
           "expected unless `wiki.yaml map: hide:` or posting geometry changes"),
        _f("map.geo-findings", "warning" if any(f.get("level") == "warning" for f in own_f) else "info", own_findings, "geo build findings (`geo.invalid`, `geo.role-shape`, etc.)",
           "inspect with `geo_report` / `geo_locate` and fix via `edit_geolink` or `transform_geometry`"),
        _f("map.no-primary", "info", no_primary,
           "entries with places of their own but no primary place, so the Atlas draws them nowhere",
           _shape(6, "pick the one place that is where the entry is (`geo_aspects`, then `set_primary`), only when a "
                     "kept source makes that clear; leave a person's birth place as a place, not a position")),
        *extra,
    ]


def _features_no_archetype(root: Path, pages: list[dict]) -> list[str]:
    """Features in scope that fit no archetype (the Atlas colours and icons a Feature by its archetype)."""
    from hydra import archetypes as A
    feats = {p["body"]: p for p in pages if p["schema"] == "Feature"}
    if not feats:
        return []
    try:
        defs = A.definitions(root)
        fit = A.fits(A.measure(root, feats, defs), defs)
    except (A.ArchetypeError, OSError):
        return []
    return [p["title"] for b, p in sorted(feats.items(), key=lambda kv: kv[1]["title"]) if not fit.get(b)]


def _contexts_available(root: Path) -> list[str]:
    """Context layers (boundaries, features) of packages installed on this machine that the archive's lock does not use."""
    from hydra import packages
    from hydra.geo import registerdata
    try:
        used = {(p["name"], p["version"]) for p in packages.active(root)}
        out = []
        for p in packages.installed(root):
            if (p["name"], p["version"]) in used:
                continue
            for g in p["manifest"].get("provides", {}).get("geo", []):
                if g.get("layer") and g["layer"] not in registerdata.LAYERS:
                    out.append(f"{p['name']} {p['version']}: {g['layer']}")
        return sorted(set(out))
    except Exception:       # a broken package store must not stop a view check
        return []


def _check_timeline(w: site.Wiki, pages: list[dict]) -> list[dict | None]:
    person = w.reg.roles.PERSON
    tenure = set(readiness.tenure(w.reg))
    no_dates, bad_dates, end_no_start = [], [], []
    open_ends, round_dates = [], []
    for p in pages:
        if p["schema"] == person:
            has_life = any(b["prop"] in ("birthDate", "deathDate") for b in p.get("infobox") or ())
            has_tenure = any(r.get("edge") in tenure and (r.get("startDate") or r.get("endDate") or r.get("date"))
                             for r in p.get("relations") or ())
            if not (has_life or has_tenure):
                no_dates.append(p["title"])
        for b in p.get("infobox") or ():
            if b["prop"] in ("birthDate", "deathDate", "incorporationDate", "dissolutionDate"):
                for v in b.get("values") or ():
                    raw = str(v.get("value") or "").strip()
                    if raw and dates.bounds(raw) is None:
                        bad_dates.append(f"{p['title']}.{b['prop']} = {raw!r}")
                    elif _round_day(raw, b["prop"]) and not v.get("approx"):
                        round_dates.append(f"{p['title']}.{b['prop']} = {raw}")
        for r in p.get("relations") or ():
            if r.get("side") != "source":
                continue
            for prop in ("startDate", "endDate", "date"):
                raw = str(r.get(prop) or "").strip()
                if raw and dates.bounds(raw) is None:
                    bad_dates.append(f"{p['title']}.{r.get('edge')}.{prop} = {raw!r}")
                elif raw and _round_day(raw, prop) and not (r.get("approx") or {}).get(prop):
                    round_dates.append(f"{p['title']}.{r.get('edge')}.{prop} = {raw}")
            if (r.get("edge") in cutoffs.KINDS and r.get("rec") and r.get("startDate") and not r.get("endDate")
                    and not r.get("inferred") and not r.get("answered")):
                other = w.title(r["other"]) if r.get("other") in w.pages else r.get("name", "")
                open_ends.append(f"{p['title']}: {r.get('edge')} {other} (from {r['startDate']})")
            if r.get("edge") in tenure and r.get("endDate") and not (r.get("startDate") or r.get("date")):
                other = w.title(r["other"]) if r.get("other") in w.pages else r.get("name", "")
                end_no_start.append(f"{p['title']}: {r.get('verb')} {other} (ended {r['endDate']})")
    return [
        _f("timeline.people-undated", "info", no_dates, "people with no birth, death or tenure year",
           "add birth/death or tenure dates when stated in kept sources"),
        _f("timeline.unparsed-dates", "warning", bad_dates, "dates the date parser cannot place on the timeline",
           "write dates as YYYY, YYYY-MM, YYYY-MM-DD, or supported qualifiers (`c. YYYY`, `before YYYY`, `1950s`)"),
        _f("timeline.end-without-start", "info", end_no_start, "tenures with an `endDate` but no `startDate`",
           "check the source for the start year; leave blank if the source omits it"),
        _f("timeline.open-ends", "info", open_ends,
           "posts, jobs and memberships with a start and no end, drawn fading with a `?` until someone answers",
           _shape(3, "answer each in the Review page's open ends (the person's call), or add the end the source "
                     "states; never invent one")),
        _f("timeline.approx-unmarked", "info", round_dates,
           "dates on 1 January (starts) or 31 December (ends) with no approximate mark: a bare year written as a day",
           _shape(2, "when the source gives only the year, write the year; when it says circa, a decade, before "
                     "or after, keep that mark in `_meta.approx`")),
    ]


def _round_day(raw: str, prop: str) -> bool:
    """A full day that is the first of the year for a start (or date), the last of it for an end: how a bare year looks
    once something has padded it."""
    if len(raw) != 10:
        return False
    return raw[4:] == ("-12-31" if prop in ("endDate", "deathDate", "dissolutionDate") else "-01-01")


def _check_panel(root: Path, w: site.Wiki, pages: list[dict]) -> list[dict | None]:
    kin = kinship.load(root)
    fam_outside, bad_asset, event_summary = [], [], []
    no_share, no_parties = [], []
    # Check Event.summary via claims.jsonl for pages in scope
    event_bodies = {p["body"]: p["title"] for p in pages if p["schema"] == "Event"}
    rec_to_event = {}
    for b in event_bodies:
        for mem in w.pages[b].get("members") or ():
            if mem.startswith("self/"):
                rec_to_event[mem.split("/", 1)[1]] = b
    if rec_to_event:
        for c in resources.read_jsonl(root / layout.CLAIMS_JSONL):
            if c.get("prop") == "summary" and c.get("record") in rec_to_event and str(c.get("value") or "").strip():
                b = rec_to_event[c["record"]]
                event_summary.append(f"{event_bodies[b]} (record {c['record']})")
    by_title: dict[str, list[dict]] = {}
    for q in w.pages.values():
        by_title.setdefault(q["title"].casefold(), []).append(q)
    is_ownable = lambda s: schema.is_a(s, "Asset") and (not schema.is_a(s, "LegalEntity") or schema.is_a(s, "Company"))
    for p in pages:
        for r in p.get("relations") or ():
            if r.get("side") != "source":
                continue
            if r.get("edge") == w.reg.roles.KIN:
                rel_word = str(r.get("relationship") or "").strip()
                if rel_word and not any(kin.is_(rel_word, k) for k in ("parent", "child", "sibling", "spouse")):
                    fam_outside.append(f"{p['title']}: {rel_word!r}")
            if r.get("edge") == w.reg.roles.OWNERSHIP:
                if deals.pct(r) is None:
                    no_share.append(f"{p['title']} -> {w.title(r['other']) if r.get('other') in w.pages else r.get('name', '')}")
                if r.get("other") in w.pages:
                    other_schema = w.pages[r["other"]]["schema"]
                    if not is_ownable(other_schema):
                        bad_asset.append(f"{p['title']} -> {w.title(r['other'])} ({other_schema})")
                else:
                    hits = by_title.get(str(r.get("name") or "").casefold(), ())
                    if hits and all(not is_ownable(h["schema"]) for h in hits):
                        bad_asset.append(f"{p['title']} -> {r.get('name')} ({hits[0]['schema']})")
    for p in pages:
        if p["schema"] == w.reg.roles.EVENT and (w.first(p["body"], "amount") or w.first(p["body"], "currency")) \
                and not w.tx.get(p["body"]):
            price = " ".join(str(x) for x in (w.first(p["body"], "amount"), w.first(p["body"], "currency")) if x)
            no_parties.append(f"{p['title']} ({price})")
    return [
        _f("panel.family-unknown-word", "warning", sorted(set(fam_outside)),
           "Family words outside kinship.yaml (cannot build parent/sibling/spouse panel)",
           "use a kinship.yaml word or ask the owner to add the word to `.hydra/rules/kinship.yaml`"),
        _f("panel.ownership-non-asset", "warning", sorted(set(bad_asset)),
           "Ownership targeting a schema that is not an Asset",
           "use `Membership` or `Representation` instead of `Ownership` when the target is not an Asset"),
        _f("panel.event-summary", "warning", sorted(set(event_summary)),
           "Event records storing text in `summary` (not rendered; panel/lead reads `description`)",
           "move Event summary text to `description` with `amend_records`"),
        _f("panel.ownership-no-share", "info", sorted(set(no_share)),
           "Ownership records with no `percentage`, shown as \"not recorded\" in the Owners table",
           _shape(5, "add `percentage` (a number, as the source states it) and the deal's `transaction`; leave "
                     "it out when no kept source gives a share")),
        _f("panel.deal-no-parties", "info", sorted(set(no_parties)),
           "priced Events (an `amount` or `currency`) that no Ownership or Representation names as its `transaction`, "
           "so the deal page lists nobody",
           _shape(5, "record who bought, sold or acted (Ownership, Representation) with `transaction` set to the "
                     "Event; leave it if no source says")),
    ]


GRAPH_HUB = 25              # links one entry may carry before the Graph centres a hairball on it
GENERIC_EDGES = ("Family", "Associate")


def _check_graph(w: site.Wiki, pages: list[dict], bodies: set[str]) -> list[dict | None]:
    m = wgraph.model(w, site.Links(static=False))
    scope = bodies & set(m["nodes"])
    inscope = [e for e in m["edges"] if e[0] in scope and e[1] in scope and e[0] != e[1]]
    types: Counter[str] = Counter(e[2] for e in inscope)
    on = set(wgraph._default_edges(dict(types)))
    live = [e for e in inscope if e[2] in on]
    adj: dict[str, set[str]] = {}
    for a, b, *_ in live:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    left, biggest = set(adj), 0
    while left:
        comp, todo = set(), [next(iter(left))]
        while todo:
            x = todo.pop()
            if x not in comp:
                comp.add(x)
                todo += adj[x] - comp
        left -= comp
        biggest = max(biggest, len(comp))
    hair = [f"{m['nodes'][b]['t']} ({len(n)} links)" for b, n in sorted(adj.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            if len(n) > GRAPH_HUB]
    if biggest > wgraph.CAP:
        hair.insert(0, f"the largest connected group holds {biggest} entries; the Graph draws {wgraph.CAP}")
    untyped = []
    for p in pages:
        if p["body"] not in scope:
            continue
        for r in p.get("relations") or ():
            if (r.get("side") == "source" and r.get("other") in scope and r["other"] != p["body"]
                    and (not r.get("verb") or (r.get("edge") in GENERIC_EDGES and not str(r.get("relationship") or "").strip()))):
                untyped.append(f"{p['title']} {r.get('edge')} {w.title(r['other'])}")
    return [
        _f("graph.hairball", "info", hair,
           f"the Graph's first view is a hairball: one connected group over {wgraph.CAP} entries, or entries with more than {GRAPH_HUB} links",
           _shape(9, "give the collection a handle with a focus and a depth, so it opens on a neighbourhood, and "
                     "split a hub's links by their real types")),
        _f("graph.untyped-links", "info", sorted(set(untyped)),
           "Family or Associate links with no relationship word, drawn with the generic label of the field",
           _shape(1, "write the word the source uses (father, wife, handler, co-author) as the record's `relationship`, "
                     "or the specific record type (Ownership, Directorship) when the source says what it is")),
    ]
