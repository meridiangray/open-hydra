"""wdprops.py — the standard code of a property: one table that says which Wikidata property a field is, so every claim
Hydra writes (Labelling, the Wikidata import) carries `_meta.wd` and lines up with Wikidata.

    code(field, schema=None, root=None) -> "P27" | None     `GeoLink.seat`, `nationality`, `Membership.organization`...
    table(root=None)                    -> {key: "P…"}        the inverse of .hydra/rules/wikidata.yaml, plus EXTRA
    stamp(rec, field, schema=None, root=None) -> the code    sets rec["_meta"]["wd"][field] and returns it (None: no code)

`_meta.wd` is a mapping from the record's field to its code, the way `_meta.approx` maps a field to its qualifier:
a property claim keys it by the property (`{nationality: P27}`), a relationship record by the field that holds the
other end (`{organization: P463}`), a geo link by `location`. A key is `Schema.field` (wins) or the bare field.
"""
from __future__ import annotations

# what wikidata.yaml does not read (it maps Wikidata into fields; these are fields Labelling writes that it lacks)
EXTRA = {
    "country": "P17", "nationality": "P27", "citizenship": "P27", "jurisdiction": "P1001", "parent": "P749",
    "subsidiary": "P355", "Membership.organization": "P463", "Employment.employer": "P108", "Occupancy.post": "P39",
    "GeoLink.seat": "P159", "GeoLink.location": "P131", "GeoLink.residence": "P551", "GeoLink.born": "P19",
    "GeoLink.died": "P20", "GeoLink.buried": "P119", "GeoLink.jurisdiction": "P1001", "GeoLink.country": "P17",
    "GeoLink.work": "P937", "GeoLink.detention": "P2632", "mainCountry": "P495",
    "GeoLink.base": "P504", "GeoLink.event": "P276", "GeoLink.posting": "P131",
    "Ownership.owner": "P127", "Event.involved": "P710", "Event.organizer": "P664",
}


_TABLES: dict = {}


def table(root=None) -> dict[str, str]:
    """{field or Schema.field: code}: the inverse of the Wikidata map (the archive's own, else the shipped one) plus
    EXTRA. A field two codes claim in different schemas stays under `Schema.field` only. Built once per version of
    the map file (its size and time): an entry page asks for it once per property."""
    from hydra.wikidata import mapping
    f = mapping.path(root)
    try:
        st = f.stat()
        key = (str(f), st.st_size, st.st_mtime_ns)
    except OSError:
        return _table(root)
    got = _TABLES.get(key)
    if got is None:
        if len(_TABLES) > 16:
            _TABLES.clear()
        got = _TABLES[key] = _table(root)
    return dict(got)


def _table(root=None) -> dict[str, str]:
    from hydra.wikidata import mapping
    rules = mapping.load(root)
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
    return {**EXTRA, **out}


def code(field: str, schema: str | None = None, root=None) -> str | None:
    t = table(root)
    return (t.get(f"{schema}.{field}") if schema else None) or t.get(field)


def stamp(rec: dict, field: str, schema: str | None = None, root=None, key: str | None = None) -> str | None:
    """Record `field`'s code in rec["_meta"]["wd"] (under `key`, default the field), and return it; no code: nothing."""
    c = code(field, schema or rec.get("schema"), root)
    if c:
        rec.setdefault("_meta", {}).setdefault("wd", {})[key or field] = c
    return c
