"""wdlayer.py — the Wikidata layer: which Wikidata property each field is, as data of its own beside FollowTheMoney and
hydra's extensions, never inside them (plan: wikidata-layer.md).

    .hydra/schema/wikidata/properties.yaml   {properties: {key: "P…"}, none: [key]}
    .hydra/schema/wikidata/classes.yaml      {classes: {Q…: Schema}}

    path(root, name)  the file `errors` checks: the archive's own `.hydra/schema/wikidata/<name>.yaml`, else the shipped one
    files(root)       every file `load` reads, in the order it lays them down (wdprops keys its cache on them)
    load(root)        {"properties": {key: "P…"}, "none": [key], "classes": {Q…: schema}}: the layer as applied
    legacy(root)      {Schema.prop: "P…"}: `wikidata:` keys an archive's extensions/archive.yaml still holds (older writes)
    set_codes(root, codes)  write {key: "P…"} into the archive's own properties.yaml, made if missing; comments kept
    move_legacy(root)  the legacy keys into the archive's own layer, and out of extensions/archive.yaml (`upgrade`)
    problems(root)    [(file, where, message)]: what in the layer does not fit the loaded model; errors(root) as text

The layer is laid down in two parts, the second on top: the layer hydra ships, then the archive's own layer (the `wikidata:`
keys an older archive's extensions/archive.yaml holds are not read: `upgrade` moves them in). The archive's keys win, and a code
added to the shipped layer later reaches an archive whose own copy was made before it. A key in the archive's `none:`
takes the shipped code away.

A key is `Schema.field` or a bare `field`. The layer is applied after the model: the schema loader never reads it, and
`errors` loads FtM and the extensions first, then checks each key against them. `Schema.field` must name a type and one
of its fields (a parent type's field counts; `GeoLink.<role>` may name a role of .hydra/rules/geo.yaml); a bare field
must be a field of at least one type. A key that does not resolve is an error in the layer, never a change to the model.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from hydra.archive import layout, resources, yamlcache
from hydra.schema import loader as schema

PCODE = re.compile(r"^P[1-9][0-9]*$")
QCLASS = re.compile(r"^Q[1-9][0-9]*$")
GEOLINK = "GeoLink"
NAMES = ("properties", "classes")
LEGACY = f"{layout.EXTENSIONS_DIR}/archive.yaml"       # where an archive's own codes were written before the layer

HEAD = ("# .hydra/schema/wikidata/properties.yaml — this archive's own Wikidata codes (hydra/schema/wdlayer.py), laid\n"
        "# over the layer hydra ships: a key here wins. `Schema.field` or a bare `field` -> \"P…\"; `none:` lists fields\n"
        "# with no Wikidata property. Each key must name a type and field of the archive's model.\n\n")


def shipped(name: str) -> Path:
    return resources.TEMPLATE / layout.WIKIDATA_LAYER / f"{name}.yaml"


def own(root, name: str) -> Path | None:
    return Path(root) / layout.WIKIDATA_LAYER / f"{name}.yaml" if root else None


def path(root, name: str) -> Path:
    mine = own(root, name)
    return mine if mine and yamlcache.is_file(mine) else shipped(name)


def files(root=None, names=NAMES) -> list[Path]:
    """Every file `load(root)` reads (or would, were it there), in the order it lays them down; with `names`
    ("properties",), those `load(root, classes=False)` reads."""
    out = [shipped(n) for n in names]
    if root:
        out += [own(root, n) for n in names]
    return out


def _doc(f: Path | None) -> dict:
    doc = yamlcache.load(f) if f and yamlcache.is_file(f) else {}
    return doc if isinstance(doc, dict) else {}


def _part(props: dict, classes: dict) -> dict:
    return {"properties": {str(k): str(v) for k, v in (props.get("properties") or {}).items()},
            "none": [str(k) for k in props.get("none") or []],
            "classes": {str(k): str(v) for k, v in (classes.get("classes") or {}).items()}}


def legacy(root=None) -> dict[str, str]:
    """{Schema.prop: P…}: the `wikidata:` keys of an archive's .hydra/schema/extensions/archive.yaml, where hydra wrote an
    archive's own codes before the layer. Not read: `hydra-ctl upgrade` moves them into the layer."""
    out = {}
    for sname, body in (_doc(Path(root) / LEGACY) if root else {}).items():
        for p, d in ((body or {}).get("properties") or {} if isinstance(body, dict) else {}).items():
            if isinstance(d, dict) and d.get("wikidata"):
                out[f"{sname}.{p}"] = str(d["wikidata"])
    return out


def load(root=None, classes: bool = True) -> dict:
    """The layer as applied: the shipped layer, the archive's own layer on top. Without
    `classes`, classes.yaml is not read ("classes" is {})."""
    cls = (lambda f: _doc(f)) if classes else (lambda f: {})
    base = _part(_doc(shipped("properties")), cls(shipped("classes")))
    if not root:
        return base
    mine = _part(_doc(own(root, "properties")), cls(own(root, "classes")))
    props = dict(base["properties"])
    for k in mine["none"]:
        props.pop(k, None)
    props.update(mine["properties"])
    none = [k for k in dict.fromkeys(base["none"] + mine["none"]) if k not in props]
    return {"properties": props, "none": none, "classes": {**base["classes"], **mine["classes"]}}


def geo_roles(root=None) -> set[str]:
    """The geo link roles a `GeoLink.<role>` key may name: the archive's own .hydra/rules/geo.yaml and the shipped one's
    (an older archive's file still reaches the roles shipped later, as geo/conf.py reads them). Read here, not through
    geo/conf.py, which sits above the schema layer."""
    files_ = {resources.TEMPLATE / layout.GEO} | ({Path(root) / layout.GEO} if root else set())
    return {str(r) for f in files_ for r in (_doc(f).get("roles") or {})}


def problems(root=None) -> list[tuple[str, str, str]]:
    """[(file, where, message)]: every key of the layer file `path(root, name)` names (the archive's own, else the
    shipped one) that names no type and field of the loaded model, every code that is not a P-code, and every class whose
    schema is no type. `file` is relative to the archive. Loads the model (the archive's, else the shipped one) first."""
    rel = {n: f"{layout.WIKIDATA_LAYER}/{n}.yaml" for n in NAMES}
    docs, out = {}, []
    for n in NAMES:
        try:
            got = yamlcache.load(path(root, n)) if yamlcache.is_file(path(root, n)) else {}
        except yaml.YAMLError as e:
            out.append((rel[n], "", f"not valid YAML: {e}"))
            got = {}
        if got is not None and not isinstance(got, dict):
            out.append((rel[n], "", "must be a mapping; ignored"))
        docs[n] = got if isinstance(got, dict) else {}
    layer = _part(docs["properties"], docs["classes"])
    schema.ensure_for(root or resources.TEMPLATE)
    roles = geo_roles(root)
    fields = {n: set(schema.resolve(n)["props"]) for n in schema.SCHEMA}
    anywhere = set().union(*fields.values()) if fields else set()

    def why(key: str) -> str | None:
        sname, dot, field = key.rpartition(".")
        if not dot:
            return None if key in anywhere else f"no type has a field '{key}'"
        if sname not in schema.SCHEMA:
            return f"no type '{sname}'"
        if field in fields[sname] or (sname == GEOLINK and field in roles):
            return None
        return f"{sname} has no field '{field}'" + (" and geo.yaml no role by that name" if sname == GEOLINK else "")

    p = rel["properties"]
    for key, code in layer["properties"].items():
        if not PCODE.match(code):
            out.append((p, f"properties.{key}", f"'{code}' is not a Wikidata property code (P followed by digits)"))
        w = why(key)
        if w:
            out.append((p, f"properties.{key}", w))
    for key in layer["none"]:
        w = why(key)
        if w:
            out.append((p, f"none.{key}", w))
        if key in layer["properties"]:
            out.append((p, f"none.{key}", f"also mapped in properties (to {layer['properties'][key]})"))
    for q, sname in layer["classes"].items():
        if not QCLASS.match(q):
            out.append((rel["classes"], f"classes.{q}", "not a Wikidata item id (Q followed by digits)"))
        if sname not in schema.SCHEMA:
            out.append((rel["classes"], f"classes.{q}", f"no type '{sname}'"))
    return out


def errors(root=None) -> list[str]:
    """`problems` as text, `where: message`; [] when the layer fits the model."""
    return [f"{w}: {m}" if w else m for _, w, m in problems(root)]


# ---- writing an archive's own codes ----------------------------------------------------------------------------------

_TOP = re.compile(r"^[^\s#]")


def _with_codes(text: str, codes: dict[str, str]) -> str | None:
    """`text` (a properties.yaml) with each code's line rewritten, or added at the end of the `properties:` block; None
    when the file has no block-style `properties:` to write into."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if re.match(r"^properties:\s*(#.*)?$", ln)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if _TOP.match(lines[i])), len(lines))
    body = [i for i in range(start + 1, end) if lines[i].strip() and not lines[i].lstrip().startswith("#")]
    indent = re.match(r"^(\s*)", lines[body[0]]).group(1) if body else "  "
    last = body[-1] if body else start
    for key, code in codes.items():
        line = f'{indent}{key}: "{code}"'
        pat = re.compile(r"^\s+[\"']?%s[\"']?\s*:" % re.escape(key))
        hit = next((i for i in body if pat.match(lines[i])), None)
        if hit is not None:
            lines[hit] = line
        else:
            lines.insert(last + 1, line)
            last += 1
            body.append(last)
    return "\n".join(lines)


def set_codes(root, codes: dict[str, str]) -> Path:
    """Write {key: "P…"} into the archive's own .hydra/schema/wikidata/properties.yaml, made (with only these keys) when
    missing. The file's comments and order are kept: a key already there has its line rewritten, a new one goes at the
    end of `properties:`. Returns the file."""
    f = own(root, "properties")
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    if not text.strip():
        new = HEAD + "properties:\n" + "".join(f'  {k}: "{v}"\n' for k, v in codes.items()) + "\nnone: []\n"
    else:
        doc = yamlcache.parse(text)
        doc = doc if isinstance(doc, dict) else {}
        want = {**doc, "properties": {**(doc.get("properties") or {}), **codes}}
        new = _with_codes(text, codes)
        if new is None or yamlcache.parse(new) != want:
            lead = "".join(ln + "\n" for ln in text.split("\n") if ln.startswith("#"))
            new = lead + "\n" + yaml.safe_dump(want, sort_keys=False, allow_unicode=True)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(new if new.endswith("\n") else new + "\n", encoding="utf-8", newline="\n")
    return f


_BLOCK_WD = re.compile(r"^\s+wikidata\s*:.*$")
_FLOW_WD = re.compile(r"(,\s*wikidata\s*:\s*[^,}\n]+|\bwikidata\s*:\s*[^,}\n]+,\s*)")


def _without_codes(doc: dict) -> dict:
    out = {}
    for sname, body in doc.items():
        if isinstance(body, dict) and isinstance(body.get("properties"), dict):
            body = {**body, "properties": {p: ({k: v for k, v in d.items() if k != "wikidata"} if isinstance(d, dict) else d)
                                           for p, d in body["properties"].items()}}
        out[sname] = body
    return out


def move_legacy(root) -> dict[str, str]:
    """Move the `wikidata:` keys of the archive's extensions/archive.yaml into its own layer: each code the archive's own
    layer does not already name is written there (a key it names, in `properties` or `none`, wins today, so the old key
    is dropped), and every `wikidata:` key leaves the extension file, its comments and the rest as they were. Every code
    read stays the same. Returns the codes written."""
    root = Path(root)
    old = legacy(root)
    if not old:
        return {}
    mine = _part(_doc(own(root, "properties")), {})
    have = set(mine["properties"]) | set(mine["none"])                # the archive's own layer already says
    moved = {k: v for k, v in old.items() if k not in have}
    if moved:
        set_codes(root, moved)
    f = root / LEGACY
    text = f.read_text(encoding="utf-8")
    want = _without_codes(yamlcache.parse(text) or {})
    lines = [ln if ln.lstrip().startswith("#") or "{" not in ln else _FLOW_WD.sub("", ln)
             for ln in text.split("\n") if not _BLOCK_WD.match(ln)]
    new = "\n".join(lines)
    if yamlcache.parse(new) != want:
        lead = "".join(ln + "\n" for ln in text.split("\n") if ln.startswith("#"))
        new = lead + "\n" + yaml.safe_dump(want, sort_keys=False, allow_unicode=True)
    f.write_text(new, encoding="utf-8", newline="\n")
    return moved
