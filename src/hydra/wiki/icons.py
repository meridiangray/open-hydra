"""icons.py — the small drawings beside a label: one per kind of entry (its domain) and per hint badge.

A badge token is an icon's file name under `.hydra/resources/icons/`: the archive's own
folder first, then its universe backdrop's, this machine's, then the icons hydra ships (universe/backdrop.py). The files are inlined, so they take the text's colour.

A name with a prefix, `tabler:home` or `game:spell-book`, is one of this machine's icon library (iconlib.py: fetched once,
never part of an archive); a page only ever draws one when someone typed it into a place that takes it (the Symbology
picker copies the file into the archive as `tabler-home.svg` instead).
"""
from __future__ import annotations

import re

# the domain of an entry: the icon of its schema (the build gives nodes the same four as `badges`)
SCHEMA_ICON = {"Person": "user", "Organization": "tabler-users-group", "PublicBody": "tabler-building-arch",
               "Company": "tabler-building-skyscraper", "LegalEntity": "tabler-scale", "Position": "tabler-id-badge-2",
               "Asset": "tabler-diamond", "RealEstate": "tabler-building-estate", "Vessel": "tabler-ship",
               "Airplane": "tabler-plane", "Event": "tabler-calendar-event", "Article": "tabler-news",
               "Document": "tabler-file-text", "Place": "tabler-map-pin", "Feature": "tabler-polygon",
               "Address": "tabler-mailbox", "GeoLink": "tabler-link", "Thing": "circle-dashed"}
EMBLEM = "game-spell-book"                                      # the archive's mark where it has no logo (game-icons.net, Delapouite)
PLACEHOLDER = "circle-dashed"                                   # a type with no icon of its own still gets a bullet
SCHEMA_TOKENS = {"user", "users", "landmark", "building"}      # the build's per-schema badges (common.py): the domain chip says them
FILE = {"landmark": "public-body"}                              # a token whose file has another name
_cache: dict = {}


def _dirs(root) -> list:
    """backdrop.dirs(root, "icons"): a page with a hundred icons new to it asked a hundred times. Under a live wiki kept
    for its generation (an install reloads it), else looked at once a second. Kept in `_cache`, so whatever empties that
    (an install, a test) asks again at once."""
    import time
    from hydra import gencache
    from hydra.universe import backdrop
    k, now = ("dirs", str(root)), time.monotonic()
    gen = gencache.generation(root) if root else None
    hit = _cache.get(k)
    if hit is None or (hit[0] != ("gen", gen) if gen is not None else (hit[0][0] == "gen" or now - hit[0][1] > 1.0)):
        hit = _cache[k] = (("gen", gen) if gen is not None else ("at", now), backdrop.dirs(root, "icons"))
    return hit[1]


def svg(root, token: str, size: int = 14) -> str:
    """The icon inline, or "" when no file has that name."""
    name = FILE.get(token, token)
    if not re.fullmatch(r"(?:(?:tabler|game):)?[a-z0-9-]+", name or ""):
        return ""
    key = (str(root), name, size)
    got = _cache.get(key)
    if got is None:
        got = ""                                      # found in full before it is kept: the live wiki draws pages on several
        from hydra.universe import backdrop          # threads (the warm-up), and a half-made entry gave them no icon
        if ":" in name:                               # this machine's icon library (iconlib.py)
            from hydra import iconlib
            found = [iconlib.path(name)]
        else:                                         # the archive's, its universe backdrop's, this machine's, hydra's
            found = [base / f"{name}.svg" for base in _dirs(root)]
        for f in found:
            if f and f.is_file():
                text = re.sub(r"<!--.*?-->", "", f.read_text(encoding="utf-8"), flags=re.S)
                text, n = re.subn(r'class="[^"]*"', 'class="ico" aria-hidden="true"', text, count=1)
                if not n:
                    text = text.replace("<svg", '<svg class="ico" aria-hidden="true"', 1)
                text = text.replace('width="24"', f'width="{size}"', 1).replace('height="24"', f'height="{size}"', 1)
                got = re.sub(r"\s*\n\s*", " ", text).strip()
                break
        _cache[key] = got
    return got


OVERRIDE: dict[str, str] = {}               # wiki.yaml `icons:`, set when a wiki loads


def configure(given: dict | None) -> None:
    """wiki.yaml `icons: {Schema: icon-name}` over SCHEMA_ICON. An icon name is a file name under resources/icons/."""
    if given is not None and not isinstance(given, dict):
        raise ValueError("wiki.yaml icons: must be a mapping of schema name to icon name")
    bad = [f"{k}: {v!r}" for k, v in (given or {}).items() if not re.fullmatch(r"[a-z0-9-]+", str(v))]
    if bad:
        raise ValueError(f"wiki.yaml icons: an icon is a file name like 'ship' (letters, digits, -): {', '.join(bad)}")
    _cache.clear()                                  # a (re)loaded wiki reads its icon files afresh
    OVERRIDE.clear()
    OVERRIDE.update({str(k): str(v) for k, v in (given or {}).items()})


def token(schema: str) -> str:
    """The icon name for a page type: wiki.yaml's, else the built-in one, on the type or its nearest ancestor
    (Vessel -> Vehicle -> Asset)."""
    from hydra import schema as hschema
    chain = hschema.ancestors(schema) or (schema,)
    return next((OVERRIDE[n] for n in chain if n in OVERRIDE), None) or next((SCHEMA_ICON[n] for n in chain if n in SCHEMA_ICON), "")


def for_schema(root, schema: str, size: int = 14) -> str:
    return svg(root, token(schema), size)
