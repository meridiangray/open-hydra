"""wdprops.py — the standard code of a property: one table that says which Wikidata property a field is, so every claim
Hydra writes (Labelling, the Wikidata import) carries `_meta.wd` and lines up with Wikidata.

    code(field, schema=None, root=None) -> "P27" | None     `GeoLink.seat`, `nationality`, `Membership.organization`...
    table(root=None)                    -> {key: "P…"}        the Wikidata layer, with the inverse of rules/wikidata.yaml on top
    stamp(rec, field, schema=None, root=None) -> the code    sets rec["_meta"]["wd"][field] and returns it (None: no code)

The table is the Wikidata layer's `properties` as wdlayer.load lays it down (.hydra/schema/wikidata/properties.yaml:
the one hydra ships, then the archive's own on top), and on top of that the inverse of the import map
(.hydra/rules/wikidata.yaml, the archive's own else the shipped one): a field the map fills from a property takes that property's code, which may add to the layer or
override it. A code added to the shipped layer reaches every archive, its own copy made before or not.

`_meta.wd` is a mapping from the record's field to its code, the way `_meta.approx` maps a field to its qualifier:
a property claim keys it by the property (`{nationality: P27}`), a relationship record by the field that holds the
other end (`{organization: P463}`), a geo link by `location`. A key is `Schema.field` (wins) or the bare field.
"""
from __future__ import annotations

from hydra.archive import yamlcache
from hydra.schema import wdlayer
from hydra.wikidata import mapping

_TABLES: dict = {}


def table(root=None) -> dict[str, str]:
    """{field or Schema.field: code}: the Wikidata layer with the inverse of the Wikidata map on top. In the map, a field
    two codes claim in different schemas stays under `Schema.field` only. Built once per version of every file read
    (each one's size and time, or its absence): an entry page asks for it once per property."""
    key = tuple((str(f), (st.st_size, st.st_mtime_ns) if st else None)
                for f in (*wdlayer.files(root, ("properties",)), mapping.path(root)) for st in (yamlcache.stat(f),))
    got = _TABLES.get(key)
    if got is None:
        if len(_TABLES) > 16:
            _TABLES.clear()
        got = _TABLES[key] = _table(root)
    return dict(got)


def _table(root=None) -> dict[str, str]:
    return {**wdlayer.load(root, classes=False)["properties"], **inverse(mapping.load(root))}


def inverse(rules: dict) -> dict[str, str]:
    """The Wikidata map read backwards, {field or Schema.field: code} (`mapping.load`'s shape in)."""
    seen: dict[str, set[str]] = {}
    out: dict[str, str] = {}
    for sname, props in {"": rules["common"], **rules["properties"]}.items():
        for pid, spec in (props or {}).items():
            field = spec.get("to") if isinstance(spec, dict) else spec
            if not (field and str(pid).startswith("P") and str(pid)[1:].isdigit()):
                continue
            seen.setdefault(field, set()).add(pid)
            if sname:
                out[f"{sname}.{field}"] = pid
    for field, codes in seen.items():
        if len(codes) == 1:
            out[field] = next(iter(codes))
    for sname, rels in rules["relationships"].items():
        for pid, spec in (rels or {}).items():
            link = next((k for k, v in spec.items() if v == "{value}"), None)
            if link and spec.get("schema") in ("Membership", "Employment"):
                out.setdefault(f"{spec['schema']}.{link}", pid)
    return out


def code(field: str, schema: str | None = None, root=None) -> str | None:
    t = table(root)
    return (t.get(f"{schema}.{field}") if schema else None) or t.get(field)


def stamp(rec: dict, field: str, schema: str | None = None, root=None, key: str | None = None) -> str | None:
    """Record `field`'s code in rec["_meta"]["wd"] (under `key`, default the field), and return it; no code: nothing."""
    c = code(field, schema or rec.get("schema"), root)
    if c:
        rec.setdefault("_meta", {}).setdefault("wd", {})[key or field] = c
    return c
