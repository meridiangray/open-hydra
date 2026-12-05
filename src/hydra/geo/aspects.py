"""aspects.py — the places of one entry, one per aspect (role): what fills each, and what could fill the empty ones.

A post has several: `home` (whose post it is), `posting` (the host country), `seat` (the building) and
`jurisdiction` (a region, then a district). The Atlas card and hydra-mcp's `geo_aspects` show them the same way, and
a pick is written with `bind.site` (a GeoLink), the star with `bind.set_primary`. Everything is read from this
machine's register and the archive's own build; no name leaves it.

    aspects(root, entity, model=None)   -> {entity, primary, how, aspects: [{role, label, state, fills, candidates}], add}
    slots(model, row, conf, countries)  -> the compact form the Atlas draws a card from
    within(key=None, query=None)        -> the places inside a register place, one level down (the picker's list)
    roles_for(conf, schema)             -> the aspects a type shows, in order (geo.yaml `aspects:`, else DEFAULTS)
"""
from __future__ import annotations

import re

from hydra.archive import upstream
from hydra.geo import conf as gconf, countries, register, shapes
from hydra.geo.query import GeoError, load

DEFAULTS = {"Position": ["home", "posting", "seat", "jurisdiction"], "PublicBody": ["seat", "jurisdiction"],
            "Company": ["seat", "location"], "Organization": ["seat", "location"], "LegalEntity": ["seat", "location"],
            "Person": ["born", "residence", "died"], "RealEstate": ["footprint", "location"],
            "Event": ["event", "location"]}
ICONS = {"home": "house", "posting": "globe", "seat": "building-2", "jurisdiction": "map", "location": "map-pin",
         "footprint": "building", "boundary": "map", "building": "building", "base": "anchor", "residence": "house",
         "born": "map-pin", "died": "map-pin", "buried": "map-pin", "event": "calendar", "grounds": "map",
         "entrance": "map-pin", "route": "map-pin", "access": "map-pin", "label": "map-pin"}
FALLBACK_ICON = "map-pin"
LEVEL_LABEL = {"adm0": "Country", "adm1": "Region", "adm2": "District", "settlement": "Town"}
POST = re.compile(r"^(?:Ambassador|Consul(?: General)?|High Commissioner|Envoy|Chargé d'Affaires)"
                  r"(?: Extraordinary and Plenipotentiary)? (?:to|in|at) (?:the )?(?P<place>.+)$", re.I)
REGION = re.compile(r"^(?:Deputy |Assistant |Vice )?(?:Governor|Emir|Mayor|Governor-General) of (?:the )?(?P<place>.+)$", re.I)
CHILD = {"adm0": "adm1", "adm1": "adm2", "adm2": "settlement"}
PAGE = 60


def roles_for(conf: dict, schema_name: str) -> list[str]:
    """The aspects a type shows: geo.yaml `aspects:` (nearest listed ancestor), else DEFAULTS, else its primary roles."""
    table = conf.get("aspects") or DEFAULTS
    got = gconf._nearest(table, schema_name) or gconf._nearest(DEFAULTS, schema_name)
    roles = list(got) if got else [*gconf.primary_roles(conf, schema_name), "location"]
    return [r for r in dict.fromkeys(roles) if r != "label"]


def icon(conf: dict, role: str, style: dict | None = None) -> str:
    """The role's icon: the Atlas style package's (`style` = atlasstyle.role_icons: the chosen style comes first), else geo.yaml's, else ICONS."""
    return str((style or {}).get(role) or (conf["roles"].get(role) or {}).get("icon") or ICONS.get(role) or FALLBACK_ICON)


def _cc(keys) -> str:
    for k in keys or ():
        m = re.fullmatch(r"iso3166:([A-Z]{2})", str(k))
        if m:
            return m.group(1).lower()
    return ""


def _level(root, key: str | None) -> str:
    return (upstream.entry(root, key) or {}).get("level", "") if key else ""


def _country_name(root, cc: str) -> str:
    """A country's name: the archive's upstream entry, else the table hydra ships (a `country` property needs no Place)."""
    return ((upstream.entry(root, f"iso3166:{cc.upper()}") or {}).get("name") or (countries.countries().get(cc.lower()) or [""])[0]
            or cc.upper())


def _fills(m, row: dict, role: str, own: bool = False) -> list[dict]:
    """Every geo link of this role, the entry's own place (coordinates) apart."""
    out = []
    prim = {x["location"] for x in row.get("primary") or ()}
    for s in row.get("geolinks") or ():
        if s.get("role") != role or s.get("via") == "country":
            continue
        lb = s["location"]
        keys = (m.rows.get(lb) or {}).get("keys") or []
        out.append({"location": lb, "title": s.get("title") or m.title(lb), "key": next(
            (k for k in keys if k.startswith(("iso3166:", "geoboundaries:", "geonames:"))), None),
            "record": (s.get("records") or [None])[0], "primary": lb in prim, "via": s.get("via"),
            **({"cc": _cc(keys)} if _cc(keys) else {}),
            **({"from": s["from"]} if s.get("from") else {}), **({"to": s["to"]} if s.get("to") else {}),
            **({"self": True} if lb == row["body"] else {})})
    return out


def _home(m, row: dict) -> dict | None:
    """The state a post belongs to when no geo link says: its `country` property, as context."""
    codes = row.get("countries") or ()
    if not codes:
        return None
    cc = codes[0]
    return {"location": next((s["location"] for s in row.get("geolinks") or () if s.get("via") == "country"), None),
            "title": _country_name(m.root, cc), "key": f"iso3166:{cc.upper()}", "cc": cc, "derived": True, "primary": False}


def _candidates(row: dict, role: str, home_cc: str) -> list[dict]:
    """What the register says an empty aspect could be, from the entry's title and country (at most three)."""
    reg = register.store()
    title = row.get("title") or ""
    out: list[dict] = []
    try:
        if role == "home" and home_cc:
            hit = reg.entry(f"iso3166:{home_cc.upper()}")
            out = [{**hit, "score": 1.0, "why": "its country"}] if hit else []
        elif role == "posting" and (m := POST.match(title)):
            out = [{**c, "why": "its title"} for c in reg.match(m["place"].strip(), None, "adm0")]
        elif role == "jurisdiction" and (m := REGION.match(title)) and home_cc:
            scope = f"iso3166:{home_cc.upper()}"
            for lv in ("adm1", "adm2"):                    # a region first, then a district; never a town
                try:
                    got = reg.match(m["place"].strip(), scope, lv)
                except register.RegisterError:             # no boundaries layer: the regions layer answers for adm1
                    got = _regions(reg, m["place"].strip(), scope) if lv == "adm1" else []
                out += [{**c, "why": "its title"} for c in got]
    except register.RegisterError:
        return []
    return [{k: c[k] for k in ("key", "name", "level", "score", "why") if k in c} for c in out[:3]]


def _regions(reg, name: str, scope: str) -> list[dict]:
    """Regions of a country by name from the regions layer alone (what `match` does with the boundaries layer)."""
    lay, q = reg.layer("admin1"), register.norm_name(name)
    found = []
    for e in lay.entries if lay else ():
        p = e["p"]
        if scope not in (p.get("within") or ()):
            continue
        sc = register._score(q, name.upper(), e["names"], ())
        if sc >= register.MIN_SCORE:
            found.append(register._brief(p, score=round(sc, 3)))
    return sorted(found, key=lambda c: (-c["score"], c["key"]))[:register.MAX_MATCHES]


def aspects(root, entity, model=None, candidates: bool = True) -> dict:
    """The entry's aspects: what fills each and, for the empty ones, what the register offers."""
    m = model or load(root)
    body = m.resolve(entity, "entity")
    row = m.rows.get(body) or {"body": body, "title": m.title(body), "schema": m.pages[body]["schema"], "geolinks": [],
                                "primary": []}
    row = {"body": body, "title": m.title(body), **row}
    conf = gconf.load(root)
    roles = roles_for(conf, row["schema"])
    used = [r for r in dict.fromkeys(s["role"] for s in row.get("geolinks") or ()
                                     if s.get("via") != "country") if r not in roles and r in conf["roles"]]
    home = _home(m, row)
    out = []
    for role in [*roles, *used]:
        fills = _fills(m, row, role)
        derived = False
        if role == "home" and not fills and home:
            fills, derived = [home], True
        d = conf["roles"].get(role) or {}
        a = {"role": role, "label": d.get("label") or role.title(), "icon": icon(conf, role), "shapes": d.get("shapes") or [],
             "state": "empty" if not fills else ("derived" if derived else "filled"), "fills": fills}
        for f in fills:
            f["level"] = _level(root, f.get("key"))
        if not fills and candidates:
            a["candidates"] = _candidates(row, role, (home or {}).get("cc", ""))
        out.append(a)
    shown = {a["role"] for a in out}
    return {"entity": {"body": body, "title": row["title"], "schema": row["schema"]},
            "primary": [{"location": x["location"], "title": m.title(x["location"]), "role": x["role"]}
                        for x in row.get("primary") or ()], "how": row.get("how"), "aspects": out,
            "add": [{"role": r, "label": d["label"]} for r, d in conf["roles"].items() if r not in shown and r != "label"],
            "kinds": kinds(conf),
            "next": "site {entity, role, location: {register: key}} writes one aspect (preview, then confirm); "
                    "set_primary {entity, locations: [place]} stars one"}


def kinds(conf: dict) -> list[dict]:
    """The GeoLink kinds (geo.yaml `kinds:`): what `site` takes as `kind`, with the roles, shapes, archetype and what it needs."""
    return [{"kind": k, "label": d["label"], "group": d["group"], "roles": d["roles"], "shapes": d["shapes"],
             "precision": d["precision"], "form": d["form"],
             **({"archetype": d["arch"]} if d.get("arch") else {}), **({"schema": d["schema"]} if d.get("schema") else {}),
             **({"needs": d["require"]} if d["require"] else {})} for k, d in conf["kinds"].items()]


def slots(m, row: dict, conf: dict) -> list[dict]:
    """The card the Atlas draws, compact: [{r: role, fill: [{lt, loc, rec, p, cc?, f?, to?, self?, d?}]}]."""
    home = _home(m, row)
    roles = roles_for(conf, row["schema"])
    used = [r for r in dict.fromkeys(s["role"] for s in row.get("geolinks") or ()
                                     if s.get("via") != "country") if r not in roles and r in conf["roles"]]
    out = []
    for role in [*roles, *used]:
        fills = _fills(m, row, role)
        if role == "home" and not fills and home:
            fills = [home]
        out.append({"r": role, "fill": [
            {"lt": "This point" if f.get("self") else f["title"], **({"loc": f["location"]} if f.get("location") else {}),
             **({"rec": f["record"]} if f.get("record") else {}), "p": 1 if f.get("primary") else 0,
             **({"cc": f["cc"]} if f.get("cc") else {}), **({"k": f["key"]} if f.get("key") else {}),
             **({"f": f["from"]} if f.get("from") else {}), **({"to": f["to"]} if f.get("to") else {}),
             **({"d": 1} if f.get("derived") else {}), **({"self": 1} if f.get("self") else {})} for f in fills]})
    return out


# ---- the picker: the places inside a place, one level down ------------------------------------------------------

def _norm(text) -> str:
    return register.norm_name(text)


def _brief(key, name, level, box=None, at=None, **more) -> dict:
    return {"key": key, "name": name, "level": level, **({"box": box} if box else {}), **({"at": at} if at else {}), **more}


def _chain(entry, hit: dict) -> list[dict]:
    """The places that hold this one, coarsest first (country, region, district), then itself. `entry`: key -> place (the
    register's, or `lambda k: upstream.entry(root, k)`)."""
    up = []
    for k in hit.get("within") or ():
        h = entry(k)
        if h and h["level"] in register.ORDER and h["key"] != hit["key"]:
            up.append({"key": h["key"], "name": h["name"], "level": h["level"]})
    up.sort(key=lambda c: register.ORDER[c["level"]])
    return [*up, {"key": hit["key"], "name": hit["name"], "level": hit["level"]}]


def within(key: str | None = None, query: str | None = None, limit: int = PAGE) -> dict:
    """The register's places one level inside `key` (countries when no key), filtered by a name; {key, name, level,
    box, up, places: [{key, name, level, box?, at?}], more}. A town has no places inside it."""
    reg = register.store()
    q = _norm(query or "")
    ok = (lambda n: not q or q in _norm(n))
    if not key:
        lay = reg.layer("adm0")
        rows = sorted(((e["p"]["name"], e) for e in (lay.entries if lay else ()) if ok(e["p"]["name"])
                       and not e["p"].get("disputed")), key=lambda t: _norm(t[0]))
        places = [_brief(e["p"]["key"], n, "adm0", shapes.bbox(e["g"]), e["p"].get("at")) for n, e in rows[:limit]]
        return {"key": "", "name": "World", "level": "", "up": [], "places": places, "more": len(rows) > limit}
    hit = reg.entry(key)
    if not hit:
        raise GeoError(f"the register holds nothing with the key {key}")
    out = {"key": hit["key"], "name": hit["name"], "level": hit["level"], "up": _chain(reg.entry, hit)[:-1], "places": [],
           "more": False, **({"at": hit["at"]} if hit.get("at") else {})}
    g = reg.shape(hit["key"], 1000)
    out["box"] = shapes.bbox(g) if g else None
    child = CHILD.get(hit["level"])
    if not child:
        return out
    cc = _cc([hit["key"], *(hit.get("within") or ())])
    idx = reg._bindex()
    rows = []
    if child in ("adm1", "adm2") and idx:
        iso3 = idx.get("iso3", {}).get(cc.upper(), "")
        mine = register.norm_key(hit["key"])
        for u in idx["units"]:
            if u[2] != iso3 or u[3] != child or not ok(u[4]):
                continue
            if hit["level"] != "adm0" and mine not in {register.norm_key(w) for w in u[7]}:
                continue
            rows.append(_brief(u[0], u[4], child, list(u[6])))
    elif child == "adm1":                                    # no boundaries layer: the regions layer
        lay = reg.layer("admin1")
        for e in lay.entries if lay else ():
            p = e["p"]
            if hit["key"] in (p.get("within") or ()) and ok(p["name"]):
                rows.append(_brief(p["key"], p["name"], "adm1", shapes.bbox(e["g"]), p.get("at")))
    if child == "settlement" or (not rows and not q):          # a district with nothing inside it but towns
        child = "settlement"
        towns = reg._towns(cc) if cc else None
        outline = g if hit["level"] != "adm0" else None
        for r in sorted(towns["rows"] if towns else (), key=lambda r: -r[6]):
            if ok(r[1]) and (outline is None or shapes.contains(outline, [r[3], r[4]])):
                rows.append(_brief(f"geonames:{r[0]}", r[1], "settlement", [r[3], r[4], r[3], r[4]], [r[3], r[4]],
                                   population=r[6]))
                if len(rows) > limit:
                    break
    else:
        rows.sort(key=lambda c: _norm(c["name"]))
    out["child"] = child
    out["places"], out["more"] = rows[:limit], len(rows) > limit
    if len(q) >= 3:                                              # a name typed: the best matches at any level inside
        try:
            found = [_brief(c["key"], c["name"], c["level"], at=c.get("at")) for c in reg.match(query, hit["key"], None)]
        except register.RegisterError:
            found = []
        have = {p["key"] for p in found}
        out["places"] = [*found, *(p for p in out["places"] if p["key"] not in have)][:limit]
    return out
