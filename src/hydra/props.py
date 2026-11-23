"""props.py: which properties a type shows, in which theme, with which Wikidata code; and fields outside FtM.

The ideas come from Scribble (ftm.common, findfields, relations_for; see docs/notes/hydrascribble_alignment.md); no code
does. Everything is computed from Hydra's own schema model (hydra.schema), so an archive's extensions count.

    common(schema, root=None)      the fields to fill in: own featured, required, caption and link properties, minus the
                                   carriers (fileName, mimeType, parent, threadTopic, amount, title) and hidden ones;
                                   a `common:` key in an extension pulls one back. Merged up `extends`, the schema's own first
    own_common(schema, root=None)  the same without ancestors
    theme(prop, type)              the one-word group of a property (props.yaml), None for housekeeping
    relations_for(schema, root=None)  the records the type can take part in, each with the role it fills, the other end
                                   and what that end must be
    describe(schema, level="common"|"all", theme=None, root=None)  [{prop, label, type, range, required, theme, wd, common}]
    search(query, root=None)       properties of every schema whose name or label matches, with schema, theme and code

Fields outside FtM (kept, never dropped, in the record's `_meta.extra: {field: {values, wd}}`):

    route_extras(root, schema, props, rec, skip)  the unknown properties of a record become extras; a P-number key moves
                                   to the field the archive maps it to, else is kept under its code's label
    extra_fields(root)             every extra field across the archive
    assign_field(root, field, schema, to, wd=None, confirm=False)  move them to `Schema.prop`, to a new archive property
                                   (`new:<name>`), or drop them; previews first
"""
from __future__ import annotations

import difflib
import json
import re
from functools import lru_cache
from pathlib import Path

import yaml

from hydra import layout, schema

CONFIG = Path(__file__).resolve().parent / "props.yaml"
ARCHIVE_EXT = f"{layout.EXTENSIONS_DIR}/archive.yaml"
PCODE = re.compile(r"^P\d+$", re.I)
NOT_ENTRY = {"title", "fileName", "mimeType", "parent", "threadTopic", "amount"}      # carrier noise
BOOKKEEPING = {"sources", "proof", "upstream"}                                                # the app writes these
ARTIFACT_ROOTS = ("Analyzable", "Document", "Page", "Mention", "Artifact")


class PropsError(ValueError):
    pass


def _ready(root=None) -> None:
    schema.ensure_for(root) if root else schema.ensure()


@lru_cache(maxsize=1)
def _cfg() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}


# ---- D1: which properties a type shows ------------------------------------------------------------------------------

def own_common(schema_name: str, root=None) -> list[str]:
    """This schema's common set only: a Document does not inherit Thing's notes and country."""
    _ready(root)
    return [p for p in schema.own_common(_check_schema(schema_name)) if p not in BOOKKEEPING]


def common(schema_name: str, root=None) -> list[str]:
    _ready(root)
    return [p for p in schema.common(_check_schema(schema_name)) if p not in BOOKKEEPING]


def themes() -> list[str]:
    return list(_cfg()["themes"])


def _excluded(prop: str) -> bool:
    return any(prop == x or (x.endswith("*") and prop.startswith(x[:-1])) for x in _cfg().get("exclude") or [])


def theme(prop: str, ftm_type: str = "string") -> str | None:
    """A property's theme: its name first, then its FtM type, else Other. None for housekeeping."""
    if _excluded(prop):
        return None
    cfg = _cfg()
    for t, names in (cfg.get("by_name") or {}).items():
        if prop in names:
            return t
    return (cfg.get("by_type") or {}).get(ftm_type) or cfg.get("other", "Other")


def relations_for(schema_name: str, root=None) -> list[dict]:
    """The relationships (edge schemata) and details (interval schemata with a link) this type can take part in:
    [{schema, label, role, role_label, other, other_label, range, edge}]. `role` is the property it fills, `other` the
    property at the other end, `range` the type that end must be."""
    _ready(root)
    out = []
    for n, s in schema.SCHEMA.items():
        if s.get("abstract") or s.get("deprecated") or schema.is_a(n, "Thing") or any(schema.is_a(n, a) for a in ARTIFACT_ROOTS):
            continue
        props = schema.resolve(n)["props"]
        e = s.get("edge")
        pairs = ([(e["source"], e["target"]), (e["target"], e["source"])] if e else
                 [(p, None) for p, d in props.items() if d["type"] == "entity" and p not in ("sources", "proof")])
        for role, other in pairs:
            rng = (props.get(role) or {}).get("range")
            if not (rng and schema.is_a(schema_name, rng)):
                continue
            out.append({"schema": n, "label": s["label"], "role": role, "role_label": props[role]["label"], "other": other,
                        "other_label": props[other]["label"] if other else "",
                        "range": ((props.get(other) or {}).get("range") or "Thing") if other else "", "edge": bool(e)})
    return sorted(out, key=lambda r: (not r["edge"], r["label"], r["role"]))


def archive_codes(root=None) -> dict[str, str]:
    """{Schema.prop: P…} the archive marked in its own extension file (.hydra/schema/extensions/archive.yaml)."""
    out = {}
    f = Path(root) / ARCHIVE_EXT if root else None
    if f and f.is_file():
        for sname, body in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).items():
            for p, d in ((body or {}).get("properties") or {}).items():
                if isinstance(d, dict) and d.get("wikidata"):
                    out[f"{sname}.{p}"] = str(d["wikidata"])
    return out


def code_of(prop: str, schema_name: str | None = None, root=None, marked: dict | None = None) -> str | None:
    from hydra import propgroups, wdprops
    marked = archive_codes(root) if marked is None else marked
    return (marked.get(f"{schema_name}.{prop}") if schema_name else None) or wdprops.code(prop, schema_name, root) \
        or propgroups.code_of(prop, schema_name, root) or None


def _required(schema_name: str) -> set[str]:
    out = {p for a in schema.ancestors(schema_name) for p in schema.SCHEMA[a]["required"]}
    edge = schema.SCHEMA[schema_name].get("edge")
    if edge:
        out |= {edge["source"], edge["target"]}
    elif "name" in schema.resolve(schema_name)["props"]:
        out.add("name")
    return out


def _check_schema(name: str) -> str:
    name = str(name or "").strip()
    if name not in schema.SCHEMA:
        close = [s for s in schema.SCHEMA if s.lower() == name.lower()]
        raise PropsError(f"no schema '{name}'" + (f"; did you mean '{close[0]}'?" if close else ""))
    return name


def describe(schema_name: str, level: str = "common", theme: str | None = None, root=None) -> list[dict]:
    """[{prop, label, type, range, required, theme, wd, common}]. `level` "common" is the fields to fill in; "all" every
    property the type takes. `theme` keeps one group."""
    _ready(root)
    name = _check_schema(schema_name)
    if level not in ("common", "all"):
        raise PropsError("level is `common` or `all`")
    want = {t.lower() for t in ([theme] if isinstance(theme, str) else theme or [])}
    props, fill, req, marked = schema.resolve(name)["props"], common(name), _required(name), archive_codes(root)
    fill_set, out = set(fill), []
    for p, d in props.items():
        if d.get("hidden") or p in ("sources", "proof"):
            continue
        if level == "common" and p not in fill_set:
            continue
        t = theme_of(p, d)
        if want and (t or "").lower() not in want:
            continue
        out.append({"prop": p, "label": d["label"], "type": d["type"], "range": d.get("range") or None, "required": p in req,
                    "theme": t, "wd": code_of(p, name, root, marked), "common": p in fill_set})
    order = {p: i for i, p in enumerate(fill)}
    return sorted(out, key=lambda r: (not r["required"], order.get(r["prop"], 10_000), r["prop"]))


def theme_of(prop: str, pdef: dict) -> str | None:
    return theme(prop, pdef.get("type", "string"))


def words(text: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", str(text or ""))
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def search(query: str, root=None) -> list[dict]:
    """Properties across all schemas whose name or label matches. A property is listed under the schema that declares it
    (its subtypes take it too)."""
    _ready(root)
    q = words(query)
    if not q:
        return []
    marked, out = archive_codes(root), []
    for sname, s in sorted(schema.SCHEMA.items()):
        if s.get("deprecated"):
            continue
        for p, d in s["properties"].items():
            if d.get("hidden") or p in ("sources", "proof"):
                continue
            hay = words(p) + words(d["label"])
            flat = "".join(hay)
            if all(any(w in h for h in hay) or w in flat for w in q):
                out.append({"schema": sname, "prop": p, "label": d["label"], "type": d["type"], "theme": theme_of(p, d),
                            "wd": code_of(p, sname, root, marked)})
    return out


# ---- D3: fields outside FtM ------------------------------------------------------------------------------------------

def _norm(text: str) -> str:
    return "".join(words(text))


def nearest(field: str, pdefs: dict) -> str | None:
    """The closest FtM field of the schema by name and label, when close."""
    names = {_norm(p): p for p in pdefs if not pdefs[p].get("hidden")}
    names.update({_norm(d["label"]): p for p, d in pdefs.items() if not d.get("hidden")})
    hit = difflib.get_close_matches(_norm(field), list(names), n=1, cutoff=0.75)
    return names[hit[0]] if hit else None


def guess_type(values: list[str]) -> str | None:
    from hydra import dates
    vals = [str(v) for v in values if str(v).strip()]
    if not vals:
        return None
    if all(dates.exact(v)[0] for v in vals):
        return "date"
    if all(re.fullmatch(r"-?\d+(\.\d+)?", v) for v in vals):
        return "number"
    if all(re.match(r"https?://", v) for v in vals):
        return "url"
    return None


def candidates(field: str, sname: str | None, values: list[str] | None = None, limit: int = 3):
    """The top catalogue matches for a field, or None when there is no catalogue."""
    from hydra.wikidata import catalog
    got = catalog.match(field, schema=sname, type=guess_type(values or []), limit=limit)
    return None if isinstance(got, dict) else got


def field_for(sname: str, code: str, root, pdefs: dict) -> str | None:
    """The field of the schema the archive maps the Wikidata code to, if any."""
    marked = archive_codes(root)
    hits = [p for p, d in pdefs.items() if not d.get("hidden") and p not in ("sources", "proof")
            and code_of(p, sname, root, marked) == code.upper()]
    return hits[0] if hits else None


def _merge(a: list, b: list) -> list:
    return list(dict.fromkeys([*a, *b]))


def route_extras(root, sname: str, props: dict, rec: dict, skip=()) -> list[dict]:
    """Take the properties the schema does not have out of `props` and keep them in rec["_meta"]["extra"]. A key like P1449
    goes to the field the archive maps that code to, else is kept under its code's label with `wd` set. Returns one finding
    per field: {field, nearest, wikidata: [{code, label, score}], unassigned, moved_to?}. Never refuses, never drops."""
    from hydra.wikidata import catalog
    pdefs = schema.resolve(sname)["props"]
    cat, findings = catalog.load(), []
    for p in list(props):
        if p in pdefs or p in skip or p == "proof":
            continue
        vals = props.pop(p)
        field, wd = p, None
        if PCODE.match(p):
            wd = p.upper()
            hit = field_for(sname, wd, root, pdefs)
            if hit:
                props[hit] = _merge(props.get(hit) or [], vals)
                rec.setdefault("_meta", {}).setdefault("wd", {})[hit] = wd
                findings.append({"field": p, "moved_to": hit, "wikidata": [], "nearest": None, "unassigned": False})
                continue
            field = ((catalog.lookup(wd, cat) or {}).get("label") or wd)
        extra = rec.setdefault("_meta", {}).setdefault("extra", {})
        slot = extra.setdefault(field, {"values": [], "wd": None})
        slot["values"] = _merge(slot.get("values") or [], vals)
        if wd:
            slot["wd"] = wd
        near = nearest(field, pdefs)
        cands = [] if wd else (candidates(field, sname, slot["values"]) or [])
        findings.append({"field": field, "nearest": near, "unassigned": not (near or cands or wd),
                         "wikidata": [{"code": c["code"], "label": c["label"], "score": c["score"]} for c in cands]
                                     + ([{"code": wd, "label": field, "score": 1.0}] if wd else []),
                         "catalogue": None if cat else "missing"})
    return findings


def _collections(root):
    from hydra import collections_io
    cdir = Path(root) / layout.COLLECTIONS_DIR
    for f in sorted(cdir.glob("*.json")) if cdir.is_dir() else []:
        recs, lines = collections_io.read(f)
        if isinstance(recs, list) and all(isinstance(r, dict) for r in recs):
            yield f, recs, lines


def extra_fields(root) -> list[dict]:
    """Every extra field across the archive: [{field, schema, records, wd, candidates}]."""
    _ready(root)
    groups: dict = {}
    for f, recs, _ in _collections(root):
        for r in recs:
            for field, slot in ((r.get("_meta") or {}).get("extra") or {}).items():
                g = groups.setdefault((field, r.get("schema")), {"field": field, "schema": r.get("schema"), "records": 0,
                                                                  "wd": None, "values": []})
                g["records"] += 1
                g["wd"] = g["wd"] or (slot or {}).get("wd")
                g["values"] = _merge(g["values"], (slot or {}).get("values") or [])[:20]
    out = []
    for g in groups.values():
        cands = [] if g["wd"] else candidates(g["field"], g["schema"], g["values"])
        out.append({"field": g["field"], "schema": g["schema"], "records": g["records"], "wd": g["wd"],
                    "candidates": [{"code": c["code"], "label": c["label"], "score": c["score"]} for c in cands]
                                  if cands else ([] if cands is not None else "no catalogue")})
    return sorted(out, key=lambda g: (-g["records"], g["field"]))


def _fits(ftype: str, value: str) -> bool:
    from hydra import dates
    if ftype == "date":
        return bool(dates.exact(value)[0])
    if ftype == "number":
        return bool(re.fullmatch(r"-?\d+([.,]\d+)?", str(value).strip()))
    return True


_DATATYPE = {"time": "date", "quantity": "number", "url": "url", "external-id": "identifier"}
NAME = re.compile(r"^[a-z][A-Za-z0-9]*$")


HEAD = "# archive.yaml: properties this archive adds to FtM types (fields outside FtM, each with its Wikidata code).\n\n"


def _extension_edit(root, sname: str, name: str, ftype: str, wd: str, label: str) -> None:
    """Add one property to the archive's own extension file."""
    f = Path(root) / ARCHIVE_EXT
    doc = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}
    doc.setdefault(sname, {}).setdefault("properties", {})[name] = {"label": label, "type": ftype, "wikidata": wd}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(HEAD + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")


def assign_field(root, field: str, schema_name: str, to: str, wd: str | None = None, confirm: bool = False,
                 rebuild: bool = True, who: str | None = None) -> dict:
    """Move an extra field's values on. `to` is `Schema.prop` (an FtM field; refused if a value does not fit its type),
    `new:<name>` (a property of this archive's own, with `wd`: P…), or `drop`. Previews unless `confirm`. One history step."""
    from hydra import build, history, wdprops
    from hydra.wikidata import catalog
    root = Path(root)
    _ready(root)
    sname = _check_schema(schema_name)
    to = str(to or "").strip()
    held = [(f, recs, lines, [r for r in recs if r.get("schema") and schema.is_a(r["schema"], sname)
                                and field in ((r.get("_meta") or {}).get("extra") or {})]) for f, recs, lines in _collections(root)]
    held = [h for h in held if h[3]]
    if not held:
        raise PropsError(f"no {sname} record keeps an extra field '{field}'; extra_fields lists them")
    n = sum(len(h[3]) for h in held)
    values = _merge([], [v for h in held for r in h[3] for v in r["_meta"]["extra"][field].get("values") or []])
    marked = next((r["_meta"]["extra"][field].get("wd") for h in held for r in h[3] if r["_meta"]["extra"][field].get("wd")), None)
    plan: dict = {"field": field, "schema": sname, "records": n, "values": values[:10]}
    code = (wd or marked or "").strip().upper() or None
    if code and not PCODE.match(code):
        raise PropsError(f"'{wd}' is not a Wikidata property code (P followed by digits)")
    ext = None
    if to == "drop":
        plan["action"] = f"remove '{field}' from {n} records (the values are listed here and gone after confirm)"
        target = None
    elif to.startswith("new:"):
        name = to[4:].strip()
        if not NAME.match(name):
            raise PropsError(f"'{name}' cannot name a property (a lower-case letter first, then letters and digits)")
        if name in schema.resolve(sname)["props"]:
            raise PropsError(f"{sname} already has '{name}'; assign to {sname}.{name} instead")
        if not code:
            raise PropsError("a new property takes a Wikidata code: give `wd` (P…), or find one with `properties`")
        entry = catalog.lookup(code) or {}
        ftype = guess_type(values) or _DATATYPE.get(entry.get("datatype", ""), "string")
        label = (entry.get("label") or re.sub(r"(?<!^)(?=[A-Z])", " ", name)).strip()
        label = label[:1].upper() + label[1:]
        plan["action"] = f"add property {sname}.{name} ({ftype}, {code}) to {ARCHIVE_EXT} and move the values there"
        ext, target = (name, ftype, code, label), name
    else:
        m = re.fullmatch(r"([A-Za-z]+)\.([A-Za-z0-9]+)", to)
        if not m:
            raise PropsError("`to` is `Schema.prop`, `new:<name>` or `drop`")
        tschema, target = _check_schema(m.group(1)), m.group(2)
        tdef = schema.resolve(tschema)["props"].get(target)
        if not tdef or tdef.get("hidden"):
            raise PropsError(f"{tschema} has no property '{target}'; properties lists them")
        if not schema.is_a(sname, tschema):
            raise PropsError(f"{sname} records cannot take {tschema}.{target}: {sname} is not a {tschema}")
        bad = [v for v in values if not _fits(tdef["type"], v)]
        if bad:
            raise PropsError(f"the values do not fit {tschema}.{target} ({tdef['type']}): {', '.join(map(repr, bad[:3]))}")
        plan["action"] = f"move the values to {tschema}.{target}"
        code = code or wdprops.code(target, sname, root)
    plan["wd"] = code
    if not confirm:
        return {"preview": plan, "confirm": "call again with confirm=true once the person agrees"}
    old = {}
    if ext:
        f = root / ARCHIVE_EXT
        old[f] = f.read_bytes() if f.is_file() else None
        _extension_edit(root, sname, ext[0], ext[1], ext[2], ext[3])
    for f, recs, lines, mine in held:
        old[f] = f.read_bytes()
        for r in mine:
            slot = r["_meta"]["extra"].pop(field)
            if not r["_meta"]["extra"]:
                r["_meta"].pop("extra")
            if target:
                r.setdefault("properties", {})[target] = _merge(r["properties"].get(target) or [], slot.get("values") or [])
                if code:
                    r["_meta"].setdefault("wd", {})[target] = code
            if not r["_meta"]:
                r.pop("_meta")
        from hydra import collections_io
        collections_io.write(f, recs, lines)
    out = {"saved": True, **plan}
    if rebuild:
        try:
            schema.load(root=root)
            out["build"] = build.report(root, build.build_archive(root), verb="Rebuilt")
        except Exception as e:                       # put the files back as they were
            for f, b in old.items():
                f.write_bytes(b) if b is not None else f.unlink(missing_ok=True)
            schema.load(root=root)
            raise PropsError(f"the build failed, so nothing was kept: {e}") from None
    snap = history.auto(root, f"assign extra field {field} ({sname}) to {to}", who=who)
    if snap:
        out["snapshot"] = snap
    return out
