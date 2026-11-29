"""kinds.py — what kind of source a kept document is, from one short list (.hydra/rules/sourcekinds.yaml).

A document's `sourceKind` takes one of that file's keys and nothing else: the save checks (hydra.schema.vocab, which
reads `vocabulary()` below) refuse any other word, so an agent or tool that sets it is held to the list. A document
with no saved kind gets one from the hints the file gives, read from fields hydra already keeps, else the fallback.
The archive's own file replaces the one hydra ships; no code names a kind.

    load(root)           -> {key: {label, icon, when, fallback}}, in file order
    keys(root)           -> the keys
    label(root, key)     -> the kind's label ("Document" for the fallback)
    of(root, doc)        -> the key of `doc` ({sourceKind, identifiers, sourceUrl, publisher, title, mimeType, fileName,
                            schema}, each a string or list): its saved kind if it is listed, else the first hint met
    vocabulary(root)     -> the same list in the shape of hydra.schema.vocab (strict: a word outside it is an error)
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from hydra.archive import layout, resources, yamlcache
from hydra.schema import loader as hschema

OWN = f"{layout.RULES_DIR}/sourcekinds.yaml"
SHIPPED = resources.TEMPLATE / layout.RULES_DIR / "defaults" / "sourcekinds.yaml"
PROP = "sourceKind"
HINTS = ("identifier", "host", "publisher", "title", "mime", "ext", "schema")
# the keys read (archive/rulekeys.py): a kind, then its hints
READS = {"*": ("label", "icon", "fallback", "when", "all"), "*.when": HINTS, "*.all": ("has", "lacks")}


def path(root) -> Path:
    own = Path(root) / OWN if root else None
    return own if own and yamlcache.is_file(own) else SHIPPED


def load(root) -> dict[str, dict]:
    doc = yamlcache.load(path(root)) or {}
    out = {}
    for key, v in (doc.items() if isinstance(doc, dict) else ()):
        if isinstance(v, dict):
            when = v.get("when") if isinstance(v.get("when"), dict) else {}
            out[str(key).lower()] = {"label": str(v.get("label") or str(key).title()), "icon": str(v.get("icon") or ""),
                                     "when": {h: [str(x) for x in (when.get(h) or [])] for h in HINTS if when.get(h)},
                                     "fallback": bool(v.get("fallback")),
                                     "all": {k: [str(x) for x in (v["all"].get(k) or [])] for k in ("has", "lacks")} if isinstance(v.get("all"), dict) else {}}
    return out


def keys(root) -> list[str]:
    return list(load(root))


def fallback(root) -> str:
    kinds = load(root)
    return next((k for k, v in kinds.items() if v["fallback"]), next(reversed(kinds), ""))


def label(root, key) -> str:
    kinds = load(root)
    return (kinds.get(str(key or "").lower()) or kinds.get(fallback(root)) or {}).get("label", "")


def _list(v) -> list[str]:
    return [str(x) for x in (v if isinstance(v, (list, tuple)) else [v]) if x not in (None, "")]


def _meets(hint: str, wanted: list[str], doc: dict) -> bool:
    if hint == "identifier":
        ids = [i.lower() for i in _list(doc.get("identifiers"))]
        return any(i.startswith(w.lower() + ":") for i in ids for w in wanted)
    if hint == "host":
        host = (urlsplit(str(next(iter(_list(doc.get("sourceUrl"))), ""))).hostname or "").lower()
        return any(host == w.lower() or host.endswith("." + w.lower()) for w in wanted)
    if hint in ("publisher", "title"):
        text = " ".join(_list(doc.get(hint)))
        return any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", text, re.I) for w in wanted)
    if hint == "mime":
        mime = " ".join(_list(doc.get("mimeType"))).lower()
        return any(mime.startswith(w.lower()) for w in wanted)
    if hint == "ext":
        names = _list(doc.get("fileName")) + [urlsplit(u).path for u in _list(doc.get("sourceUrl"))]
        return any(n.rsplit(".", 1)[-1].lower() in [w.lower() for w in wanted] for n in names if "." in n)
    if hint == "schema":
        name = str(doc.get("schema") or "")
        return bool(name) and any(hschema.is_a(name, w) for w in wanted)
    return False


def of(root, doc: dict) -> str:
    kinds = load(root)
    saved = next(iter(_list(doc.get(PROP))), "").lower()
    if saved in kinds:
        return saved
    for key, k in kinds.items():
        a = k["all"]
        if any(_meets(h, w, doc) for h, w in k["when"].items()) or (
                a.get("has") and all(_list(doc.get(f)) for f in a["has"]) and not any(_list(doc.get(f)) for f in a.get("lacks", []))):
            return key
    return fallback(root)


def vocabulary(root) -> dict:
    return {PROP: {"applies_to": [f"Document.{PROP}"], "strict": True,
                   "values": {k: {"label": v["label"], "why": "a kind of source"} for k, v in load(root).items()}}}
