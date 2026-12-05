"""upstream.py — what outside places and items said, kept in the archive beside the records that took them.

    entry(root, key)        -> the data kept for `ns:id` (iso3166:SA, geonames:108410, wikidata:Q42), or None
    entries(root, keys)     -> {key: data} for the keys held
    put(root, key, data)    keeps it (a write only when it changed); returns True when it wrote
    keys(root)              -> every key held, sorted

One file each, `<archive>/.hydra/upstream/<namespace>/<id>.json`. A step that takes an outside entry (a Place bound to a
register key, a Wikidata match applied) writes it; every reader at view time reads it here, so a page never asks the
machine's register or the network. What each namespace holds:

    iso3166, geoboundaries, geonames   key, keys, name, level, placeType, adminLevel?, within?, at?, parent?, claimedBy?,
                                       disputed?, population?, featureCode?, chain (the places holding its point: key, name,
                                       level, coarsest first), shape (its outline at 100 m; a town: its point)
    wikidata                           the item as the readers use it: labels, aliases, descriptions (en, mul) and claims
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote, unquote

from hydra.archive import io, layout


PLACES = ("geonames", "geoboundaries", "iso3166")      # the namespaces of places, finest first: what a page's geography reads


def _split(key: str) -> tuple[str, str]:
    ns, _, ident = str(key).strip().partition(":")
    ns = ns.lower()
    return ns, ident.upper() if ns in ("iso3166", "wikidata") else ident


def _file(root, key: str) -> Path:
    ns, ident = _split(key)
    return Path(root) / layout.UPSTREAM_DIR / quote(ns, safe="") / (quote(ident, safe="") + ".json")


def folder(root, ns: str) -> Path:
    """The folder one namespace's entries live in (a fetch step that keeps answers file by file writes here)."""
    return Path(root) / layout.UPSTREAM_DIR / quote(ns.lower(), safe="")


def entry(root, key: str) -> dict | None:
    try:
        return json.loads(_file(root, key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def entries(root, keys) -> dict[str, dict]:
    out = {}
    for k in dict.fromkeys(keys):
        got = entry(root, k)
        if got is not None:
            out[k] = got
    return out


def put(root, key: str, data: dict) -> bool:
    f = _file(root, key)
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    try:
        if f.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    io.write_atomic(f, text)
    return True


def keys(root) -> list[str]:
    base = Path(root) / layout.UPSTREAM_DIR
    return sorted(f"{unquote(d.name)}:{unquote(f.stem)}" for d in base.glob("*") if d.is_dir() for f in d.glob("*.json"))
