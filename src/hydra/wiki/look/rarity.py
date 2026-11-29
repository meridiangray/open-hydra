"""rarity.py — what the wiki draws of an entry's rarity (the resolver is shape/rarityof.py, the scale hydra/rarity/layer.py).

    resolver(wiki)          the wiki's Resolver, made once per wiki (a rebuild makes a new wiki)
    of(wiki, body)          -> the entry's {level, name, source, ...} or None
    mark(wiki, r)           -> the mark as html: the icon of the position or archetype the level comes from, solid in the level's
                               colour (Tabler's `-filled` variant when the local set has one, else the outline on a solid disc);
                               a level set on the entry with no icon of its own, a plain gem. The hover names level and source.
    gems(wiki)              -> {level name: its gem}, for the Rolodex facet's chips and group headers
    line(wiki, p, r)        -> the portrait line, `King of Saudi Arabia`, in the level's colour: the one field
                               the source names (`show`), only when the entry has a value; "" otherwise
    said(wiki, p, r)        -> the line (with no value, nothing: the mark alone, the rank in its hover)
    rows(wiki, p)           -> the infobox row holding the mark and that, or ""
    facet(wiki, b)          -> ["Legendary"] or ["Unrated"] for the Rolodex's Rarity facet
    ORDER, COLOURS          the facet's values in scale order (rarest first, then Unrated) and their colour variables
"""
from __future__ import annotations

import re
from html import escape as e

from hydra.rarity import layer
from hydra.shape import rarityof
from hydra.wiki.look import icons

GEM = "tabler:diamond-filled"
GEM_FALLBACK = "gem"
UNRATED = "Unrated"
ORDER = [*(n for n, _ in reversed(layer.SCALE)), UNRATED]
COLOURS = {n: f"var(--rarity-{i})" for i, (n, _) in enumerate(layer.SCALE, 1)}


def resolver(wiki) -> rarityof.Resolver:
    got = getattr(wiki, "_rarity", None)
    if got is None:                                     # once per wiki: the wiki is made afresh after every rebuild
        got = wiki._rarity = rarityof.Resolver(wiki.root, wiki.pages)
    return got


def of(wiki, body: str) -> dict | None:
    return resolver(wiki).of(body)


def facet(wiki, body: str) -> list[str]:
    r = of(wiki, body)
    return [r["name"] if r else UNRATED]


def glyph(root, token: str, size: int = 14) -> tuple[str, bool]:
    """(the icon inline, drawn on a disc): the filled variant when the local Tabler set has one, else the outline on a disc."""
    m = re.fullmatch(r"tabler[:-]([a-z0-9-]+)", token or "")
    if m:
        name = m.group(1)
        solid = icons.svg(root, f"tabler:{name}" if name.endswith("-filled") else f"tabler:{name}-filled", size)
        if solid:
            return solid, False
    if token:
        plain = icons.svg(root, token, size)
        if plain:
            return plain, True
    return icons.svg(root, GEM, size) or icons.svg(root, GEM_FALLBACK, size), False


def mark(wiki, r: dict | None, size: int = 14, title: bool = True, tip: str = "") -> str:
    """The rank is never written out: the hover and the aria-label carry it (`tip`, else the level and its source)."""
    if not r:
        return ""
    svg, disc = glyph(wiki.root, r.get("icon") or "", size)
    cls = f"rar rar-{r['level']}" + (" disc" if disc else "") + ("" if svg else " dot")
    said = e(tip or rarityof.Resolver.title(r), quote=True) if title else ""
    tip = f" role=img aria-label='{said}' title='{said}'" if title else ""
    return f"<span class='{cls}'{tip}>{svg}</span>"


def gems(wiki, size: int = 14) -> dict[str, str]:
    """Each level's plain gem in its colour, named by the level in the hover: the Rolodex facet's and its group headers' marks."""
    return {n: mark(wiki, {"level": i, "name": n, "icon": ""}, size, tip=n) for i, (n, _) in enumerate(layer.SCALE, 1)}


def value(wiki, p: dict, field: str) -> tuple[str, str]:
    """(the field's label, its value as text) on a page, or ("", "")."""
    for box in p.get("infobox") or ():
        if box["prop"] == field:
            vs = [str(v.get("value") or (wiki.pages.get(v.get("h")) or {}).get("title") or "").strip() for v in box.get("values") or ()]
            vs = [v for v in vs if v]
            if vs:
                return str(box.get("label") or field), ", ".join(vs[:2])
    return "", ""


def line(wiki, p: dict, r: dict | None) -> str:
    if not r or not r.get("show"):
        return ""
    field = rarityof.field(wiki.root, p.get("schema") or "", r["show"])
    label, text = value(wiki, p, field) if field else ("", "")
    if not text:
        return ""
    return f"<span class='rar-line rar-{r['level']}' title='{e(label, quote=True)}'>{e(text)}</span>"


def said(wiki, p: dict, r: dict) -> str:
    """What stands beside the mark: the portrait line (the value), else nothing: the mark alone says the rank on hover."""
    return line(wiki, p, r)


def rows(wiki, p: dict) -> str:
    """The infobox row under the type: the mark and what it says."""
    r = of(wiki, p["body"])
    return f"<tr class=rar-row><td colspan=2>{mark(wiki, r)}{said(wiki, p, r)}</td></tr>" if r else ""
