"""bazaar.py — the Bazaar: a store of static resources (themes, icon sets, symbology, archetypes, reference
layers, geographic contexts) from the registries in this machine's settings (`registries: [...]` in desktop.json). One widget per package,
shelved by kind, with art drawn from what the package provides (see `build_art`), and a detail sheet. Installs are per
archive: Get puts the bytes in the machine's store (fetched once) and a line in THIS archive's lock; Remove deletes that
line only (`hydra-ctl package prune` clears the store). With no archive open the page only browses. POST /bazaar/...;
assets/bazaar.js draws the page. Packages come from hydra/packages.py; nothing here writes an archive's records."""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from hydra.shape import archetypes as A
from hydra.machine import packages as P
from hydra.machine import userdirs
from hydra.wiki.views import chips
from hydra.wiki.pages import archiveconf as ac
from hydra.wiki.look import assets, icons, themes
from hydra.geo import registerdata
from hydra.universe import backdrop

PROVIDES_ICON = {"geo": "globe", "symbology": "star", "archetypes": "layout-grid", "themes": "palette"}
POSTS = ("/bazaar/preview", "/bazaar/install", "/bazaar/remove", "/bazaar/registry", "/bazaar/cover", "/bazaar/cover-reset")
COVER_POST = 1024 * 1024                  # the largest body POST /bazaar/cover takes (a cropped image as a data URL)
CATEGORY_LABEL = {"theme": "Themes", "icons": "Icon sets", "symbology": "Symbology",
                  "archetypes": "Archetypes", "reference-layers": "Reference layers", "geographic-context": "Geographic contexts"}
# the Bazaar's rows, top to bottom (the labels are packages.SHELF_LABEL, defined once): a package sits on each row its manifest's `shelves` names
# (see `lanes`); the second set groups by subject (packages.SUBJECT_LABEL, see `subjects`)
LANE_LABEL = P.SHELF_LABEL
ART_VERSION = 7
FULL_ART_BUDGET = 1_500_000      # characters of full-colour icon files one package's preview carries
MAP_KEYS = ("background", "earth", "water", "boundaries")
MAX_IMAGE = 600 * 1024
SVG_TAGS = {"svg", "path", "circle", "rect", "line", "polyline", "polygon", "ellipse", "g"}
SVG_ATTRS = {"viewBox", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "y1", "x2", "y2", "width", "height", "points",
             "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "transform", "fill-rule", "opacity"}
# the variables a theme's mock page and swatches are drawn from
THEME_KEYS = ("bg", "ink", "muted", "line", "soft", "panel", "head", "headink", "link", "accent", "accent2", "chip", "tint",
              "red", "serif", "sans", "radius")


def category(doc: dict) -> str:
    """The manifest's category, else the one its `provides` says."""
    if doc.get("category") in P.CATEGORIES:
        return doc["category"]
    pr = doc.get("provides") or {}
    if isinstance(pr, list):                                     # an index row: the provided kinds
        pr = {k: True for k in pr}
    if "themes" in pr:
        return "theme"
    if "geo" in pr:
        return "reference-layers"
    if "archetypes" in pr and "symbology" not in pr:
        return "archetypes"
    sy = pr.get("symbology")
    if isinstance(sy, dict) and set(sy) == {"icons"}:
        return "icons"
    return "symbology"


def lanes(cat: str, tags: list, shelves=None) -> list[str]:
    """The rows a package is shelved on: the shelves its manifest names; for a package that names none, its category,
    moved by its tags (insignia; icons on a symbology package)."""
    got = [s for s in (shelves or []) if s in LANE_LABEL]
    if got:
        return got
    if "insignia" in tags:
        return ["insignia"]
    if cat == "symbology" and "icons" in tags:
        return ["icons"]
    return [cat]


def subjects(tags: list) -> list[str]:
    """The subject rows a package lands on, by its tags."""
    low = {str(t).lower() for t in tags}
    return [k for k, ts in P.SUBJECT_TAGS.items() if low & set(ts)]


# ---- art: what a card and the drawer draw ------------------------------------------------------------------
def clean_svg(text: str) -> str:
    """An icon's drawing reduced to shapes and plain attributes (no script, style, links or foreign content)."""
    if icons.is_full(text):                 # a full-colour icon (an insignia) is an image of the file, as the pages draw it
        return icons.full_img(text, 24)
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return ""
    ET.register_namespace("", "http://www.w3.org/2000/svg")

    def walk(e) -> bool:
        tag = e.tag.rsplit("}", 1)[-1]
        if tag not in SVG_TAGS:
            return False
        e.tag = tag
        for k in list(e.attrib):
            if k not in SVG_ATTRS or re.search(r"url\(|javascript|<", e.attrib[k], re.I):
                del e.attrib[k]
        e.text = e.tail = None
        for c in list(e):
            if not walk(c):
                e.remove(c)
        return True
    if not walk(root) or root.tag != "svg":
        return ""
    root.set("viewBox", root.get("viewBox") or "0 0 24 24")
    for k in ("width", "height"):
        root.attrib.pop(k, None)
    root.set("class", "ico")
    root.set("aria-hidden", "true")
    return ET.tostring(root, encoding="unicode").replace(' xmlns="http://www.w3.org/2000/svg"', "")


def _resolve(pal: dict) -> dict:
    def val(k, d=0):
        v = str(pal.get(k) or "")
        m = re.fullmatch(r"var\(--([a-z0-9-]+)\)", v)
        return val(m.group(1).replace("-", "_"), d + 1) if m and d < 6 else v
    return {k: val(k) for k in pal}


def theme_art(text: str, stem: str) -> dict:
    """A theme file as the palettes its mock page is drawn from (light, and dark when it has one), resolved."""
    doc = yaml.safe_load(text) or {}
    if not isinstance(doc, dict):
        raise themes.ThemeError(f"{stem}: a theme is a mapping")
    base = str(doc.get("base") or "dune")
    if base not in themes.THEMES:
        base = "dune"
    shared = {themes.FONT_KEYS[k]: str(v) for k, v in (doc.get("fonts") or {}).items() if k in themes.FONT_KEYS and v}
    if doc.get("radius"):
        shared["radius"] = str(doc["radius"])
    light = {**themes.THEMES[base], **shared, **themes._palette(doc.get("light") or {}, stem)}
    dark = ({**light, **themes.DARK.get(base, {}), **shared, **themes._palette(doc.get("dark") or {}, stem)}
            if base in themes.DARK or doc.get("dark") else None)
    pick = lambda pal: {k: v for k, v in _resolve(pal).items() if k in THEME_KEYS}
    out = {"name": stem, "label": str(doc.get("label") or stem), "base": base, "light": pick(light),
           "dark": pick(dark) if dark else None}
    mp = doc.get("map")
    if isinstance(mp, dict):
        got = {m: {k: str(v) for k, v in (mp[m] or {}).items() if k in MAP_KEYS and re.fullmatch(r"#[0-9a-fA-F]{3,8}", str(v))}
               for m in ("light", "dark") if isinstance(mp.get(m), dict)}
        got = {m: v for m, v in got.items() if v}
        if got:
            out["map"] = got
    return out


def outline(data: bytes) -> str:
    """A simplified world outline as one SVG path in a 360 x 150 box: equirectangular, outer rings only, small
    islands dropped, vertices thinned to about half a degree."""
    doc = json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)
    out = []
    for f in doc.get("features", []):
        g = f.get("geometry") or {}
        polys = (g.get("coordinates", []) if g.get("type") == "MultiPolygon"
                 else [g.get("coordinates", [])] if g.get("type") == "Polygon" else [])
        for poly in polys:
            ring = poly[0] if poly else []
            if len(ring) < 4:
                continue
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            if max(max(xs) - min(xs), max(ys) - min(ys)) < 1.2:
                continue
            pts, last = [], None
            for p in ring:
                if last is None or abs(p[0] - last[0]) + abs(p[1] - last[1]) >= 0.7:
                    pts.append(p)
                    last = p
            if len(pts) < 3:
                continue
            q = [(round(p[0] + 180, 1), round(min(max(84 - p[1], 0), 150), 1)) for p in pts]
            out.append("M" + "L".join(f"{x:g} {y:g}" for x, y in q) + "Z")
    return "".join(out)


def fit_outline(layers: list[bytes], w: float = 360, h: float = 150, pad: float = 14) -> list[str]:
    """The shapes of one or more layers as SVG paths (one per layer) fitted to a w x h box: equirectangular, widened by
    cos(latitude), every ring kept, vertices thinned to a pixel. What a geographic-context card draws its region from."""
    docs = [json.loads(gzip.decompress(b) if b[:2] == bytes((31, 139)) else b) for b in layers]
    rings = [[[r for r in poly] for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]])]
             for d in docs for g in [f.get("geometry") or {} for f in d.get("features", [])] if g.get("type") in ("Polygon", "MultiPolygon")]
    pts = [p for layer in rings for poly in layer for ring in poly for p in ring]
    if not pts:
        return []
    lon0, lon1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lat0, lat1 = min(p[1] for p in pts), max(p[1] for p in pts)
    from math import cos, radians
    kx = cos(radians((lat0 + lat1) / 2))
    k = min((w - 2 * pad) / max((lon1 - lon0) * kx, 1e-6), (h - 2 * pad) / max(lat1 - lat0, 1e-6))
    ox, oy = (w - (lon1 - lon0) * kx * k) / 2, (h - (lat1 - lat0) * k) / 2
    out = []
    for d in docs:
        path = []
        for f in d.get("features", []):
            g = f.get("geometry") or {}
            polys = g.get("coordinates", []) if g.get("type") == "MultiPolygon" else [g.get("coordinates", [])] if g.get("type") == "Polygon" else []
            for poly in polys:
                for ring in poly:
                    q, last = [], None
                    for x, y in ring:
                        pt = (round(ox + (x - lon0) * kx * k, 1), round(oy + (lat1 - y) * k, 1))
                        if last is None or abs(pt[0] - last[0]) + abs(pt[1] - last[1]) >= 1:
                            q.append(pt)
                            last = pt
                    if len(q) >= 3:
                        path.append("M" + "L".join(f"{x:g} {y:g}" for x, y in q) + "Z")
        out.append("".join(path))
    return out


def _fields(signs: list) -> list[str]:
    """The first two field names an archetype's signs read (`prop`, then `key`, then the link type)."""
    names = [str(s[k]) for k in ("prop", "key") for s in signs if k in s and isinstance(s.get(k), str)]
    names += [str(s["link"] if isinstance(s["link"], str) else s["link"][0]) for s in signs if s.get("link")]
    return list(dict.fromkeys(names))[:2]


def _data_url(name: str, data: bytes) -> str:
    ext = name.rsplit(".", 1)[-1].lower()
    mime = {"svg": "image/svg+xml", "jpg": "image/jpeg"}.get(ext, "image/" + ext)
    return f"data:{mime};base64," + base64.b64encode(data).decode()


# ---- the person's own cover for a package: per machine, never inside the package ----------------------------
def cover_dir(name: str) -> Path:
    owner, pkg = name.split("/")
    return userdirs.config_dir() / "bazaar" / "covers" / owner


def cover_file(name: str) -> Path | None:
    if not P.NAME.fullmatch(name):
        return None
    d = cover_dir(name)
    return next((f for f in sorted(d.glob(name.split("/")[1] + ".*")) if f.is_file()), None) if d.is_dir() else None


def cover_url(name: str) -> str:
    f = cover_file(name)
    try:
        return _data_url(f.name, f.read_bytes()) if f else ""
    except OSError:
        return ""


def set_cover(name: str, data: bytes) -> None:
    try:
        ext = ac.check_image(data)
    except ac.Refused as exc:
        raise P.PackageError(str(exc)) from None
    if len(data) > MAX_IMAGE:
        raise P.PackageError(f"the cover is over {MAX_IMAGE // 1024} KB")
    reset_cover(name)
    d = cover_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name.split('/')[1]}.{ext}").write_bytes(data)


def reset_cover(name: str) -> None:
    for f in (cover_dir(name).glob(name.split("/")[1] + ".*") if cover_dir(name).is_dir() else []):
        f.unlink(missing_ok=True)


def build_art(doc: dict, files: dict[str, bytes]) -> dict:
    """What a package looks like, from its manifest and files: its own preview image, else the particulars a
    generated preview draws (theme palettes, icons, archetype chips, a world outline), plus its files."""
    pr = doc["provides"]
    out: dict = {"v": ART_VERSION, "files": sorted([n, len(b)] for n, b in files.items())}
    img = doc.get("preview")
    if img and img in files and len(files[img]) <= MAX_IMAGE:
        out["image"] = _data_url(img, files[img])
    cd = doc.get("card") or {}
    card: dict = {}
    if cd.get("cover") in files and len(files[cd["cover"]]) <= MAX_IMAGE:
        card["cover"] = _data_url(cd["cover"], files[cd["cover"]])
    for k in ("accent", "tagline"):
        if cd.get(k):
            card[k] = cd[k]
    if card:
        out["card"] = card
    ths = []
    for t in pr.get("themes", []):
        try:
            ths.append(theme_art(files[t].decode("utf-8-sig"), t.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()))
        except Exception:                                         # a theme file that will not read draws no mock
            continue
    if ths:
        out["themes"] = ths
        mp = next((t["map"] for t in ths if t.get("map")), None)
        if mp:
            out["map"] = mp
    sy = pr.get("symbology") or {}
    if sy.get("icons"):
        pre = sy["icons"].rstrip("/") + "/"
        out["icons"], left = [], FULL_ART_BUDGET
        for n, b in sorted(files.items()):
            if n.startswith(pre) and n.endswith(".svg") and "/" not in n[len(pre):]:
                art = clean_svg(b.decode("utf-8", "replace"))
                if art.startswith("<img"):                  # a full-colour icon is its whole file: the preview draws as many as fit
                    art, left = (art, left - len(art)) if len(art) <= left else ("", left)
                out["icons"].append({"name": n[len(pre):-4], "svg": art, "sha": hashlib.sha256(b).hexdigest()})
    rules = []
    for k in ("badges", "hints"):
        if sy.get(k) in files:
            d = yaml.safe_load(files[sy[k]].decode("utf-8")) or {}
            for r in (d.get("hints") if isinstance(d, dict) else d) or []:
                m, s = (r.get("match") or {}), (r.get("set") or {})
                what = m.get("schema") or ", ".join(f"{a} {b}" for a, b in m.items()) or "any entry"
                b = s.get("badges") or s.get("badge")      # the hint engine reads `badges` (a list); an old `badge` still previews
                b = b[0] if isinstance(b, list) and len(b) == 1 else ", ".join(map(str, b)) if isinstance(b, list) else b
                rules.append({"on": str(what), "badge": str(b or ", ".join(map(str, s.values())))})
    if rules:
        out["rules"] = rules
    if pr.get("archetypes") in files:
        d = yaml.safe_load(files[pr["archetypes"]].decode("utf-8")) or {}
        rows = []
        for aid, spec in d.items():
            try:
                c = A._check(aid, spec, pr["archetypes"])
            except A.ArchetypeError:
                continue
            rows.append({"id": aid, "label": c["label"], "icon": c["icon"], "colour": c["colour"], "schema": c["schema"],
                         "geometry": c["geometry"], "fields": _fields(c["signs"]), "sig": _sig(c)})
        out["archetypes"] = rows
    if pr.get("geo"):
        out["geo"] = [{"layer": g["layer"], "file": g["file"], "critical": bool(g.get("critical")),
                       "kb": round(len(files.get(g["file"], b"")) / 1024)} for g in pr["geo"]]
        mine = [g for g in pr["geo"] if g["layer"] not in registerdata.LAYERS and g["file"] in files]
        if mine:                                          # a context: its own region, one path per layer (coarsest first)
            try:
                out["region"] = fit_outline([files[g["file"]] for g in mine])
            except (ValueError, KeyError, TypeError):
                pass
        for g in sorted([] if mine else pr["geo"], key=lambda g: g["layer"] != "adm0"):
            try:
                d = outline(files[g["file"]])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if d:
                out["outline"] = d
                break
    return out


def _sig(d: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in d.items() if k != "from"}, sort_keys=True, default=str).encode()).hexdigest()


_mem: dict = {}


def art(row: dict) -> dict:
    """The art for a registry row, drawn once per package (its manifest hash) and cached on disk beside the settings."""
    sha = str(row.get("sha256") or "")
    if sha in _mem:
        return _mem[sha]
    f = userdirs.config_dir() / "cache" / "bazaar" / f"{sha[:24]}.json" if re.fullmatch(r"[0-9a-f]{64}", sha) else None
    try:
        got = json.loads(f.read_text(encoding="utf-8")) if f else None
        if got and got.get("v") == ART_VERSION:
            _mem[sha] = got
            return got
    except (OSError, ValueError):
        pass
    try:
        doc, _text, files = P.read_zip(P.fetch_bytes(row["url"]))
        got = build_art(doc, files)
    except (P.PackageError, OSError, ValueError, KeyError):
        return {"v": ART_VERSION, "files": []}
    _mem[sha] = got
    if f:
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(got, separators=(",", ":")), encoding="utf-8")
        except OSError:
            pass
    return got


# ---- what a package would change in this archive ----------------------------------------------------------
def changes(root, a: dict) -> list[dict]:
    """[{k: adds|replaces|same, what, items}] against this archive's own icons, archetypes and themes."""
    out = []

    def put(k, what, items):
        if items:
            out.append({"k": k, "what": what, "items": items})
    if a.get("themes"):
        cat = themes.catalog(root)
        kind = lambda t: ("same" if t["name"] in themes.THEMES or (cat.get(t["name"]) or {}).get("shipped")
                          else "replaces" if t["name"] in cat else "adds")
        for k in ("same", "replaces", "adds"):
            put(k, "theme", [t["label"] for t in a["themes"] if kind(t) == k])
    if a.get("icons"):
        have = {}
        for d in backdrop.dirs(root, "icons"):
            for i in a["icons"]:
                f = d / f"{i['name']}.svg"
                if i["name"] not in have and f.is_file():
                    have[i["name"]] = P.sha_file(f)
        kind = lambda i: "adds" if i["name"] not in have else "same" if have[i["name"]] == i["sha"] else "replaces"
        for k in ("adds", "replaces", "same"):
            put(k, "icons", [i["name"] for i in a["icons"] if kind(i) == k])
    if a.get("rules"):
        put("adds", "badge rules", [f"{r['on']} to {r['badge']}" for r in a["rules"]])
    if a.get("archetypes"):
        try:
            defs = A.definitions(root)
        except (A.ArchetypeError, OSError, yaml.YAMLError):
            defs = {}
        kind = lambda r: "adds" if r["id"] not in defs else "same" if _sig(defs[r["id"]]) == r["sig"] else "replaces"
        for k in ("adds", "replaces", "same"):
            put(k, "archetypes", [r["label"] for r in a["archetypes"] if kind(r) == k])
    if a.get("geo"):
        put("adds", "layers", [g["layer"] + (" (critical)" if g["critical"] else "") for g in a["geo"]])
    return out


# ---- the page --------------------------------------------------------------------------------------------
def _card(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: str(r["version"]))
    r = rows[-1]
    a = art(r)
    return {"name": r["name"], "title": r.get("title") or "", "version": str(r["version"]), "summary": r.get("summary") or r.get("description") or "",
            "description": r.get("description") or "", "publisher": r.get("publisher") or r["name"].split("/")[0],
            "tags": r.get("tags") or [], "category": category(r), "lanes": lanes(category(r), r.get("tags") or [], r.get("shelves")), "subjects": subjects(r.get("tags") or []), "licence": r.get("licence") or [],
            "attribution": r.get("attribution") or "", "depends": r.get("depends") or [], "size": r.get("size") or 0,
            "provides": list(r.get("provides") or []), "installed": r["installed"], "update": r["update"], "stored": r.get("stored", False),
            "current": r["current"], "featured": bool(r.get("featured")), "registry": r.get("registry", ""),
            "versions": [{"version": str(x["version"]), "current": x["current"]} for x in reversed(rows)],
            "art": {k: v for k, v in a.items() if k != "v"}, "cover": cover_url(r["name"])}


def _svg(body: str) -> str:
    return ('<svg class=ico width=16 height=16 viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=2 '
            f'stroke-linecap=round stroke-linejoin=round aria-hidden=true>{body}</svg>')


GEAR = ('<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 '
        '.73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 '
        '1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>'
        '<circle cx="12" cy="12" r="3"/>')


def _included(root, c: dict) -> bool:
    """True when Hydra already has everything this package holds, so there is nothing to Get."""
    if c["installed"]:
        return False
    try:
        ch = changes(root, c["art"])
    except Exception:                                  # a card never fails the page
        return False
    return bool(ch) and all(x["k"] == "same" for x in ch)


def model(wiki) -> dict:
    root = wiki.root
    regs = P.registries()
    rows, errors = [], []
    for reg in regs:
        try:
            rows += P.state(root, [reg])
        except (P.PackageError, OSError) as exc:
            errors.append({"registry": reg, "error": str(exc)})
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["name"], []).append(r)
    cards = [_card(v) for v in by.values()]
    for c in cards:
        c["included"] = _included(root, c)
    # an icon set Hydra already holds whole (Lucide) is a background resource: it stays usable, the Bazaar does not list it
    cards = [c for c in cards if not (c["category"] == "icons" and c["included"] and not c["installed"])]
    names = {a["icon"] for c in cards for a in c["art"].get("archetypes", []) if a["icon"]}
    names |= {r["badge"] for c in cards for r in c["art"].get("rules", [])}
    return {"archive": bool(root), "registries": [{"path": r, "name": P.BUILTIN_NAME if r == P.BUILTIN else r, "builtin": r == P.BUILTIN} for r in regs], "packages": cards, "errors": errors,
            "labels": chips.BADGES,
            "ico": {n: icons.svg(root, n, 16) for n in sorted(names)},
            "categories": [{"id": k, "label": v} for k, v in LANE_LABEL.items()],
            "sets": [{"id": "kind", "label": "Kind", "key": "lanes", "lanes": [{"id": k, "label": v} for k, v in LANE_LABEL.items()]},
                     {"id": "subject", "label": "Subject", "key": "subjects", "lanes": [{"id": k, "label": v} for k, v in P.SUBJECT_LABEL.items()]}],
            "icons": {**{k: icons.svg(root, v, 14) for k, v in PROVIDES_ICON.items()},
                      "x": icons.svg(root, "x", 14), "image": icons.svg(root, "image", 14),
                      "search": _svg('<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'),
                      "check": _svg('<path d="M20 6 9 17l-5-5"/>'), "gear": _svg(GEAR)}}


def render(wiki, L) -> str:
    data = json.dumps(model(wiki), ensure_ascii=False, separators=(",", ":"), default=str).replace("</", "<\\/")
    return ("<div class=bz id=bz></div>"
            f"<script type=application/json id=bz-data>{data}</script>"
            f"<script>window.BZ_LIVE={json.dumps(not L.static and bool(wiki.root))}</script>{assets.tag('bazaar.js')}")


def preview(root, action: str, name: str, scope: str = "machine") -> dict:
    """What an action would do, writing nothing."""
    if not root:
        raise P.PackageError("open an archive first: with none open the Bazaar only browses")
    if action == "remove":
        locked = [r for r in P.read_lock(root) if r["name"] == name]
        if not locked:
            raise P.PackageError(f"{name} is not in this archive's lock")
        return {"action": "remove", "name": name, "scope": scope, "versions": [str(r["version"]) for r in locked],
                "removes": [str(Path(root) / P.LOCK)], "keeps": "the store keeps the bytes; `hydra-ctl package prune` clears unused ones"}
    ent = P._from_registries(name)
    doc, _text, files = P.read_zip(P.fetch_bytes(ent["url"]))
    have = [r for r in P.read_lock(root) if r["name"] == name]
    return {"action": "install", "name": name, "scope": scope, "version": doc["version"], "licence": doc["licence"],
            "attribution": doc.get("attribution", ""), "provides": sorted(doc["provides"]), "files": len(files),
            "kb": round(sum(map(len, files.values())) / 1024), "replaces": [str(r["version"]) for r in have],
            "writes": str(P.store(scope, root) / name), "lock": str(Path(root) / P.LOCK),
            "needs": [d for d in doc.get("depends", []) if not P.find(d, root=root)],
            "geo": [g["layer"] for g in doc["provides"].get("geo", [])]}


def act(root, route: str, data: dict) -> dict:
    name, scope = str(data.get("name") or ""), data.get("scope") or "machine"
    if route == "/bazaar/registry":
        regs = P.configured()
        v = str(data.get("registry") or "").strip()
        if data.get("remove"):
            regs = [r for r in regs if r != v]
        elif v and v not in regs:
            P.index(v)                                       # refuse one that holds no index
            regs.append(v)
        P.set_registries(regs)
        return {"ok": True}
    if not P.NAME.fullmatch(name) or scope not in ("machine", "universe"):
        raise P.PackageError("a package is owner/name")
    if route == "/bazaar/cover":                              # per machine: needs no archive
        img = str(data.get("image") or "")
        try:
            set_cover(name, base64.b64decode(img.split(",", 1)[-1], validate=False))
        except ValueError:
            raise P.PackageError("that is not an image") from None
        return {"ok": True}
    if route == "/bazaar/cover-reset":
        reset_cover(name)
        return {"ok": True}
    if not root:
        raise P.PackageError("open an archive first: with none open the Bazaar only browses")
    if route == "/bazaar/preview":
        return preview(root, str(data.get("action")), name, scope)
    if route == "/bazaar/install":
        row = P.install(name, scope, root)
        return {"ok": True, "said": f"Got {name} {row['version']}"}
    n = P.remove(name, scope, root)
    return {"ok": True, "said": f"Removed {name} ({n})"}
