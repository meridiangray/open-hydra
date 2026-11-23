"""symbology.py — the Symbology page: every icon, badge, image rule and link colour the archive draws with, in one
place, each with what it reaches, and the empty ones ready to fill.

    Entry types   each type's icon (wiki.yaml `icons:` over the built-in set) and how many entries it marks
    Badges        each derived badge (badges.py) as a sentence: role, service and industry rules, each with its icon and
                  the pages it reaches; the editor writes .hydra/rules/badges.yaml (wiki.yaml `badge_rules:` still wins)
    Positions     the rank ladder, and the icon a hints.yaml rule gives each position
    Links         each relationship type, its colour in the Radial and the filters (wiki.yaml `link_colours:`), and
                  what the Timeline draws for one with a start and no end (wiki.yaml `timeline_marks:`: a start mark,
                  a bar fading out, or a bar running to today; timelineview.py)
    Image rules   every hints.yaml rule: what it matches, what it sets, how many entries it reached
    Library       the icons there are to choose from: the archive's own (.hydra/resources/icons/), then hydra's; the picker
                  also searches this machine's icon library (iconlib.py: Tabler, game-icons.net) by name, `tabler:home`,
                  `game:spell-book`, and a chosen one is copied into the archive's resources/icons/ as one file

model(wiki) -> the page's data; set_(root, kind, key, value) writes one choice (the live wiki's POST
/symbology/set), then the archive and its pages are rebuilt. assets/symbology.js draws the page.
"""
from __future__ import annotations

import base64
import json
import re
from collections import Counter
from pathlib import Path

import yaml

from hydra import layout, resources
from hydra.wiki import assets, badges, icons

TOKEN = re.compile(r"[a-z0-9-]+")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
KINDS = ("type-icon", "badge-icon", "badge-rule", "position-icon", "link-colour", "link-mark")
RULE_KEYS = ("label", "group", "icon", "tip", "when", "except")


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
    """The picker's search of this machine's icon library: [{name, svg, by}] ([] before `python -m hydra.iconlib fetch`)."""
    from hydra import iconlib
    return [{"name": n, "svg": icons.svg(None, n, 20), "by": iconlib.author(n)} for n in iconlib.search(q, limit)]


def _adopt(root, value: str) -> str:
    """A library name (`game:spell-book`) becomes a file in the archive's own icons (`game-spell-book`); anything else is as given."""
    if ":" in (value or ""):
        from hydra import iconlib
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


def model(wiki) -> dict:
    from hydra import tree
    from hydra.shape import rules as shape_rules
    from hydra.wiki import manage
    root = wiki.root
    lib = library(root)
    listed = [wiki.pages[b] for b in wiki.listed]
    kinds = Counter(p["schema"] for p in listed)
    file = lambda t: icons.FILE.get(t, t) if t else ""       # a token's file name (landmark is public-body.svg)
    types = [{"key": s, "label": wiki.type_label(s), "n": n, "icon": file(icons.token(s)),
              "set": s in icons.OVERRIDE} for s, n in kinds.most_common()]
    links = Counter(r["edge"] for p in listed for r in p["relations"] if r.get("side") == "source")
    given = wiki.conf.get("link_colours") or {}
    marks = wiki.conf.get("timeline_marks") or {}
    from hydra.wiki import timelineview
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
    from hydra import archetypes
    try:
        arch = [{"id": a, "label": d.get("label") or a} for a, d in archetypes.definitions(root).items()]
    except ValueError:
        arch = []
    return {"library": lib, "types": types, "badges": [{**x, "icon": file(x["icon"])} for x in manage.badge_report(wiki)],
            "methods": [{"id": k, "label": v} for k, v in badges.METHODS.items()], "groups": list(badges.GROUPS),
            "fields": [{"prop": k, "label": v} for k, v in sorted(fields.items(), key=lambda kv: kv[1].lower())], "archetypes": arch,
            "links": [{"key": t, "n": n, "colour": given.get(t) or "", "mark": "" if t in timelineview.NEVER else timelineview.mark(wiki, t), "markSet": t in marks}
                      for t, n in sorted(links.items())],
            "marks": list(timelineview.NO_END),
            "linkTypes": sorted({r["edge"] for p in wiki.pages.values() for r in p["relations"]}),
            "positions": positions, "rules": rules}


def set_(root, kind: str, key: str, value: str, who: str | None = None) -> str:
    """Write one choice; returns what was written. ValueError (or SystemExit from the rules check) when it cannot be.
    `who` is the history snapshot's author (hydra-mcp passes its agent)."""
    from hydra import history
    from hydra.universe import build as ubuild
    from hydra.wiki import manage
    root = Path(root)
    if kind not in KINDS or not isinstance(key, str) or not key or not isinstance(value, str):
        raise ValueError("say what to set: kind, key and value")
    if kind in ("type-icon", "badge-icon", "position-icon"):
        value = _adopt(root, value)
    if kind in ("badge-rule", "badge-icon"):
        said = set_badge(root, kind, key, value)
        history.auto(root, f"wiki symbology: {said}", who=who)
        return said
    if kind == "link-colour":
        if value and not COLOUR.fullmatch(value):
            raise ValueError("a colour is written #rrggbb")
    elif kind == "link-mark":
        from hydra.wiki import timelineview
        if value and value not in timelineview.NO_END:
            raise ValueError(f"a link with no end date draws one of: {', '.join(timelineview.NO_END)}")
    elif value and value not in library(root):
        raise ValueError(f"no icon '{value}' in the library")
    said = ""
    if kind == "position-icon":
        from hydra.cli import hints
        if not value:
            raise ValueError("a position's icon is a rule in hints.yaml: remove it there")
        own = root / layout.RESOURCES_DIR / "icons" / f"{value}.svg"
        src = own if own.is_file() else resources.TEMPLATE / layout.RESOURCES_DIR / "icons" / f"{value}.svg"
        hints.set_rule(root, "thumb", src, {"position": key}, no_build=False, say=lambda *_: None)
        said = f"hints.yaml: position {key} → icons/{value}.svg"
    else:
        doc, text = manage.read(root)
        field = {"type-icon": "icons", "link-colour": "link_colours", "link-mark": "timeline_marks"}[kind]
        table = doc.get(field) if isinstance(doc.get(field), dict) else {}
        table = {**table, key: value} if value else {k: v for k, v in table.items() if k != key}
        doc = {**doc, field: table} if table else {k: v for k, v in doc.items() if k != field}
        manage.write(root, doc, text, force=False)       # a wiki.yaml with comments is never rewritten
        said = f"wiki.yaml {field}: {key} → {value or '(default)'}"
    ubuild.build(root)
    history.auto(root, f"wiki symbology: {said}", who=who)
    return said


def set_badge(root, kind: str, key: str, value: str) -> str:
    """Write one badge rule (kind badge-rule: `value` is the rule as JSON, "" removes the archive's rule) or just its
    icon (badge-icon) into .hydra/rules/badges.yaml. The rule is checked as the wiki will read it."""
    from hydra.wiki import manage
    if not badges.KEY_RE.fullmatch(key):
        raise ValueError("a badge key is lowercase letters, digits, - and _")
    doc, _ = manage.read(root)
    if isinstance(doc.get("badge_rules"), dict) and key in doc["badge_rules"]:
        raise ValueError(f"wiki.yaml badge_rules also sets '{key}' and wins over this file: change it there")
    mine = dict(badges.archive_rules(root))
    if kind == "badge-icon":
        rule = dict(mine.get(key) or {})
        rule = {**rule, "icon": value} if value else {k: v for k, v in rule.items() if k != "icon"}
        mine = {**mine, key: rule} if rule else {k: v for k, v in mine.items() if k != key}
        said = f"badges.yaml: {key} icon → {value or '(default)'}"
    elif not value:
        mine.pop(key, None)
        said = f"badges.yaml: {key} → (default)"
    else:
        try:
            spec = json.loads(value)
        except ValueError:
            raise ValueError("a badge rule is sent as JSON")
        if not isinstance(spec, dict) or (bad := set(spec) - set(RULE_KEYS)):
            raise ValueError(f"a badge rule has {', '.join(RULE_KEYS)}" + (f"; not {sorted(bad)}" if isinstance(spec, dict) else ""))
        spec = {k: v for k, v in spec.items() if v not in ("", None, [])}
        if ":" in spec.get("icon", ""):
            spec["icon"] = _adopt(root, spec["icon"])
        if spec.get("icon") and spec["icon"] not in library(root):
            raise ValueError(f"no icon '{spec['icon']}' in the library")
        if key not in badges.DEFAULTS and key not in mine and not spec.get("label"):
            raise ValueError("name the badge (its label)")
        mine = {**mine, key: spec}
        try:
            rs = badges.RuleSet(None, True, mine)
            from hydra import archetypes
            known = archetypes.definitions(root)
            for c in rs.rules[key]["when"] + rs.rules[key]["except"]:
                if "archetype" in c and c["archetype"] not in known:
                    raise ValueError(f"no archetype '{c['archetype']}'")
        except ValueError as e:
            raise ValueError(str(e).removeprefix(".hydra/rules/badges.yaml: "))
        said = f"badges.yaml: {key} → {badges.describe(rs.rules[key])}"
    f = root / layout.BADGES
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump(mine, sort_keys=False, allow_unicode=True, default_flow_style=None, width=120), encoding="utf-8")
    return said


def render(wiki, L) -> str:
    data = json.dumps(model(wiki), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return ("<h1>Symbology</h1><div class=sym id=sym></div>"
            f"<script type=application/json id=sym-data>{data}</script>"
            f"<script>window.SYM_LIVE={json.dumps(not L.static)}</script>{assets.tag('symbology.js')}")
