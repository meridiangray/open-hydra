"""viewside.py — THE right rail: one component for every page with a side panel (the charts: Graph, Radial, Org Chart,
Timeline, Atlas; and Review, Labels, Rolodex, Collections, Sources). `assets/viewside.js` (HydraSide) runs it; a page gives it
its nodes, link types and sets, and fills Selected when an entry is clicked. Every page filters by one logic: entry types and
link types (and their kinds) switched off, only some collections, groups or archetypes (wiki.yaml `radial:` sets what starts
switched off).

    (page)     Collections and Sources: the page's own pane (the collection, the outlet or article picked), first
    Features   the entries the view holds that are drawn on the Atlas: each with its place and the role it has
               there, as a list or as cards; a click selects it
    Filter     domains (presets of types, links and archetypes), types, archetypes, collections, groups, link kinds
               and link types, then whatever the view adds
    Selected   THE card: the entry last clicked: its icon or portrait, its kind, what the wiki's infobox says first
               (fetched from /card/<body>.json on the live wiki), icons to open it elsewhere, its relations (the server's
               groups), then the view's own groups
    Chat       the conversation (act.js HydraChat)

Under Filter, Selected and the page's pane, the entity list (Entities | Favorites) and the one Find: the view's entities by
name and alias (`al`), whatever the Filter keeps, then the archive's other entities (/act/find, actdata.find).

`data(wiki, L, bodies, view)` is what the rail reads besides the view's own model: the icons, which entries fit which
archetype, the Features list, aliases and where else each entry can be opened. `nodes(wiki, extra)` is the nodes of a page
whose rail lists the archive's entities (Collections, Sources).
"""
from __future__ import annotations

import json
from pathlib import Path

from hydra.wiki.pages import facets
from hydra.wiki.look import assets, icons, palettes
from hydra.shape import archetypes as A, domains
from hydra.schema import loader as hschema
from hydra.archive import collmeta, layout
from hydra.geo import aspects as gaspects, atlasstyle, conf as gconf, draw as gdraw, query
from hydra.geo.countries import countries

# what the Filter's link kinds group link types into
LINK_KINDS = (("family", "Family", ("Family", "Associate")),
              ("work", "Work and posts", ("Employment", "Membership", "Directorship", "Occupancy", "Representation")),
              ("money", "Ownership and money", ("Ownership", "Payment", "Debt", "Succession")),
              ("place", "Places", ("GeoLink",)))
ACTIONS = ("wiki-w", "target", "network", "map-pin", "zoom-in", "crosshair", "move", "x", "check", "list", "layout-grid", "link", "grip-vertical",
           "star", "search", "crown", "stack-2", "users", "git-fork",
           "arrow-left-right", "panel-left-close", "panel-left-open", "panel-right-close", "panel-right-open",
           "route", "train-track", "plane", "building", "trees", "type", "landmark", "map", "grid-2x2", "house",
           "layers", "hourglass", "chart-donut-3", "affiliate", "sitemap", "plus", icons.PLACEHOLDER)


def html(page: bool = False) -> str:
    """The right rail's markup (wrap it with the stage in a `.vwrap`), then the script that runs it. `page`: a first tab
    for the page's own pane (Collections' collection, Sources' outlet or article), named and filled by `side.page()`."""
    return ("<aside class=vside data-right-rail>"
            "<div class=vs-tabs role=tablist>"
            + ("<button type=button role=tab data-tab=page aria-selected=false hidden></button>" if page else "") +
            "<button type=button role=tab data-tab=feat aria-selected=false>Features <small></small></button>"
            "<button type=button role=tab data-tab=filter aria-selected=true>Filter <small></small></button>"
            "<button type=button role=tab data-tab=sel aria-selected=false disabled>Selected</button>"
            "<button type=button role=tab data-tab=chat aria-selected=false>Chat</button>"
            "<span class=grow></span>"
            "<button type=button class=vs-side aria-label='Move this column to the other side' title='Move this column to the other side'></button>"
            "<button type=button class=vs-fold aria-expanded=true aria-label='Show or hide this column' title='Show or hide this column'></button></div>"
            + ("<div class='vs-pane vs-page' data-pane=page role=tabpanel hidden></div>" if page else "") +
            "<div class='vs-pane vs-feat' data-pane=feat role=tabpanel hidden>"
            "<div class=vs-head><span class=grow></span><span class=seg role=group aria-label='Show as'>"
            "<button type=button data-as=list aria-label='As a list' title='As a list'></button>"
            "<button type=button data-as=cards aria-label='As cards' title='As cards'></button></span></div>"
            "<div class=vs-feats></div></div>"
            "<div class=vs-pane data-pane=filter role=tabpanel>"
            "<div class=vs-head><span class=grow></span><button type=button class=vs-reset>Reset</button></div>"
            "<div class=vs-body></div>"
            "</div>"
            "<div class='vs-pane vs-sel' data-pane=sel role=tabpanel hidden></div>"
            "<div class='vs-pane vs-chat' data-pane=chat role=tabpanel hidden></div>"
            "<div class=vs-split role=separator aria-orientation=horizontal tabindex=0 aria-label='Size the list of entities'></div>"
            "<section class=vs-hits aria-label=Entities><div class=vs-hits-h></div>"
            "<input type=search class=vs-find placeholder='Find…' aria-label='Find an entity' autocomplete=off>"
            "<div class='vs-hitlist vs-feats as-list' tabindex=0></div></section>"
            "</aside>"
            f"{assets.tag('sourcepick.js')}{assets.tag('viewside.js')}")


def tools(inner: str) -> str:
    """A chart's own tools (its modes, layout, focus and Fit) as a small icon toolbar inside its window, at the top left
    (the top right when the rail stands at the left); put it first in the `.vwrap`. The rail's Find does the finding."""
    return f"<div class='vtools radial-bar' role=toolbar aria-label='Chart tools'>{inner}</div>"


def tool(wiki, id: str, icon: str, label: str) -> str:
    """One icon button of `tools` (Fit: `maximize`)."""
    return (f"<button type=button id={id} class=vt-icon title='{label}' aria-label='{label}'>"
            f"{icons.svg(wiki.root, icon, 16)}</button>")


def link_order(wiki) -> list[str]:
    """The archive's link types in the order Symbology lists them (look/symbology.py): the order the charts hand out
    the categorical slots in, so a type keeps its colour whatever a filter hides."""
    return sorted({r["edge"] for b in wiki.listed for r in wiki.pages[b]["relations"] if r.get("side") == "source"})


def chart_tools(wiki, inner: str) -> str:
    """`tools(inner)` plus the palette picker, both inside the chart's `.vwrap`: the picker sits at the top right of the
    chart's panel on the toolbar's line (assets/chartpal.js draws it and places it; it also sets the reader's palette on
    <html> before the chart reads a colour); wiki.yaml `chart_palette:` is the archive's default."""
    default = str(wiki.conf.get("chart_palette") or palettes.DEFAULT["categorical"])
    default = default if default in palettes.PALETTES else palettes.DEFAULT["categorical"]
    names = json.dumps({k: palettes.PALETTES[k]["name"] for k in palettes.categorical()}, ensure_ascii=False, separators=(",", ":"))
    return (tools(inner) + f"<span class=chartpal id=chartpal data-default={default} data-palettes='{names}'></span>"
            f"{assets.tag('chartpal.js')}")


def graph_modes(wiki, cur: str) -> str:
    """Radial | Directed (graphmode.js), as two icons."""
    b = lambda m, label, ic: (f"<button type=button data-m={m} class=vt-icon aria-pressed={'true' if m == cur else 'false'} "
                              f"title={label} aria-label={label}>{icons.svg(wiki.root, ic, 16)}</button>")
    return (f"<span class='seg vt-seg' id=graph-mode role=group aria-label=Mode data-mode={cur}>"
            f"{b('radial', 'Radial', 'chart-donut-3')}{b('directed', 'Directed', 'affiliate')}</span>")


def memberships(wiki):
    """-> (of, names): of(body) gives {"c": [...], "g": [...]}, its collections and groups as indices into
    names()["collection"] and names()["group"], which hold every one met so far. Every view's column filters by these."""
    sets = {"collection": {}, "group": {}}
    label = {"collection": lambda k: collmeta.collection_title(wiki.root, k), "group": lambda k: wiki.cat_label("group", k)}
    uni = wiki.report.get("collections") or {}

    def ids(kind, keys):
        got = sets[kind]
        for k in keys:
            if k not in got:                    # a label once per key (it reads hydra.yaml), not once per entry
                got[k] = (len(got), label[kind](k))
        return sorted(got[k][0] for k in keys)

    def of(b):
        p = wiki.pages[b]
        return {"c": ids("collection", [*(p.get("collection") or ()), *((uni.get(k) or {}).get("title", k)
                                                                      for k in p.get("collections") or ())]),
                "g": ids("group", [key for kind, key in wiki.page_cats.get(b, ()) if kind == "group"])}
    return of, lambda: {kind: [name for _, name in sorted(v.values())] for kind, v in sets.items()}


def geo_model(wiki):
    """The geo output, read once per wiki (the wiki is made afresh after every rebuild)."""
    got = getattr(wiki, "_geo_model", None)
    if got is None:
        try:
            got = query.load(wiki.root) if (wiki.root / layout.GEO_PARSED / "located.jsonl").is_file() else False
        except query.GeoError:
            got = False
        wiki._geo_model = got
    return got or None


def geo_roles(wiki) -> dict:
    return gconf.load(wiki.root)["roles"]


def placed(wiki, body: str) -> bool:
    """Is this entry on the map (a place of its own, or its country)? (geomap.placed re-exports it.)"""
    m = geo_model(wiki)
    row = (m.rows.get(body) if m else None) or {}
    if row.get("primary"):
        return True
    known = countries()
    return any(c in known for c in row.get("countries") or ())


def edit_kinds(wiki) -> dict | None:
    """What + Feature offers (hydra/geo/draw.py): none on a wiki that cannot write. (geomap.edit_kinds re-exports it.)"""
    if not wiki.writable:
        return None
    return gdraw.kinds(wiki.root)


def nodes(wiki, extra=()) -> dict:
    """{nodes, sets} for a page whose rail lists the archive's entities (Collections, Sources): every listed entry, and
    `extra` bodies the page links to, each {t, s, k, c, g} as the charts' nodes."""
    of, names = memberships(wiki)
    bodies = [b for b in dict.fromkeys([*sorted(wiki.listed), *extra]) if b in wiki.pages]
    out = {b: {"t": wiki.title(b), "s": wiki.pages[b]["schema"], "k": wiki.type_label(wiki.pages[b]["schema"]), **of(b)} for b in bodies}
    return {"nodes": out, "sets": names()}


def _chain(schema: str) -> tuple[str, ...]:
    try:
        return hschema.ancestors(schema) or (schema,)
    except Exception:                                     # a schema the model does not know (Place, GeoLink)
        return (schema,)


def presets(wiki, bodies, arch: dict) -> list[dict]:
    """The Domains presets (hydra/domains.py) that keep at least one of `bodies`: {id, l, i, n: entries kept,
    t: the view's schemas kept (null: all), links: link types kept (null: all), a: archetypes}."""
    try:
        defs = domains.presets(wiki.root)
    except (domains.DomainError, OSError) as exc:        # a broken file: the views still open
        print(f"hydra: domains: {exc}")
        return []
    fit = {b: [x[0] for x in xs] for b, xs in arch["fit"].items()}
    chains = {s: _chain(s) for s in {wiki.pages[b]["schema"] for b in bodies}}
    out = []
    for pid, d in defs.items():
        n = sum(domains.keeps(d, chains[wiki.pages[b]["schema"]], fit.get(b, ())) for b in bodies)
        if n:
            out.append({"id": pid, "l": d["label"], "i": d["icon"], "n": n,
                        "t": sorted(s for s, c in chains.items() if any(t in c for t in d["types"])) if d["types"] else None,
                        "links": d["links"] or None, "a": d["archetypes"] or None})
    return out


def membership(wiki, bodies) -> dict:
    """{labels: [[domain id, label]], of: {body: [domain ids]}}: the Domains presets each of `bodies` falls in (the Review menu
    groups its entity questions by them). Kept on the wiki until its archetype stamp changes."""
    arch = archetypes(wiki, bodies)
    kept = getattr(wiki, "_domof", None)
    if kept and kept[0] == (frozenset(bodies), id(arch)):
        return kept[1]
    out = {"labels": [], "of": {}}
    try:
        defs = domains.presets(wiki.root)
    except (domains.DomainError, OSError) as exc:
        print(f"hydra: domains: {exc}")
        defs = {}
    fit = {b: [x[0] for x in xs] for b, xs in arch["fit"].items()}
    chains = {sc: _chain(sc) for sc in {wiki.pages[b]["schema"] for b in bodies}}
    for pid, d in defs.items():
        hit = [b for b in bodies if domains.keeps(d, chains[wiki.pages[b]["schema"]], fit.get(b, ()))]
        if hit:
            out["labels"].append([pid, d["label"]])
            for b in hit:
                out["of"].setdefault(b, []).append(pid)
    wiki._domof = ((frozenset(bodies), id(arch)), out)
    return out


def features(wiki, bodies) -> list[dict]:
    """The entries among `bodies` the Atlas draws at a place of their own: one row per entry, its primary place
    first. {b, t, s, at: place title, r: role label, n: how many places, cc: [iso codes]}."""
    m = geo_model(wiki)
    if not m:
        return []
    roles = {k: v.get("label") or k for k, v in geo_roles(wiki).items()}
    out = []
    for b in bodies:
        row = m.rows.get(b) or {}
        if not row.get("in_scope", True) or row.get("schema") in ("Feature", "Place", "GeoLink"):
            continue
        prim = {x["location"] for x in row.get("primary") or ()}
        sits = [s for s in row.get("geolinks") or () if s.get("role") != "country"]
        if not prim or not sits:
            continue
        first = next((s for s in sits if s["location"] in prim), sits[0])
        at = "" if first["location"] == b else (first.get("title") or wiki.title(first["location"]))
        out.append({"b": b, "t": wiki.title(b), "s": row["schema"], "k": wiki.type_label(row["schema"]), "at": at,
                    "r": roles.get(first.get("role"), first.get("role") or ""), "n": len(sits),
                    **({"f": first["from"]} if first.get("from") else {}), **({"to": first["to"]} if first.get("to") else {})})
    return sorted(out, key=lambda x: (x["at"] or "~", x["t"]))


def archetypes(wiki, bodies) -> dict:
    """{defs: {id: {l, i, c}}, fit: {body: [[id, score, said]]}}: what fits, for the Filter and Selected. Kept on the
    wiki (a reload makes a new one) until a definition file or the verdicts file changes (AU3: 0.17 s per Labels load)."""
    files = tuple(f.stat().st_mtime_ns if f.is_file() else 0 for f in [*A.files(wiki.root), Path(wiki.root) / A.DECISIONS])
    kept = getattr(wiki, "_arch", None)
    if kept is None or kept[0] != files:                # a definition or a decision changed: every set again
        kept = wiki._arch = (files, {})
    key = frozenset(bodies)
    got = kept[1].get(key)
    if got is None:                                     # one per set of entries: Collections asks once per collection
        got = _archetypes(wiki, bodies)
        while len(kept[1]) >= 64:
            kept[1].pop(next(iter(kept[1])), None)
        kept[1][key] = got
    return got


def _archetypes(wiki, bodies) -> dict:
    try:
        defs = A.definitions(wiki.root)
        got = A.measure(wiki.root, {b: wiki.pages[b] for b in bodies if b in wiki.pages}, defs)
    except (A.ArchetypeError, OSError) as exc:        # a broken definition file: the views still open
        print(f"hydra: archetypes: {exc}")
        return {"defs": {}, "fit": {}}
    fit = A.fits(got, defs)
    used = {a for xs in fit.values() for a in xs}
    return {"defs": {a: {"l": d["label"], "i": d["icon"], "c": d["colour"]} for a, d in defs.items() if a in used},
            "fit": {b: [[a, got[b][a]["score"], got[b][a]["said"]] for a in xs] for b, xs in fit.items()}}


FACET_SKIP = ("type", "collection", "house")      # the column has Types, Collections and Groups already


def facet_data(wiki, bodies) -> dict:
    """The Domains facets (facets.py) for the column's Filter: each facet with its icon, and the values of each entry."""
    got = getattr(wiki, "_facets", None)
    if got is None:                                     # once per wiki (the Domains page shares it)
        got = wiki._facets = facets.compute(wiki)
    want = set(bodies)
    fs = [f for f in got["facets"] if f["key"] not in FACET_SKIP]
    keys = {f["key"] for f in fs}
    vals = {e["b"]: {k: v for k, v in e["f"].items() if k in keys} for e in got["entities"] if e["b"] in want}
    used = {k for v in vals.values() for k in v}
    return {"list": [{"key": f["key"], "label": f["label"], "group": f["group"], "svg": icons.svg(wiki.root, f["icon"], 14),
                      **{k: f[k] for k in ("order", "k", "m") if k in f}}
                     for f in fs if f["key"] in used],
            "v": {b: v for b, v in vals.items() if v}}


YEAR_FIELDS = ("birthDate", "deathDate", "incorporationDate", "dissolutionDate", "foundingDate", "startDate", "endDate", "date")
OPEN_AFTER = 100                                  # no death date, born longer ago than this: the span stops at what is recorded


def year(v) -> int | None:
    """The year a date value gives ("1995-04" -> 1995), or None."""
    import re
    return int(m.group()) if (m := re.search(r"-?\d{3,4}", str(v or ""))) else None


def years(wiki, bodies) -> dict:
    """{body: [from, to]}: the years an entry spans, as its pages state them: its own dates (birth to death, founding to
    dissolution, start to end) and its terms (a post's holders, a person's posts); open to this year while a person lives
    (born within a century, no death) or a term is open. An entry with no date is left out (the Years filter keeps it)."""
    import datetime
    now = datetime.date.today().year
    yr = year
    out = {}
    for b in bodies:
        p = wiki.pages.get(b)
        if not p:
            continue
        got, open_ = [], False
        for box in p.get("infobox") or ():
            if box["prop"] in YEAR_FIELDS:
                got += [y for v in box.get("values") or () if (y := yr(v.get("value"))) is not None]
        for r in p.get("relations") or ():
            if r.get("edge") in ("Occupancy", "Membership", "Employment", "Directorship"):
                s, e = yr(r.get("startDate")), yr(r.get("endDate"))
                got += [y for y in (s, e) if y is not None]
                open_ = open_ or (s is not None and e is None and now - s < OPEN_AFTER)
        if not got:
            continue
        if p["schema"] == "Person":
            alive = not any(box["prop"] == "deathDate" and box.get("values") for box in p.get("infobox") or ())
            born = next((yr(v.get("value")) for box in p.get("infobox") or () if box["prop"] == "birthDate" for v in box.get("values") or ()), None)
            open_ = alive and born is not None and now - born < OPEN_AFTER
        out[b] = [min(got), now if open_ else max(got)]
    return out


def collection_icons(wiki, bodies) -> dict:
    """{collection title: icon token} for the rail's Collections tab, titled as memberships() names them."""
    uni = wiki.report.get("collections") or {}
    out = {}
    for b in bodies:
        p = wiki.pages[b]
        for k in p.get("collection") or ():
            out.setdefault(collmeta.collection_title(wiki.root, k), collmeta.collection_icon(wiki.root, k))
        for k in p.get("collections") or ():
            out.setdefault((uni.get(k) or {}).get("title", k), collmeta.collection_icon(wiki.root, k))
    return out


def data(wiki, L, bodies, view: str) -> dict:
    """What the column reads besides the view's model (see the module docstring)."""
    bodies = [b for b in bodies if b in wiki.pages]
    schemas = sorted({wiki.pages[b]["schema"] for b in bodies})
    arch = archetypes(wiki, bodies)
    dom = presets(wiki, bodies, arch)
    feats = features(wiki, bodies) if L.map() else []
    tokens = {s: icons.token(s) or icons.PLACEHOLDER for s in sorted({*schemas, *icons.SCHEMA_ICON})}
    draw = edit_kinds(wiki) if L.map() else None                  # D10: the icons of what + Feature offers
    cicons = collection_icons(wiki, bodies)
    want = {*(a["icon"] for a in (draw or {}).get("archetypes", ()) if a["icon"]), *tokens.values(), *ACTIONS, *gaspects.ICONS.values(), *atlasstyle.role_icons(wiki.root).values(), *(d["i"] for d in arch["defs"].values() if d["i"]),
            *(d["i"] for d in dom if d["i"]), *cicons.values()}
    svgs = {t: icons.svg(wiki.root, t, 16) for t in sorted(want)}
    svgs = {t: s for t, s in svgs.items() if s}
    on = {}
    for b in bodies:
        f = ("r" if b in wiki.listed else "") + ("o" if b in wiki.on_org else "") + \
            ("m" if L.map() and placed(wiki, b) else "")
        if f:
            on[b] = f
    al = {b: list(wiki.pages[b]["aliases"]) for b in bodies if wiki.pages[b].get("aliases")}
    return {"view": view, "icons": svgs, "al": al, "schema": tokens, "collIcons": cicons, "domains": dom, "facets": facet_data(wiki, bodies), "years": years(wiki, bodies),
            "linkKinds": {t: k for k, _, ts in LINK_KINDS for t in ts},
            "linkKindNames": {k: label for k, label, _ in LINK_KINDS} | {"other": "Other links"},
            "features": feats, "arch": arch, "on": on, "live": bool(not L.static and getattr(wiki, "writable", False)),
            "go": {"wiki": L.page("{}"), "radial": L.radial("{}"), "chart": L.chart("{}"), "org": L.org("{}"), "graph": L.graph("{}") if L.graph() else None,
                   "map": L.map("{}") if L.map() else None, "card": None if L.static else "/card/{}.json"}}


def script(wiki, L, bodies, view: str) -> str:
    """The column's data, inlined beside the view's own (the static site opens from file:, where fetch fails)."""
    blob = json.dumps(data(wiki, L, bodies, view), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"<script type=application/json id=vside-data>{blob}</script>"
