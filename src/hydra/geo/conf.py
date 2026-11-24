"""conf.py — .hydra/rules/geo.yaml (the archive's own, else the one hydra ships), read and checked.

    load(root) -> {"roles": {role: {label, shapes, why, icon?}}, "aspects": {Schema: [role]}, "schemas": {Schema: {primary, expect}},
                   "derive": {coordinates, addressEntity: {role, as}, country}, "reach": {Edge: {to, role}},
                   "file": path, "issues": [str]}
    primary_roles(conf, schema_name) -> the roles that may be its primary, first wins (by the nearest
                   listed ancestor: a Company is an Organization is a LegalEntity)

See the file itself for what each section says.
"""
from __future__ import annotations

from pathlib import Path

from hydra.schema import loader as schema
from hydra.archive import layout, resources, yamlcache

SHAPES = ("point", "line", "area")


def path(root=None) -> Path:
    own = Path(root) / layout.GEO if root else None
    return own if own and yamlcache.is_file(own) else resources.TEMPLATE / layout.GEO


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
    return {"roles": roles, "schemas": schemas, "reach": reach, "aspects": aspects, "file": str(f), "issues": issues,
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
