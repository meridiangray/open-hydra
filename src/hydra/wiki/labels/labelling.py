"""labelling.py — the Labelling page (design D9, second version D20): pick one entry on the left, attach what they lack in
the middle, see the focused entry's whole card on the right.

The left column is the right rail's Filter (viewside.js, fed the same nodes, sets and tags the views feed it) over a
list with checkboxes. The middle is a command box taking the tokens of hydra/labels.py (`place:seat@geonames:105343`,
`tag:diplomatic-mission`...) over compact cards (Place, Organization, Post, Tags) whose clicks write the same tokens
into the box. The right is the entry card: the wiki's infobox for the focused entry and its relationships, each with
a small remove that previews `drop:`. Every apply previews each entry first (POST /labelling/preview); a label that
states a fact asks for a kept source one of the entry's records cites. assets/labelling.js draws it.

    render(wiki, L)         the page body
    card(wiki, L, body)     {title, info (html), groups, props}   GET /labelling/card/<body>.json
    places(wiki, q)         [{key, name, chain, level, own}]      GET /labelling/places?q=   (the register + the archive's places)
    preview(root, data)     {ok, entries: [{title, rows}], sources, ...}   nothing written
    apply(root, data)       {written: [...]}                              the caller reloads the wiki
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit
from html import escape as e

from hydra.shape import archetypes as A
from hydra.enrich import labels
from hydra.schema import loader as schema
from hydra.archive import writelock
from hydra.wiki.views import geomap, radial, viewside, methods as views, pagectx
from hydra.wiki.labels import laborg
from hydra.wiki.look import assets, icons, mapvendor
from hydra.api import sources
from hydra.archive import upstream
from hydra.geo import aspects, aspects as gasp, conf as gconf, query, register
from hydra.sources.sourcetitle import clean

SECTION_ICONS = ("zoom-in", "wiki-w", "map-pin", "building-2", "network", "layout-grid", "check", "x", "plus", "search", "users", "briefcase",
                 "landmark", "arrow-up", "arrow-down", "globe", "house", "tag", "map", "crosshair", "plane", "circle-dashed", "link", "calendar", "user",
                 "ship", "gem", "building", "target")
GROUPS = [("Events", ("Event",)), ("Posts", ("Occupancy",)), ("Memberships", ("Membership", "Employment", "Directorship", "Representation")),
          ("Places", ("GeoLink",)), ("Family", ("Family",)), ("Ownership", ("Ownership",))]


def geo_tools(wiki, gc: dict, types: list[str]) -> dict | None:
    """L6b: what the rail's Tools tab (assets/geotools.js) is given: the GeoLink kinds and icons the Atlas ships (geomap._kinds, _tool_icons: one
    definition), and for each type of entry the kinds that fit it with the roles each takes there (geo.yaml `aspects:` for the type, else its
    primary roles and `location`; a vehicle kind for the vehicle itself, and `aboard` for a person or an organization other than a company: the
    owner narrowed a Company to Office, Site and Nearby, CZ599). None where the wiki cannot write."""
    kinds = geomap._kinds(wiki)
    if not kinds or mapvendor.missing():
        return None
    fit = {}
    for sc in types:
        have = set(gasp.roles_for(gc, sc))
        crew = schema.is_a(sc, "Person") or (schema.is_a(sc, "LegalEntity") and not schema.is_a(sc, "Company"))
        got = {}
        for k, d in kinds.items():
            if d.get("schema"):                                  # a vessel's or a plane's own legs; aboard for the people and bodies on it
                own = schema.is_a(sc, d["schema"])
                roles = [r for r in d.get("roles", ()) if (r != "aboard") == own and (own or crew)]
            else:
                roles = [r for r in d.get("roles", ()) if r in have]
            if roles:
                got[k] = roles
        fit[sc] = got
    return {"kinds": kinds, "archetypes": geomap._archetypes(wiki), "icons": geomap._tool_icons(wiki), "roles": {k: v["label"] for k, v in geomap._roles(wiki).items()},
            "levels": gasp.LEVEL_LABEL, "fit": fit}


def _flags(wiki, b: str) -> str:
    """What an entry already has, as letters the filter's Has and Lacks chips read: p place, o post, a parent, c country."""
    p = wiki.pages[b]
    out = ""
    if geomap.placed(wiki, b):
        out += "p"
    if p.get("rank") or any(r.get("edge") == "Occupancy" for r in p.get("relations") or ()):
        out += "o"
    if p.get("parents"):
        out += "a"
    if wiki.first(b, "country") or wiki.first(b, "nationality") or wiki.first(b, "jurisdiction"):
        out += "c"
    return out


def _org_of(wiki, p: dict) -> str | None:
    """The body of the organization a position belongs to."""
    for box in p.get("infobox") or ():
        if box["prop"] == "organization":
            for v in box["values"]:
                if v.get("h") in wiki.pages:
                    return v["h"]
    return None


def _group_of(wiki, p: dict) -> str:
    """The body a position belongs to (its organization, else its country), to group the ladder's posts by."""
    o = _org_of(wiki, p)
    if o:
        return wiki.title(o)
    c = wiki.first(p["body"], "country")
    if c:
        return pagectx.country(str(c))
    return "Other"


def model(wiki) -> dict:
    of, names = radial.memberships(wiki)
    bodies = sorted(b for b in wiki.listed if wiki.pages[b]["schema"] not in ("Place", "Feature", "GeoLink"))
    nodes = {b: {"t": wiki.title(b), "s": wiki.pages[b]["schema"], "k": wiki.type_label(wiki.pages[b]["schema"]),
                 "h": wiki.pages[b].get("h") or b, "f": _flags(wiki, b), **of(b),
                 **({"a": list(wiki.pages[b]["aliases"])} if wiki.pages[b].get("aliases") else {})} for b in bodies}
    org = [b for b in bodies if schema.is_a(nodes[b]["s"], "Organization")]
    org.sort(key=lambda b: (-len(wiki.pages[b].get("relations") or ()), nodes[b]["t"].casefold(), b))
    holds = sorted(({"b": b, "g": _group_of(wiki, wiki.pages[b]), "o": _org_of(wiki, wiki.pages[b])} for b in bodies if schema.is_a(nodes[b]["s"], "Position")),
                   key=lambda x: (x["g"].casefold(), nodes[x["b"]]["t"].casefold(), x["b"]))
    voc = labels.vocabulary(wiki.root)
    voc["ui"] = {t: icons.svg(wiki.root, t, 16) for t in SECTION_ICONS if icons.svg(wiki.root, t, 16)}
    gc = gconf.load(wiki.root)
    voc["aspects"] = {sc: gasp.roles_for(gc, sc) for sc in sorted({n["s"] for n in nodes.values()})}
    voc["geoTools"] = geo_tools(wiki, gc, sorted({n["s"] for n in nodes.values()}))
    for r in voc["roles"]:                                  # the Atlas's own icon for each aspect
        r["icon"] = "globe" if r["id"] == "country" else gasp.icon(gc, r["id"])
        if icons.svg(wiki.root, r["icon"], 16):
            voc["ui"][r["icon"]] = icons.svg(wiki.root, r["icon"], 16)
    voc["links"] = {sc: [k for k, (kind, me, _them) in labels.LINKS.items() if schema.is_a(sc, schema.resolve(kind)["props"][me]["range"])]
                    for sc in sorted({n["s"] for n in nodes.values()})}
    kinds = sorted({n["s"] for n in nodes.values()})
    voc["can"] = {sc: [t for t, ok in (("org", schema.is_a(sc, "Organization") or schema.is_a(sc, "Position") or bool(laborg._can(sc, laborg.ME))),
                                       ("own", schema.is_a(sc, "LegalEntity") or schema.is_a(sc, "Asset")), ("evt", schema.is_a(sc, "LegalEntity")),
                                       ("fam", schema.is_a(sc, "Person")), ("post", schema.is_a(sc, "Person"))) if ok] for sc in kinds}
    try:                                                    # the tags (archetypes.yaml `schema`) that apply to each kind of entry
        defs = A.definitions(wiki.root)
        voc["tagsFor"] = {sc: [a for a, d in defs.items() if any(schema.is_a(sc, x) for x in d["schema"])] for sc in kinds}
    except A.ArchetypeError:
        voc["tagsFor"] = {}
    voc["ownDirs"] = {sc: [d for d, ok in (("owns", schema.is_a(sc, "LegalEntity")), ("by", schema.is_a(sc, "Asset"))) if ok] for sc in kinds}
    voc["assets"] = [b for b in bodies if schema.is_a(nodes[b]["s"], "Asset")]
    voc["owners"] = [b for b in bodies if schema.is_a(nodes[b]["s"], "LegalEntity")]
    voc["events"] = [{"b": b, "d": str(wiki.first(b, "date") or wiki.first(b, "startDate") or "")} for b in bodies if schema.is_a(nodes[b]["s"], "Event")]
    voc["draw"] = geomap.edit_kinds(wiki)
    voc["map"] = None if mapvendor.missing() else {
        "tiles": "/geo/basemap/{z}/{x}/{y}.mvt", "assets": "/geo/assets", "vendor": "/geo/vendor", "maxzoom": 15,
        "lang": str((wiki.conf.get("map") or {}).get("lang") or "en"), "attribution": geomap._attribution(),
        "imagery": geomap.imagery()}
    for a in (voc["draw"] or {}).get("archetypes", ()):      # the Atlas's own archetypes, with their icons
        if a.get("icon") and icons.svg(wiki.root, a["icon"], 16):
            voc["ui"][a["icon"]] = icons.svg(wiki.root, a["icon"], 16)
    voc["icons"] = {a["icon"]: icons.svg(wiki.root, a["icon"], 16) for a in voc["tags"] if a.get("icon") and icons.svg(wiki.root, a["icon"], 16)}
    return {"nodes": nodes, "sets": names(), "conf": radial.conf(wiki), "bodies": bodies, "orgs": org, "holds": holds, **voc}


def render(wiki, L) -> str:
    m = model(wiki)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    body = ("<h1>Labels</h1>"
            "<div class=lb>"
            "<div class=lb-left>" + viewside.html() + "</div>"
            "<div class=lb-mid>"
            "<div class=vs-tabs id=lb-tabs role=tablist aria-label='What to label'></div>"
            "<div class=lb-flow>"                         # the entry's card floats in the panel, as an infobox in an article
            "<details class=lb-card id=lb-card><summary id=lb-cardhead>Entity</summary><div id=lb-cardbody></div></details>"
            "<div class=lb-secs id=lb-secs></div>"
            "</div>"
            "<div class=lb-prev id=lb-prev hidden></div>"
            "</div>"
            "</div>"
            + ("<link rel=stylesheet href='/geo/vendor/maplibre-gl.css'>"
               "<script type=importmap>" + json.dumps({"imports": {"terra-draw": "/geo/vendor/terra-draw.mjs"}}) + "</script>"
               if m["map"] and m["draw"] else "")
            + viewside.script(wiki, L, m["bodies"], "labelling") +
            f"<script type=application/json id=lb-data>{data}</script>"
            # LV5: the Geography, Organization and New entity modules register themselves before the page script runs
            + ("".join(assets.tag(m) for m in ("geopick.js", "geonew.js", "geotools.js")) if m["geoTools"] else "")
            + "".join(assets.tag(m) for m in ("labgeo.js", "laborg.js", "labnew.js"))
            + f"<script>window.LB_LIVE={json.dumps(bool(wiki.writable))}</script>{assets.tag('labelling.js')}")
    return wiki.frame(L, "Labels", body)


# ---- the entry card ------------------------------------------------------------------------------------------------

def card(wiki, L, body: str) -> dict:
    """The focused entry as the wiki draws it (its infobox), its relationships grouped, and the property values a click
    can remove: {title, h, info, groups: [{name, rows: [{html, meta, s: the other end's type, token}]}], props: {label: [{text, token}]}}."""
    p = wiki.pages.get(body)
    if not p:
        raise labels.LabelError("no such entry")
    data = labels.card_data(wiki.root, body)
    info = views.infobox(p, pagectx.Ctx(wiki, L, p))
    out = {}
    for lk in data["links"]:
        others = [f"<a href='{e(L.page(b))}'>{e(wiki.title(b))}</a>" for b in lk["ends"] if b in wiki.pages]
        if lk["schema"] == "Event":                                       # an event is one the entry takes part in, not a record to drop
            others = [f"<a href='{e(L.page(lk['body']))}'>{e(wiki.title(lk['body']))}</a>"] if lk["body"] in wiki.pages else others
        when = " – ".join(x for x in (lk["start"], lk["end"]) if x) if lk["start"] or lk["end"] else ""
        meta = " · ".join(x for x in (lk["note"].replace("_", " ").capitalize() if lk["note"] else "", when) if x)
        ends = [b for b in lk["ends"] if b in wiki.pages]
        kind = "Event" if lk["schema"] == "Event" else wiki.pages[ends[0]]["schema"] if ends else lk["schema"]
        out.setdefault(lk["schema"], []).append({"html": ", ".join(others) or e(wiki.type_label(lk["schema"])), "meta": meta, "s": kind,
                                                  "token": f"drop:evt@{lk['id']}" if lk["schema"] == "Event" else f"drop:rec@{lk['id']}"})
    groups, used = [], set()
    for name, kinds in GROUPS:
        rows = [r for k in kinds for r in out.get(k, ())]
        used |= set(kinds)
        if rows:
            groups.append({"name": name, "rows": rows})
    rest = [r for k, rows in out.items() if k not in used for r in rows]
    if rest:
        groups.append({"name": "Other", "rows": rest})
    props, parent = {}, []
    for box in p.get("infobox") or ():
        raw = [str(x) for x in data["props"].get(box["prop"], ())]
        rows = []
        for v in box["values"]:
            val = str(v.get("value") if v.get("value") is not None else "")
            hit = next((x for x in raw if x.lower() == val.lower()), None)
            if hit is not None and box["prop"] not in ("name", "sources"):
                rows.append({"text": val, "token": f"drop:{box['prop']}@{labels.quote(hit)}"})
        if rows:
            props[box["label"]] = rows
            if box["prop"] == "parent":
                parent = rows
    return {"title": p["title"], "h": p.get("h") or body, "schema": p["schema"], "info": info, "groups": groups, "props": props,
            "places": _linked(wiki, body), "at": _centre(wiki, body), "affil": _affil(wiki, data, parent), "holds": _holds(wiki, data),
            "fits": _fits(wiki, body), "owns": _owns(wiki, data), "evts": _evts(wiki, data), **_family(wiki, body)}


def _centre(wiki, body: str):
    """[lon, lat] of the entry's own place, for the pop-up map to open on."""
    try:
        c = (query.load_kept(wiki.root).rows.get(body) or {}).get("centroid")
    except Exception:
        return None
    return [c[0], c[1]] if c else None


MINE = {"member": "member", "works": "employee", "director": "director", "owns": "owner", "represents": "agent"}


def _affil(wiki, data: dict, parent: list) -> list[dict]:
    """The organizations the entry is linked to: [{link, kind, name, role, when, token}], and its parent."""
    out = []
    for lk in data["links"]:
        link = next((k for k, (kind, me, _t) in labels.LINKS.items() if kind == lk["schema"] and lk.get("as") == me), None)
        if not link:
            continue
        ends = [b for b in lk["ends"] if b in wiki.pages]
        out.append({"link": link, "verb": labels.LINK_VERB[link], "name": ", ".join(wiki.title(b) for b in ends) or "",
                    "role": lk["note"] if link != "owns" else "", "when": " – ".join(x for x in (lk["start"], lk["end"]) if x),
                    "token": f"drop:rec@{lk['id']}"})
    for r in parent:
        out.append({"link": "part", "verb": "Part of", "name": r["text"], "role": "", "when": "", "token": r["token"]})
    return out


def _holds(wiki, data: dict) -> list[dict]:
    """The posts the entry holds: [{b, name, org, start, end, id, token}]."""
    out = []
    for lk in data["links"]:
        if lk["schema"] != "Occupancy" or lk.get("as") != "holder":
            continue
        for b in lk["ends"]:
            if b in wiki.listed:
                out.append({"b": b, "name": wiki.title(b), "start": lk["start"], "end": lk["end"], "token": f"drop:rec@{lk['id']}",
                            "place": post_place(wiki, b)})
    return out


def post_place(wiki, body: str) -> str:
    """Where a post is held: the name of the position's GeoLink in a post aspect (geo.yaml `posting`), or ''."""
    return next((x["name"] for x in _linked(wiki, body) if x["role"] in labels.POST_ROLES), "")


def _owns(wiki, data: dict) -> list[dict]:
    """The entry's holdings, both ways: [{dir: owns|by, b, name, share, start, end, via: [{b, name}], token}]."""
    out = []
    for lk in data["links"]:
        if lk["schema"] != "Ownership":
            continue
        for b in lk["ends"]:
            if b in wiki.pages:
                out.append({"dir": "owns" if lk.get("as") == "owner" else "by", "b": b, "name": wiki.title(b), "share": lk["share"],
                            "start": lk["start"], "end": lk["end"], "via": [{"b": v, "name": wiki.title(v)} for v in lk["via"] if v in wiki.pages],
                            "token": f"drop:rec@{lk['id']}"})
    return out


def _evts(wiki, data: dict) -> list[dict]:
    """The events the entry takes part in: [{b, name, role, date, token}]."""
    return [{"b": lk["body"], "name": wiki.title(lk["body"]), "role": lk.get("as") or "involved", "date": lk["date"], "token": f"drop:evt@{lk['id']}"}
            for lk in data["links"] if lk["schema"] == "Event" and lk["body"] in wiki.pages]


def _family(wiki, body: str) -> dict:
    """{kin: {kind: [{b, name, word, token}]}, grand: [{b, name}]}: the entry's relatives, and its parents' parents for the tree."""
    fam = labels.family_map(wiki.root)
    row = lambda x: {"b": x["b"], "name": wiki.title(x["b"]), "word": x["word"], "token": f"drop:rec@{x['id']}"}
    mine = {k: [row(x) for x in v if x["b"] in wiki.pages] for k, v in (fam.get(body) or {}).items()}
    grand = [row(g) for par in (fam.get(body) or {}).get("parent", ()) for g in (fam.get(par["b"]) or {}).get("parent", ()) if g["b"] in wiki.pages]
    return {"kin": mine, "grand": grand}


def _fits(wiki, body: str) -> list[dict]:
    """The tags the entry shows some sign of, best first, each with the signs it met (the archetype scoring Review shows)."""
    try:
        defs = A.definitions(wiki.root)
        got = A.measure(wiki.root, {body: wiki.pages[body]}, defs).get(body) or {}
    except A.ArchetypeError:
        return []
    rows = [(a, x) for a, x in got.items() if a in defs and (x["said"] == "yes" or x["said"] != "no" and x["score"] > 0)]
    return [{"id": a, "score": x["score"], "why": "; ".join(A.explain(defs[a], i, defs) for i in x["met"])}
            for a, x in sorted(rows, key=lambda r: -r[1]["score"])]


def _linked(wiki, body: str) -> list[dict]:
    """The entry's own GeoLink records as the Geography tab lists them: [{role, label, name, primary, token}]."""
    try:
        row = query.load_kept(wiki.root).rows.get(body) or {}
        roles = gconf.load(wiki.root)["roles"]
    except Exception:
        return []
    return [{"role": s["role"], "label": (roles.get(s["role"]) or {}).get("label") or s["role"].title(), "name": s.get("title") or "",
             "primary": bool(s.get("primary")), "token": f"drop:rec@{s['records'][0].split(':', 1)[-1]}"}
            for s in row.get("geolinks") or () if s.get("via") == "geolink" and s.get("records")]


# ---- the place search ----------------------------------------------------------------------------------------------

def _chain(entry, key: str) -> tuple[str, str]:
    """(`Jeddah · Saudi Arabia`, level) for a key; `entry`: key -> place (the register's, or the archive's upstream)."""
    hit = entry(key)
    if not hit:
        return "", ""
    return " · ".join(c["name"] for c in reversed(aspects._chain(entry, hit))), hit.get("level", "")


def places(wiki, q: str) -> list[dict]:
    """Places whose name fits `q`: the archive's own Place entries first, then the register's (countries by name, and
    regions and towns inside the countries this archive deals in, or the one named after a comma: `Jeddah, SA`)."""
    from collections import Counter
    q = (q or "").strip()[:80]
    q, _, hint = q.partition(",")
    q, hint = q.strip(), hint.strip()
    if len(q) < 2:
        return []
    low = q.casefold()
    out, seen = [], set()
    try:
        reg = register.store()
    except register.RegisterError:
        reg = None
    for b, p in wiki.pages.items():
        if p["schema"] == "Place" and low in p["title"].casefold():
            chain, level, reg_key = "", "", None
            for k in p.get("keys") or ():
                chain, level = _chain(lambda x: upstream.entry(wiki.root, x), f"{k['ns']}:{k['key']}")
                if chain:
                    reg_key = f"{k['ns']}:{k['key']}"
                    break
            out.append({"key": p.get("h") or b, "name": p["title"], "chain": chain or p["title"], "level": level, "own": True,
                        **({"reg": reg_key} if reg_key else {})})
            seen |= {f"{k['ns']}:{k['key']}" for k in p.get("keys") or ()}
    if not reg:
        return out[:12]
    scopes = Counter()
    for p in wiki.pages.values():
        for box in p.get("infobox") or ():
            if box.get("type") == "country":
                for v in box["values"]:
                    if len(str(v.get("value") or "")) == 2:
                        scopes[str(v["value"]).upper()] += 1
    found = []
    try:
        found += reg.match(q)
        for cc in ([hint.upper()] if len(hint) == 2 else []) + [c for c, _ in scopes.most_common(4)]:
            found += reg.match(q, f"iso3166:{cc}")
        if hint and len(hint) > 2:
            for c in reg.match(hint)[:1]:
                found += reg.match(q, c["key"])
    except register.RegisterError:
        pass
    for h in sorted(found, key=lambda h: (-h.get("score", 0), register.ORDER.get(h["level"], 9))):
        if h["key"] in seen or any(k in seen for k in h.get("keys") or ()):
            continue
        seen.add(h["key"])
        chain, level = _chain(reg.entry, h["key"])
        out.append({"key": h["key"], "name": h["name"], "chain": chain or h["name"], "level": level or h.get("level", "")})
    return out[:14]


# ---- preview and apply ---------------------------------------------------------------------------------------------

def _ask(data: dict) -> tuple[list, str, str | None]:
    refs = data.get("entries")
    if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs) or len(refs) > 400:
        raise labels.LabelError("pick the entries to label")
    src = data.get("source")
    return refs, str(data.get("tokens") or ""), (str(src) if src else None)


def _shapes(data: dict) -> dict:
    got = data.get("shapes") or {}
    if not isinstance(got, dict) or len(got) > 20 or not all(isinstance(k, str) and isinstance(v, dict) for k, v in got.items()):
        raise labels.LabelError("bad drawn shapes")
    return got


def add_source(root, data: dict) -> dict:
    """Fetch a web page and keep it as a source, as the MCP `fetch_source` does: {id, title, kept}."""
    url = str(data.get("url") or "").strip()
    if not re.fullmatch(r"https?://\S{4,2000}", url):
        raise labels.LabelError("give the address of a web page: https://...")
    page = sources.page(url)                           # the network first, outside the write lock
    with writelock.hold(root):
        got = sources.fetch(root, url, prefetched=page)
    return {"id": got["source_id"], "title": clean(got["title"]) or got["title"], "publisher": urlsplit(url).hostname or "", "kept": not got.get("already_kept")}


def preview(root, data: dict) -> dict:
    refs, text, src = _ask(data)
    got = labels.plan(root, refs, labels.parse(text), src, _shapes(data))
    for en in got["entries"]:
        en["rows"] = [{k: v for k, v in r.items() if k != "item"} for r in en["rows"]]
    return got


def apply(root, data: dict) -> dict:
    refs, text, src = _ask(data)
    return labels.apply(root, refs, labels.parse(text), src, shapes=_shapes(data))
