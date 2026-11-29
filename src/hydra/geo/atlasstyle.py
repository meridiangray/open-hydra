"""atlasstyle.py — the Atlas's map style as one table: lines, areas and points, each in light and dark.

The built-in table is `atlas-style.yaml` beside this file. A Bazaar package may carry the same shape in
`provides.symbology.atlas` (hydra/atlas-standard does); installed in an archive (its lock), its classes take over the
built-in ones they bind. Nothing else holds these colours: the map (wiki/assets/geomap.js) draws from `for_map`, the
Symbology page lists `classes`, and the aspect chips and geo tools take their icons from `role_icons` and `kind_icons`.

    lines   {label, light, dark, width, dash?, opacity?, casing?, atlas?, flavour?}   a colour per mode, a width per zoom
    areas   {label, light: {fill, outline?}, dark: {...}, atlas?, flavour?}
    groups  {Admin|Fixed|Transport|Mobile|Areas: {light, dark}}                       the colour a point's icon is drawn in
    points  {label, group, icon, role?|kind?|osm?}                                    one Tabler icon each (package only)

The archive may carry the same shape in `.hydra/rules/atlas-style.yaml` (layout.ATLAS_STYLE): per class only the keys it
changes (a colour, a width), laid over the package's class or the built-in one; a class neither has is a whole one.

`atlas` names the Atlas layer a class paints (ATLAS_LINES, ATLAS_AREAS); `flavour` the Streets (Protomaps) colour it sets
(one name or a list). A class with neither is a class for sources that carry it (a pipeline, a ferry); it is listed and
swatched, and drawn by whoever draws that source.

    load(root)      -> {source, lines, areas, groups, points}   the active package's table (else the built-in one), the archive's over it
    base(root)      -> the same without the archive's own keys;  own(root) -> the archive's file as written
    for_map(root)   -> what the map reads: every Atlas layer's style (package over built-in), the Streets flavour, the icons
    role_icons(root), kind_icons(root)   {role: icon token}, {kind: icon token} the active package gives, else {}
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

import yaml

from hydra.archive import layout, rulekeys as rk
from hydra.machine import packages

BUILTIN = Path(__file__).with_name("atlas-style.yaml")
ATLAS_LINES = ("road-a", "road-b", "river-a", "river-b", "adm0", "adm1", "adm2", "eez")
ATLAS_AREAS = ("land", "water")
GROUPS = ("Admin", "Fixed", "Transport", "Mobile", "Areas")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_kept: dict = {}
SECTIONS = ("lines", "areas", "groups", "points")
_colours = lambda *at: rk.key("colour", "colour2", "Colour", "Style", at=list(at), always=True)
# the keys of each class, described once (archive/rulekeys.py): the Symbology page draws its pane from this
DESC = {"": [rk.key(x, "hidden") for x in SECTIONS],
        "lines.*": [rk.key("label", "name"), _colours("light", "dark"),
                    rk.key("width", "zoom", "Width", "Style", always=True),
                    rk.key("opacity", "number", "Opacity", "Style", step=.05, default=1),
                    rk.key("casing", "colour2", "Casing", "Style", at=["casing.light", "casing.dark"]),
                    rk.key("casing_flavour", "hidden", at=["casing.flavour"]),
                    rk.key("dash", "nums", "Dash", "Style"),
                    rk.key("atlas", "enum", "Atlas", "Paints", opts=[(x, x) for x in ATLAS_LINES], always=True),
                    rk.key("flavour", "words", "Streets", "Paints", plain=True)],
        "areas.*": [rk.key("label", "name"), rk.key("fill", "colour2", "Fill", "Style", at=["light.fill", "dark.fill"], always=True),
                    rk.key("outline", "colour2", "Outline", "Style", at=["light.outline", "dark.outline"]),
                    rk.key("atlas", "enum", "Atlas", "Paints", opts=[(x, x) for x in ATLAS_AREAS], always=True),
                    rk.key("flavour", "words", "Streets", "Paints", plain=True)],
        "groups.*": [_colours("light", "dark")],
        "points.*": [rk.key("label", "name"), rk.key("icon", "icon"),
                     rk.key("group", "enum", "Group", "Style", opts="groups", always=True),
                     rk.key("role", "hidden"), rk.key("kind", "hidden"), rk.key("osm", "hidden")]}
READS = rk.reads(DESC)


class StyleError(ValueError):
    pass


def _read(f: Path) -> dict:
    k = (str(f), f.stat().st_mtime_ns)
    if k not in _kept:
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        _kept[k] = check(doc, f.name)
    return _kept[k]


def check(doc, where: str = "atlas style") -> dict:
    bad = problems(doc)
    if bad:
        raise StyleError(f"{where}: " + "; ".join(bad))
    return doc


def problems(doc) -> list[str]:
    """What is wrong with a table (empty: nothing)."""
    if not isinstance(doc, dict):
        return ["a mapping of lines, areas, groups and points"]
    out = [f"unknown key {k!r}" for k in doc if k not in ("lines", "areas", "groups", "points")]
    colour = lambda v: isinstance(v, str) and COLOUR.fullmatch(v)
    names = lambda v: [v] if isinstance(v, str) else v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None
    for i, d in (doc.get("lines") or {}).items():
        at = f"lines.{i}"
        if not isinstance(d, dict) or not d.get("label"):
            out.append(f"{at}: needs a label")
            continue
        out += [f"{at}.{m}: a #rrggbb colour" for m in ("light", "dark") if not colour(d.get(m))]
        w = d.get("width")
        if not (isinstance(w, (int, float)) and w > 0) and not (isinstance(w, list) and w and all(
                isinstance(s, list) and len(s) == 2 and all(isinstance(x, (int, float)) for x in s) for s in w)):
            out.append(f"{at}.width: a number or [[zoom, px], ...]")
        if d.get("atlas") is not None and d["atlas"] not in ATLAS_LINES:
            out.append(f"{at}.atlas: one of {', '.join(ATLAS_LINES)}")
        if "flavour" in d and names(d["flavour"]) is None:
            out.append(f"{at}.flavour: a name or a list of names")
        c = d.get("casing")
        if c is not None and not (isinstance(c, dict) and colour(c.get("light")) and colour(c.get("dark"))):
            out.append(f"{at}.casing: {{light, dark}} colours")
    for i, d in (doc.get("areas") or {}).items():
        at = f"areas.{i}"
        if not isinstance(d, dict) or not d.get("label"):
            out.append(f"{at}: needs a label")
            continue
        for m in ("light", "dark"):
            s = d.get(m)
            if not isinstance(s, dict) or not colour(s.get("fill")) or ("outline" in s and not colour(s["outline"])):
                out.append(f"{at}.{m}: {{fill, outline?}} #rrggbb colours")
        if d.get("atlas") is not None and d["atlas"] not in ATLAS_AREAS:
            out.append(f"{at}.atlas: one of {', '.join(ATLAS_AREAS)}")
        if "flavour" in d and names(d["flavour"]) is None:
            out.append(f"{at}.flavour: a name or a list of names")
    gs = doc.get("groups") or {}
    for g, d in gs.items():
        if g not in GROUPS or not isinstance(d, dict) or not colour(d.get("light")) or not colour(d.get("dark")):
            out.append(f"groups.{g}: one of {', '.join(GROUPS)}, with light and dark colours")
    for i, d in (doc.get("points") or {}).items():
        at = f"points.{i}"
        if not isinstance(d, dict) or not d.get("label") or not d.get("icon"):
            out.append(f"{at}: needs a label and an icon")
        elif d.get("group") not in gs:
            out.append(f"{at}.group: one of the table's groups ({', '.join(gs)})")
        elif not any(d.get(k) for k in ("role", "kind", "osm")):
            out.append(f"{at}: says nothing it is for (role, kind or osm)")
    for layer, ids in (("atlas", ATLAS_LINES + ATLAS_AREAS),):
        seen: dict = {}
        for sect in ("lines", "areas"):
            for i, d in (doc.get(sect) or {}).items():
                if isinstance(d, dict) and d.get(layer):
                    if d[layer] in seen:
                        out.append(f"{sect}.{i}.{layer}: {d[layer]} is already painted by {seen[d[layer]]}")
                    seen[d[layer]] = f"{sect}.{i}"
    return out


def own(root) -> dict:
    """The archive's file as written: {lines|areas|groups|points: {class: the keys it sets}}; {} without one."""
    f = Path(root) / layout.ATLAS_STYLE if root else None
    if not f or not f.is_file():
        return {}
    doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise StyleError(f"{layout.ATLAS_STYLE}: a mapping of lines, areas, groups and points")
    bad = [f"unknown key {k!r}" for k in doc if k not in SECTIONS]
    for sec in SECTIONS:
        for cid, d in (doc.get(sec) or {}).items():
            if not isinstance(d, dict):
                bad.append(f"{sec}.{cid}: a mapping of the keys it sets")
            else:
                bad += [f"{sec}.{cid}: unknown key {k!r}" for k in d if k not in READS[f"{sec}.*"]]
    if bad:
        raise StyleError(f"{layout.ATLAS_STYLE}: " + "; ".join(bad))
    return doc


def over(table: dict, mine: dict) -> dict:
    """`table` with the archive's keys laid over each class (a nested colour is merged, not replaced); a class it lacks is added."""
    out = copy.deepcopy(table)
    for sec in SECTIONS:
        into = out.setdefault(sec, {})
        for cid, d in (mine.get(sec) or {}).items():
            at = into.setdefault(cid, {})
            for k, v in d.items():
                at[k] = {**at[k], **v} if isinstance(v, dict) and isinstance(at.get(k), dict) else copy.deepcopy(v)
    return out


def builtin() -> dict:
    return copy.deepcopy(_read(BUILTIN))


def package(root) -> tuple[str, dict] | None:
    """(name, table) of the first package in the archive's lock that carries an Atlas style, else None."""
    for p in packages.active(root):
        v = (p["manifest"]["provides"].get("symbology") or {}).get("atlas")
        if v and (p["path"] / v).is_file():
            return p["name"], copy.deepcopy(_read(p["path"] / v))
    return None


def base(root) -> dict:
    """The table under the archive's own: the active package's, else the built-in one."""
    got = package(root)
    if got:
        return {"source": got[0], **{k: got[1].get(k) or {} for k in SECTIONS}}
    b = builtin()
    return {"source": "built-in", "lines": b["lines"], "areas": b["areas"], "groups": {}, "points": {}}


def load(root) -> dict:
    """`base` with the archive's own keys over it, checked as a whole."""
    b = base(root)
    mine = own(root)
    if not mine:
        return b
    merged = over({k: b[k] for k in SECTIONS}, mine)
    check(merged, layout.ATLAS_STYLE)
    return {"source": b["source"], **merged}


def _ids(table: dict, section: str) -> dict:
    """{Atlas layer: the class painting it} of a section."""
    return {d["atlas"]: i for i, d in (table.get(section) or {}).items() if d.get("atlas")}


def _keys(v) -> list[str]:
    return [v] if isinstance(v, str) else list(v or [])


def for_map(root) -> dict:
    """What the map reads: {lines: {Atlas layer: {light, dark, width, dash?, opacity?}}, areas: {Atlas layer: {light, dark}},
    flavour: {light: {key: colour}, dark: {...}}}. A class the package leaves out is drawn as the built-in table has it;
    `flavour` is the Streets colours the table sets (the built-in's, then the package's over them)."""
    tables = [builtin()]
    got = package(root)
    if got:
        tables.append(got[1])
    mine = own(root)                          # the archive's keys over each table's class of that id; a class neither has joins the last table
    if mine:
        tables = [over(t, {s: {i: d for i, d in (mine.get(s) or {}).items() if i in (t.get(s) or {})} for s in SECTIONS}) for t in tables]
        tables[-1] = over(tables[-1], {s: {i: d for i, d in (mine.get(s) or {}).items() if not any(i in (t.get(s) or {}) for t in tables)}
                                       for s in SECTIONS})
    lines: dict = {}
    areas: dict = {}
    flavour: dict = {"light": {}, "dark": {}}
    for t in tables:
        for i, d in (t.get("lines") or {}).items():
            if d.get("atlas"):
                lines[d["atlas"]] = {k: d[k] for k in ("light", "dark", "width", "dash", "opacity") if k in d}
            for m in flavour:
                for k in _keys(d.get("flavour")):
                    flavour[m][k] = d[m]
                for k in _keys((d.get("casing") or {}).get("flavour")):
                    flavour[m][k] = d["casing"][m]
        for i, d in (t.get("areas") or {}).items():
            if d.get("atlas"):
                areas[d["atlas"]] = {m: dict(d[m]) for m in ("light", "dark")}
            for m in flavour:
                for k in _keys(d.get("flavour")):
                    flavour[m][k] = d[m]["fill"]
    return {"source": got[0] if got else "built-in", "lines": lines, "areas": areas, "flavour": flavour}


def _points(root) -> dict:
    return load(root)["points"] if package(root) else {}


def role_icons(root) -> dict:
    return {d["role"]: d["icon"] for d in _points(root).values() if d.get("role")}


def kind_icons(root) -> dict:
    return {d["kind"]: d["icon"] for d in _points(root).values() if d.get("kind")}
