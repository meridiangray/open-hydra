"""conf.py — .hydra/rules/geo.yaml (the archive's own, else the one hydra ships), read and checked.

    load(root) -> {"roles": {role: {label, shapes, why, icon?}}, "aspects": {Schema: [role]}, "schemas": {Schema: {primary, expect}},
                   "kinds": {id: {label, tip, icon, group, more, form, level?, roles, shapes, precision, radius?, require, draw,
                                  arch?, archetype?: {label, geometry, osm, schema}, schema?}},
                   "derive": {coordinates, addressEntity: {role, as}, country}, "reach": {Edge: {to, role}},
                   "home": "us" | "", "file": path, "issues": [str]}
    check_kind(conf, kind, role, shape) -> the problem (a sentence), or "" when a GeoLink of that kind may take that role and shape
    primary_roles(conf, schema_name) -> the roles that may be its primary, first wins (by the nearest
                   listed ancestor: a Company is an Organization is a LegalEntity)

See the file itself for what each section says.
"""
from __future__ import annotations

from pathlib import Path

from hydra.schema import loader as schema
from hydra.archive import layout, resources, yamlcache
from hydra.machine import userdirs
from hydra.shape import archetypes
from hydra.universe import backdrop

SHAPES = ("point", "line", "area")
GROUPS = ("admin", "fixed", "transport", "mobile", "areas")
FORMS = ("unit", "town", "point", "near", "circle", "polygon", "line", "vehicle")
PRECISIONS = ("exact", "approximate", "area", "drawn")
REQUIRE = ("dates",)
DRAWS = ("point", "line", "area", "circle")
READS = {"": ("roles", "schemas", "aspects", "derive", "reach", "home", "kinds"), "roles.*": ("label", "shapes", "why", "icon"),
         "kinds.*": ("label", "tip", "icon", "group", "more", "form", "level", "roles", "shapes", "precision", "radius", "arch",
                     "schema", "require", "draw"),
         "schemas.*": ("primary", "expect"), "derive": ("coordinates", "addressEntity", "country"),
         "derive.addressEntity": ("role", "as"), "reach.*": ("to", "role")}    # the keys load() reads (archive/rulekeys.py)


def path(root=None) -> Path:
    own = Path(root) / layout.GEO if root else None
    return own if own and yamlcache.is_file(own) else resources.TEMPLATE / layout.GEO


def _home_of(doc) -> str:
    v = doc.get("home") if isinstance(doc, dict) else None
    return str(v).strip().lower() if isinstance(v, str) and len(v.strip()) == 2 else ""


def home_files(root) -> list[Path]:
    """Where `home:` is looked for, first holding it wins (the order archetypes use, universe/backdrop.py): the archive's
    own rules, its universe's backdrop (universe/backdrop/geo.yaml), this machine's (<config folder>/geo.yaml), what
    hydra ships."""
    out = []
    if root:
        out += [Path(root) / layout.GEO, Path(root) / backdrop.BACKDROP / "geo.yaml"]
    out += [userdirs.config_dir() / "geo.yaml", resources.TEMPLATE / layout.GEO]
    return [f for f in out if yamlcache.is_file(f)]


def home(root, doc, issues=None) -> str:
    """The archive's home country (ISO 3166 alpha-2, lower case) from `home:` in the first geo.yaml of the chain that
    has one, else "". A weak signal for which place a name means (geo/fit.py), never a filter."""
    if isinstance(doc, dict) and doc.get("home") not in (None, "") and not _home_of(doc) and issues is not None:
        issues.append(f"home: '{doc['home']}' is not a two-letter country code (us, gb, sa)")
    for f in home_files(root):
        got = _home_of(yamlcache.load(f))
        if got:
            return got
    return ""


def _kinds(root, roles: dict, issues: list) -> dict:
    """The GeoLink kinds, read through the lookup chain (the archive's rules, its universe's backdrop, this machine's, then
    hydra's): the first file holding a kind wins it. An archetype it names gives its geometry, OSM tag and schema."""
    docs = [yamlcache.load(f) or {} for f in home_files(root)]
    raw = {}
    for doc in docs:
        for kid, d in ((doc.get("kinds") or {}).items() if isinstance(doc, dict) else ()):
            raw.setdefault(str(kid), d if isinstance(d, dict) else {})
    arch = None
    out = {}
    for kid, d in raw.items():
        at = f"kinds.{kid}"
        form = str(d.get("form") or "")
        group = str(d.get("group") or "")
        for bad, word, ok in ((form, "form", FORMS), (group, "group", GROUPS)):
            if bad not in ok:
                issues.append(f"{at}.{word}: '{bad}' is not one of {', '.join(ok)}")
        rs = [str(r) for r in d.get("roles") or []]
        for r in rs:
            if r not in roles:
                issues.append(f"{at}.roles: no role '{r}' in roles:")
        shp = [str(x) for x in d.get("shapes") or []]
        for x in shp:
            if x not in SHAPES:
                issues.append(f"{at}.shapes: '{x}' is not point, line or area")
        prec = str(d.get("precision") or "")
        if prec and prec not in PRECISIONS:
            issues.append(f"{at}.precision: '{prec}' is not exact, approximate, area or drawn")
        need = [str(x) for x in d.get("require") or []]
        for x in need:
            if x not in REQUIRE:
                issues.append(f"{at}.require: '{x}' is not {', '.join(REQUIRE)}")
        k = {"label": str(d.get("label") or kid), "tip": str(d.get("tip") or ""), "icon": str(d.get("icon") or ""), "group": group,
             "more": bool(d.get("more")), "form": form, "roles": [r for r in rs if r in roles],
             "shapes": [x for x in shp if x in SHAPES], "precision": prec, "require": [x for x in need if x in REQUIRE],
             "draw": [str(x) for x in d.get("draw") or [] if x in DRAWS]}
        for opt in ("level", "schema"):
            if d.get(opt):
                k[opt] = str(d[opt])
        if d.get("radius") is not None:
            try:
                k["radius"] = float(d["radius"])
            except (TypeError, ValueError):
                issues.append(f"{at}.radius: metres, a number")
        if d.get("arch"):
            if arch is None:
                arch = archetypes.definitions(root)
            a = arch.get(str(d["arch"]))
            if a is None:
                issues.append(f"{at}.arch: no archetype '{d['arch']}'")
            else:
                k["arch"] = str(d["arch"])
                k["archetype"] = {"label": a["label"], "geometry": a.get("geometry") or "", "osm": a.get("osm") or {},
                                  "schema": (a.get("schema") or [""])[0]}
        out[kid] = k
    return out


def check_kind(conf: dict, kind: str, role: str, shape: str | None = None) -> str:
    """Why a GeoLink of this kind may not take this role or shape ("" when it may)."""
    k = conf["kinds"].get(kind)
    if not k:
        return f"no kind '{kind}' in geo.yaml kinds: ({', '.join(conf['kinds'])})"
    if role not in k["roles"]:
        return f"{k['label']} takes {', '.join(conf['roles'][r]['label'] if r in conf['roles'] else r for r in k['roles'])}, not {role}"
    if shape and k["shapes"] and shape not in k["shapes"]:
        return f"{k['label']} takes {', '.join(k['shapes'])}; this place is {shape}"
    return ""


def load(root=None) -> dict:
    f = path(root)
    doc = yamlcache.load(f) if yamlcache.is_file(f) else {}
    doc = doc if isinstance(doc, dict) else {}
    issues = []
    roles = {}
    own_roles = dict(doc.get("roles") or {})
    shipped = resources.TEMPLATE / layout.GEO
    if f != shipped and yamlcache.is_file(shipped):    # LV5-W2: roles shipped later (work, detention…) reach an archive whose own
        for name, d in ((yamlcache.load(shipped) or {}).get("roles") or {}).items():   # geo.yaml predates them; its own win
            own_roles.setdefault(name, d)
    for name, d in own_roles.items():
        d = d if isinstance(d, dict) else {}
        shapes = [s for s in d.get("shapes") or SHAPES if s in SHAPES]
        bad = [s for s in d.get("shapes") or [] if s not in SHAPES]
        if bad:
            issues.append(f"roles.{name}: unknown shape {', '.join(map(str, bad))} (point, line or area)")
        roles[str(name)] = {"label": str(d.get("label") or name), "shapes": shapes or list(SHAPES),
                            "why": str(d.get("why") or ""), **({"icon": str(d["icon"])} if d.get("icon") else {})}
    schemas = {}
    for name, d in (doc.get("schemas") or {}).items():
        d = d if isinstance(d, dict) else {}
        prim = [str(r) for r in d.get("primary") or []]
        for r in prim:
            if r not in roles:
                issues.append(f"schemas.{name}.primary: no role '{r}' in roles:")
        expect = d.get("expect")
        if expect is not None and expect not in SHAPES:
            issues.append(f"schemas.{name}.expect: '{expect}' is not point, line or area")
            expect = None
        schemas[str(name)] = {"primary": prim, "expect": expect}
    aspects = {}
    for name, rs in (doc.get("aspects") or {}).items():        # the places a card shows for a type, in order
        rs = [str(r) for r in rs] if isinstance(rs, list) else []
        for r in rs:
            if r not in roles:
                issues.append(f"aspects.{name}: no role '{r}' in roles:")
        aspects[str(name)] = [r for r in rs if r in roles]
    derive = doc.get("derive") if isinstance(doc.get("derive"), dict) else {}
    ae = derive.get("addressEntity")
    ae = ae if isinstance(ae, dict) else ({"role": "location"} if ae else {})
    reach = {}
    for edge, d in (doc.get("reach") or {}).items():
        if isinstance(d, dict) and d.get("to"):
            reach[str(edge)] = {"to": str(d["to"]), "role": str(d.get("role") or "linked")}
        else:
            issues.append(f"reach.{edge}: say which end receives the place: {{to: <property>, role: ...}}")
    kinds = _kinds(root, roles, issues)
    return {"roles": roles, "schemas": schemas, "reach": reach, "aspects": aspects, "kinds": kinds, "file": str(f), "issues": issues,
            "home": home(root, doc, issues),
            "derive": {"coordinates": bool(derive.get("coordinates", True)),
                       "addressEntity": {"role": str(ae.get("role") or "location"), "as": dict(ae.get("as") or {})}
                       if ae else None,
                       "country": bool(derive.get("country", True))}}


def _nearest(conf_table: dict, schema_name: str):
    """The entry for a schema, else for its nearest ancestor that has one."""
    if schema_name in conf_table:
        return conf_table[schema_name]
    schema.ensure()
    for anc in schema.ancestors(schema_name) if schema_name in schema.SCHEMA else ():
        if anc in conf_table:
            return conf_table[anc]
    return None


def primary_roles(conf: dict, schema_name: str) -> list[str]:
    d = _nearest(conf["schemas"], schema_name)
    return list(d["primary"]) if d else []


def expect(conf: dict, schema_name: str) -> str | None:
    d = _nearest(conf["schemas"], schema_name)
    return d["expect"] if d else None


def address_role(conf: dict, schema_name: str) -> str | None:
    ae = conf["derive"]["addressEntity"]
    if not ae:
        return None
    return _nearest(ae["as"], schema_name) or ae["role"]
