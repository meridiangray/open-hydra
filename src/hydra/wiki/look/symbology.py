"""symbology.py — the Symbology page: every icon, badge and image rule the archive draws with, in one
place, each with what it reaches, and the empty ones ready to fill.

    Entry types   each type's icon (wiki.yaml `icons:` over the built-in set) and how many entries it marks
    Badges        each derived badge (badges.py) as a sentence: role, service and industry rules, each with its icon and
                  the pages it reaches; the editor writes .hydra/rules/badges.yaml (wiki.yaml `badge_rules:` still wins)
    Positions     the rank ladder, and the icon a hints.yaml rule gives each position
    Image rules   every hints.yaml rule: what it matches, what it sets, how many entries it reached
    Library       the icons there are to choose from: the archive's own (.hydra/resources/icons/), then hydra's; the picker
                  also searches this machine's icon library (iconlib.py: Tabler, game-icons.net) by name, `tabler:home`,
                  `game:spell-book`, and a chosen one is copied into the archive's resources/icons/ as one file

model(wiki) -> the page's data, with a pane for every selection (symrules.panes: its declared keys and values, source, reach and
findings); symrules.set_ is the one writer (the live wiki's POST /symbology/set). assets/symbology.js draws the page from
the panes with assets/rulectl.js, one control for each kind of key.
"""
from __future__ import annotations

import base64
import json
import re
from collections import Counter
from pathlib import Path

import yaml

from hydra.schema import loader as hschema
from hydra.shape import archetypes, rarityof
from hydra.structure import tree
from hydra.machine import iconlib
from hydra.archive import layout, resources
from hydra.wiki import manage
from hydra.wiki.look import assets, badges, icons
from hydra.shape import rules as shape_rules
from hydra.geo import aspects, atlasstyle, conf as gconf
from hydra.rarity import layer
from hydra.wiki.look import rarity

TOKEN = re.compile(r"[a-z0-9-]+")


def library(root) -> dict[str, dict]:
    """{token: {svg, own}}: every icon under the archive's resources/icons/, then hydra's (the archive's wins)."""
    out = {}
    for base, own in ((resources.TEMPLATE / layout.RESOURCES_DIR, False), (Path(root) / layout.RESOURCES_DIR, True)):
        for f in sorted((base / "icons").glob("*.svg")):
            if TOKEN.fullmatch(f.stem):
                out[f.stem] = {"own": own}
    for t, x in out.items():
        x["svg"] = icons.svg(root, t, 20)
    return dict(sorted(out.items()))


def search(q: str, limit: int = 120) -> list[dict]:
    """The picker's search of this machine's icon library: [{name, svg, by}] ([] before `python -m hydra.machine.iconlib fetch`)."""
    return [{"name": n, "svg": icons.svg(None, n, 20), "by": iconlib.author(n)} for n in iconlib.search(q, limit)]


def _adopt(root, value: str) -> str:
    """A library name (`game:spell-book`) becomes a file in the archive's own icons (`game-spell-book`); anything else is as given."""
    if ":" in (value or ""):
        return iconlib.import_to(root, value)
    return value


def _hints(root) -> list[dict]:
    p = Path(root) / layout.HINTS
    doc = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}
    rows = doc.get("hints") if isinstance(doc, dict) else None
    return [h for h in rows or [] if isinstance(h, dict)]


def _preview(root, rel: str) -> str:
    """An image a rule sets, small enough to show: an icon inline, a picture as a data URL ("" when too big)."""
    rel = str(rel or "")
    m = re.fullmatch(r"icons/([a-z0-9-]+)\.svg", rel)
    if m:
        return icons.svg(root, m.group(1), 20)
    f = Path(root) / layout.RESOURCES_DIR / rel
    kind = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp", ".svg": "svg+xml"}.get(f.suffix.lower())
    if not kind or not f.is_file() or f.stat().st_size > 400_000:
        return ""
    return f"<img alt='' src='data:image/{kind};base64,{base64.b64encode(f.read_bytes()).decode()}'>"


def _first_reached(wiki) -> dict:
    """{rule index: {body, title}} of the first entry each image rule put a picture on (the build's declared read)."""
    try:
        nodes = json.loads((Path(wiki.root) / layout.READS["declared"]).read_text(encoding="utf-8")).get("nodes") or {}
    except (OSError, ValueError):
        return {}
    body_of = {m: b for b in wiki.listed for m in wiki.pages[b].get("members") or ()}
    out: dict = {}
    for nid, n in nodes.items():
        b = body_of.get("self/" + nid) or body_of.get(nid)
        if not b:
            continue
        for k in ("thumbs", "portraits", "logos"):
            for x in n.get(k) or ():
                out.setdefault(x["rule"], {"body": b, "title": wiki.title(b)})
    return out


def _atlas(root) -> dict:
    """The Atlas's classes from the active style (geo/atlasstyle.py: the installed package's, else the built-in one), by what they
    draw: points (an icon each: the aspect roles, and with a package its geo tools and place types), lines and areas (a colour per
    mode, a width per zoom). `land` is the colour a swatch sits on."""
    st = atlasstyle.load(root)
    land = atlasstyle.for_map(root)["areas"]["land"]
    if st["points"]:
        points = [{"id": k, "label": d["label"], "group": d["group"], "icon": d["icon"], "svg": icons.svg(root, d["icon"], 20),
                   "colour": st["groups"][d["group"]], "for": " ".join(f"{w} {d[w]}" for w in ("role", "kind") if d.get(w)) or d["osm"],
                   **({"osm": d["osm"]} if d.get("osm") else {})} for k, d in st["points"].items()]
    else:
        try:
            conf = gconf.load(root)
        except (ValueError, OSError, SystemExit):
            conf = {"roles": {}}
        roles = dict.fromkeys([*aspects.ICONS, *conf.get("roles", {})])
        points = [{"id": "role." + r, "label": (conf["roles"].get(r) or {}).get("label") or r.title(), "group": "", "icon": aspects.icon(conf, r),
                   "svg": icons.svg(root, aspects.icon(conf, r), 20), "for": f"role {r}", "set": bool((conf["roles"].get(r) or {}).get("icon"))}
                  for r in roles if r != "label"]

    def paints(d):
        fl = [d["flavour"]] if isinstance(d.get("flavour"), str) else d.get("flavour") or []
        return [*(["Atlas " + d["atlas"]] if d.get("atlas") else []), *["Streets " + k for k in fl]]
    lines = [{"id": k, **{x: d[x] for x in ("label", "light", "dark", "width", "dash", "opacity", "casing") if x in d}, "paints": paints(d)}
             for k, d in st["lines"].items()]
    areas = [{"id": k, **{x: d[x] for x in ("label", "light", "dark") if x in d}, "paints": paints(d)} for k, d in st["areas"].items()]
    return {"source": st["source"], "land": land, "points": points, "lines": lines, "areas": areas}


def _families(wiki) -> dict:
    """The display rules with no editor here, read from where each is defined: the rarity scale and its marks (rarity/layer.py,
    look/rarity.py), each archetype's colour, icon and rarity (shape/archetypes.py), the Atlas aspect icons (geo/aspects.py with
    the archive's geo.yaml roles)."""
    root = wiki.root
    held = Counter(f for b in wiki.listed for f in rarity.facet(wiki, b))
    gem = rarity.gems(wiki, 18)
    scale = [{"level": i, "name": nm, "tone": tone, "mark": gem[nm], "n": held.get(nm, 0)} for i, (nm, tone) in enumerate(layer.SCALE, 1)]
    scale.append({"level": 0, "name": rarity.UNRATED, "tone": "", "mark": "", "n": held.get(rarity.UNRATED, 0)})
    try:
        defs = archetypes.definitions(root)
    except ValueError:
        defs = {}
    arch = [{"id": a, "label": d["label"], "icon": icons.svg(root, d["icon"], 20), "colour": d["colour"], "schema": d["schema"],
             "aspect": d["aspect"] or "seat", "rarity": d["rarity"], "reason": d["rarity_reason"]} for a, d in defs.items()]
    atlas = _atlas(root)
    rows, positions = layer.read(root), []                   # the Position rows of .hydra/rarity.yaml: the rules that set a level, with their reason
    for b, p in wiki.pages.items():
        try:
            if not hschema.is_a(p.get("schema") or "", "Position"):
                continue
        except Exception:
            continue
        r = next((rows[k] for k in rarityof.keys(p) if k in rows and rows[k].get("level") in layer.LEVELS), None)
        if r:
            positions.append({"level": r["level"], "name": p.get("title") or b, "reason": r.get("reason") or "", "by": r.get("by") or ""})
    positions.sort(key=lambda x: x["name"].casefold())
    return {"rarity": scale, "archetypeMarks": arch, "atlas": atlas, "rarityPositions": positions}


def model(wiki) -> dict:
    root = wiki.root
    lib = library(root)
    listed = [wiki.pages[b] for b in wiki.listed]
    kinds = Counter(p["schema"] for p in listed)
    file = lambda t: icons.FILE.get(t, t) if t else ""       # a token's file name (landmark is public-body.svg)
    types = [{"key": s, "label": wiki.type_label(s), "n": n, "icon": file(icons.token(s)),
              "set": s in icons.OVERRIDE} for s, n in kinds.most_common()]
    hints = _hints(root)
    reach = shape_rules.image_reach(root) or {}
    first = _first_reached(wiki)
    rules = [{"i": i, "match": h.get("match") or {}, "set": h.get("set") or {}, "n": reach.get(i, 0),
              "to": first.get(i),
              "img": next((_preview(root, v) for k, v in (h.get("set") or {}).items() if k in ("thumb", "portrait", "logo")), "")
                     or (icons.svg(root, shape_rules.rule_set(h)["badges"][0], 20) if shape_rules.rule_set(h).get("badges") else "")}
             for i, h in enumerate(hints)]
    by_pos = {}
    for r in rules:
        p = r["match"].get("position") if len(r["match"]) == 1 else None
        if p and ("thumb" in r["set"] or "badges" in r["set"]):
            by_pos.setdefault(p, r)
    positions = []
    try:
        ir = json.loads((Path(root) / layout.READS["declared"]).read_text(encoding="utf-8"))
        held = Counter(n.get("position") for n in (ir.get("nodes") or {}).values() if n.get("position"))

        def walk(es, depth=0):
            for e in es:
                if not e.get("dup"):
                    r = by_pos.get(e["name"])
                    positions.append({"key": e["name"], "depth": depth, "n": held.get(e["name"], 0), "outside": e["outside"],
                                      "img": r["img"] if r else "", "rule": r["i"] if r else None})
                    walk(e["children"], depth + 1)
        walk(tree.position_tree(ir))
    except (OSError, ValueError):
        pass
    fields = {}
    for p in listed:
        for box in p.get("infobox") or ():
            fields.setdefault(box["prop"], box.get("label") or box["prop"])
    try:
        arch = [{"id": a, "label": d.get("label") or a} for a, d in archetypes.definitions(root).items()]
    except ValueError:
        arch = []
    out = {"library": lib, "types": types, "badges": [{**x, "icon": file(x["icon"])} for x in manage.badge_report(wiki)],
           "methods": [{"id": k, "label": v} for k, v in badges.METHODS.items()], "groups": list(badges.GROUPS),
           "fields": [{"prop": k, "label": v} for k, v in sorted(fields.items(), key=lambda kv: kv[1].lower())], "archetypes": arch,
           "positions": positions, "rules": rules, **_families(wiki)}
    from hydra.wiki.look import symrules  # lazy: cycle (symrules reads this module's library and icon helpers)
    return {**out, "panes": symrules.panes(wiki, out), "decl": symrules.declared()}


UPLOAD_PREFIX = {"types": "type", "hints": "position", "positions": "position", "badges": "badge", "archetypes": "archetype", "atlas-points": "point"}
MAX_SVG, MAX_PNG = 100_000, 200_000
SAFE_TAGS = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon", "defs", "lineargradient", "radialgradient",
             "stop", "clippath", "mask", "title", "desc", "use", "image", "symbol"}
SAFE_URL = re.compile(r"^#[\w.-]+$")
SAFE_DATA = re.compile(r"^data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$")


def sanitise_svg(text: str) -> str:
    """An SVG with nothing active in it: drawing elements only (no script, style, foreignObject or animation), no `on*`
    attributes, no reference that leaves the file (a `#id` or an embedded image only). Raises ValueError for anything
    that is not a plain SVG."""
    import xml.etree.ElementTree as ET
    if re.search(r"<!(?:DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("that SVG declares entities, which an icon cannot")
    try:
        tree_ = ET.fromstring(text.strip().encode("utf-8"))
    except ET.ParseError:
        raise ValueError("that file is not a readable SVG")
    local = lambda s: s.rsplit("}", 1)[-1]
    if local(tree_.tag) != "svg":
        raise ValueError("that file is not an SVG")

    def clean(el):
        for ch in list(el):
            if not isinstance(ch.tag, str) or local(ch.tag).lower() not in SAFE_TAGS:
                el.remove(ch)
                continue
            clean(ch)
        keep = {}
        for k, v in el.attrib.items():
            name = local(k).lower()
            if name.startswith("on"):
                continue
            if name == "href":
                if not (SAFE_URL.match(v) or (local(el.tag).lower() == "image" and SAFE_DATA.match(v))):
                    continue
                k = "href"
            elif re.search(r"url\s*\(\s*(?!['\"]?#)|javascript:|@import|expression\s*\(", v, re.I):
                continue
            elif name == "style" and "url(" in v.lower():
                continue
            keep[k] = v
        el.attrib.clear()
        el.attrib.update(keep)
        if el.text and local(el.tag).lower() not in ("title", "desc"):
            el.text = None
        el.tail = None
    clean(tree_)
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    if "viewBox" not in tree_.attrib:
        w, h = (re.match(r"[\d.]+", tree_.get(a, "") or "") for a in ("width", "height"))
        tree_.set("viewBox", f"0 0 {w.group() if w else 24} {h.group() if h else 24}")
    for a in ("width", "height"):
        tree_.set(a, "24")
    if "}" not in tree_.tag:
        tree_.set("xmlns", "http://www.w3.org/2000/svg")
    return ET.tostring(tree_, encoding="unicode")


def _png_as_svg(data: bytes) -> str:
    import struct
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("that file is not a PNG")
    w, h = struct.unpack(">II", data[16:24])
    if not (0 < w <= 2048 and 0 < h <= 2048):
        raise ValueError("a PNG icon is at most 2048 pixels each way")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" data-colour="full" width="24" height="24" viewBox="0 0 {w} {h}">'
            f'<image href="data:image/png;base64,{base64.b64encode(data).decode()}" width="{w}" height="{h}"/></svg>')


def upload(root, kind: str, key: str, filename: str, data: bytes) -> str:
    """Keep a dropped .svg / .png as the archive's own icon (resources/icons/custom-<kind>-<key>.svg: a PNG is wrapped in an
    SVG, an SVG is sanitised first); returns the icon name, which the caller then sets like any library icon."""
    if kind not in UPLOAD_PREFIX or not isinstance(key, str) or not key.strip():
        raise ValueError("say which entry the icon is for")
    ext = Path(str(filename or "")).suffix.lower()
    if ext == ".svg":
        if len(data) > MAX_SVG:
            raise ValueError("an SVG icon is at most 100 KB")
        try:
            body = sanitise_svg(data.decode("utf-8"))
        except UnicodeDecodeError:
            raise ValueError("that file is not a readable SVG")
    elif ext == ".png":
        if len(data) > MAX_PNG:
            raise ValueError("a PNG icon is at most 200 KB")
        body = _png_as_svg(data)
    else:
        raise ValueError("drop an .svg or .png file")
    slug = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-") or "icon"
    token = f"custom-{UPLOAD_PREFIX[kind]}-{slug}"[:60].rstrip("-")
    dest = Path(root) / layout.RESOURCES_DIR / "icons"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"{token}.svg").write_text(body + "\n", encoding="utf-8")
    icons._cache.clear()
    return token


def render(wiki, L) -> str:
    data = json.dumps(model(wiki), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return ("<h1>Symbology</h1><div class=sym id=sym></div>"
            f"<script type=application/json id=sym-data>{data}</script>"
            f"<script>window.SYM_LIVE={json.dumps(not L.static)}</script>{assets.tag('rulectl.js')}{assets.tag('symbology.js')}")
