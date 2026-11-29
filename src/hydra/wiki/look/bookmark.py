"""bookmark.py — the top of the wiki's left rail: a header of fixed size, shaded from the theme, holding the archive's
icon and name, and optionally a vector graphic drawn behind them.

    wiki.yaml  rail_image: {shape, shade, art}      shade: one of SHADES (default DEFAULT); art: a file in .hydra/resources/brand/
    clean(svg)                                      the supplied SVG without anything that could run or fetch; Refused when it is no SVG

The shades are pairs of theme variables (ground, text), so the name reads on each one in every theme and mode.
`wiki.css` draws them from `data-shade` on the bar (the block headed B46).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

SHADES = {"plain": "Plain", "tint": "Tint", "soft": "Soft", "link": "Link", "ink": "Ink"}
DEFAULT = "tint"
ART = "rail-art.svg"
MAX_ART = 1024 * 1024
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

_OK = {"svg", "g", "defs", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "lineargradient",
       "radialgradient", "stop", "clippath", "mask", "pattern", "symbol", "use", "text", "tspan", "title", "desc", "style",
       "image"}
_REF = re.compile(r"url\(\s*[\"']?\s*([^)\"']*)", re.I)


class Refused(ValueError):
    """The graphic cannot be taken; the message is for the person."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _inside(value: str) -> bool:
    """Whether every reference in a value points inside the document (`#id`) or there is none."""
    return all(m.strip().startswith("#") for m in _REF.findall(value))


def _scrub(el) -> None:
    for k in list(el.attrib):
        name, v = _local(k), el.attrib[k]
        if (name.startswith("on") or re.search(r"javascript:|data:|@import", v, re.I) or not _inside(v)
                or name == "href" and not v.strip().startswith("#")):
            del el.attrib[k]
    for ch in list(el):
        n = _local(ch.tag)
        if n not in _OK or n == "image":
            el.remove(ch)
            continue
        if n == "style" and (not _inside(ch.text or "") or re.search(r"@import", ch.text or "", re.I)):
            el.remove(ch)
            continue
        _scrub(ch)


def clean(data: bytes) -> bytes:
    """The SVG with scripts, foreign objects, event attributes, external references and embedded images taken out."""
    if not data or len(data) > MAX_ART:
        raise Refused(f"The graphic is empty or over {MAX_ART // 1024} KB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refused("The SVG is not UTF-8 text.") from None
    if re.search(r"<!doctype|<!entity", text, re.I):
        raise Refused("The SVG holds a document type or an entity.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise Refused("That is not a valid SVG.") from None
    if _local(root.tag) != "svg":
        raise Refused("That is not an SVG.")
    if "viewBox" not in root.attrib:
        try:
            w, h = (float(re.match(r"[\d.]+", root.attrib[k]).group()) for k in ("width", "height"))
        except (KeyError, AttributeError, ValueError):
            raise Refused("The SVG needs a viewBox.") from None
        root.set("viewBox", f"0 0 {w:g} {h:g}")
    _scrub(root)
    for k in ("width", "height"):
        root.attrib.pop(k, None)
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    root.set("preserveAspectRatio", "xMidYMid slice")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
