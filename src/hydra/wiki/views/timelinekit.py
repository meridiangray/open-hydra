"""timelinekit.py — Timeline kits: how the Timeline draws each kind of fact, each class of event and each post.

A kit is a YAML file: the archive's own `.hydra/rules/timeline.yaml`, then any installed package's `provides.timeline`
(Bazaar category `timeline`), in lock order; the first that names a thing wins it. Without a kit the Timeline draws
as it always has. A kit is only data: a set of looks the Timeline's stylesheet defines, never CSS of its own, so a
shared kit cannot reach outside the Timeline.

    kinds:                         # by fact kind: a link type (Ownership, Occupancy...), `life` or `Event`
      Ownership: {colour: "#2f8f6b", style: fill, icon: gem}
    events:                        # Event pages by what their title says; the first match wins
      - {label: Sale, match: "\\\\bsale\\\\b|\\\\bsold\\\\b", shape: triangle, colour: "#c2603f", icon: tags}
    posts:                         # Occupancy bars by the post's title; the first match wins
      - {label: Head of state, match: "^(king|emir|sultan)\\\\b", style: fill, colour: "#c9a227", icon: crown}

    colour   #rrggbb
    style    fill (solid) | outline (the default) | thin (a line under the name) | hatch | dashed | glow
    shape    dot | diamond | square | triangle | star | ring      (a mark: an event, a start, a single date)
    icon     an icon name (resources/icons/, the archive's or a package's)
    match    a regular expression over the title, case-insensitive

page(wiki) -> what the Timeline's script reads; problems(root) -> what is wrong with the kit files, for `check`.
"""
from __future__ import annotations

import re
from pathlib import Path

from hydra.machine import packages
from hydra.archive import layout, yamlcache
from hydra.wiki.look import icons

OWN = f"{layout.RULES_DIR}/timeline.yaml"
STYLES = ("fill", "outline", "thin", "hatch", "dashed", "glow")
SHAPES = ("dot", "diamond", "square", "triangle", "star", "ring")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
TOKEN = re.compile(r"[a-z0-9-]+")


def files(root) -> list[Path]:
    """The kit files read, first wins: the archive's own, then its packages' in lock order."""
    own = Path(root) / OWN
    return ([own] if own.is_file() else []) + packages.files(root, "timeline")


def _look(d, where: str, issues: list, keys=("colour", "style", "icon", "shape")) -> dict:
    out = {}
    if not isinstance(d, dict):
        issues.append(f"{where}: a mapping of {', '.join(keys)}")
        return out
    for k, v in d.items():
        if k not in keys + ("label", "match"):
            issues.append(f"{where}.{k}: not a kit key")
        elif k == "colour" and not COLOUR.fullmatch(str(v)):
            issues.append(f"{where}.colour: #rrggbb")
        elif k == "style" and v not in STYLES:
            issues.append(f"{where}.style: one of {', '.join(STYLES)}")
        elif k == "shape" and v not in SHAPES:
            issues.append(f"{where}.shape: one of {', '.join(SHAPES)}")
        elif k == "icon" and not TOKEN.fullmatch(str(v)):
            issues.append(f"{where}.icon: an icon name")
        elif k == "match":
            try:
                re.compile(str(v))
            except re.error as e:
                issues.append(f"{where}.match: {e}")
                continue
            out[k] = str(v)
        else:
            out[k] = str(v)
    return out


def read(root) -> tuple[dict, list[str]]:
    """The merged kit and its problems: kinds by name and events and posts by label, the first file's own wins."""
    kit = {"kinds": {}, "events": [], "posts": []}
    issues: list[str] = []
    seen = {"events": set(), "posts": set()}
    for f in files(root):
        try:
            doc = yamlcache.load(f) or {}
        except Exception as e:                                    # a broken file: said once, the rest still read
            issues.append(f"{f.name}: not YAML ({e})")
            continue
        if not isinstance(doc, dict):
            issues.append(f"{f.name}: a mapping of kinds, events, posts")
            continue
        for k, d in (doc.get("kinds") or {}).items():
            if str(k) not in kit["kinds"]:
                kit["kinds"][str(k)] = _look(d, f"{f.name}: kinds.{k}", issues)
        for part in ("events", "posts"):
            for i, d in enumerate(doc.get(part) or ()):
                look = _look(d, f"{f.name}: {part}[{i}]", issues)
                if not look.get("match"):
                    issues.append(f"{f.name}: {part}[{i}]: needs `match`")
                    continue
                name = look.get("label") or look["match"]
                if name not in seen[part]:
                    seen[part].add(name)
                    kit[part].append(look)
    return kit, issues


def problems(root) -> list[str]:
    return read(root)[1]


def page(wiki) -> dict:
    """The kit as the Timeline's script reads it: each icon name replaced by its drawing."""
    kit, _ = read(wiki.root)
    svg = lambda look: {**{k: v for k, v in look.items() if k != "icon"},
                        **({"svg": icons.svg(wiki.root, look["icon"], 12)} if look.get("icon") and icons.svg(wiki.root, look["icon"], 12) else {})}
    return {"kinds": {k: svg(v) for k, v in kit["kinds"].items()},
            "events": [svg(x) for x in kit["events"]], "posts": [svg(x) for x in kit["posts"]]}
