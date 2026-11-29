"""icons.py — the small drawings beside a label: one per kind of entry (its domain) and per hint badge.

A badge token is an icon's file name under `.hydra/resources/icons/`: the archive's own
folder first, then its universe backdrop's, this machine's, then the icons hydra ships (universe/backdrop.py). The files are inlined, so they take the text's colour.

A name with a prefix, `tabler:home` or `game:spell-book`, is one of this machine's icon library (iconlib.py: fetched once,
never part of an archive); a page only ever draws one when someone typed it into a place that takes it (the Symbology
picker copies the file into the archive as `tabler-home.svg` instead).
"""
from __future__ import annotations

import base64
import re
from hydra.archive import rulekeys as rk
from hydra.machine import iconlib
from hydra.build import gencache
from hydra.schema import loader as hschema
from hydra.universe import backdrop

# the domain of an entry: the icon of its schema (the build gives nodes the same four as `badges`)
SCHEMA_ICON = {
    # entities
    "Person": "user", "Organization": "tabler-users-group", "PublicBody": "tabler-building-arch",
    "Company": "tabler-building-skyscraper", "LegalEntity": "tabler-scale", "Position": "tabler-id-badge-2",
    "Asset": "tabler-diamond", "RealEstate": "tabler-building-estate", "Vessel": "tabler-ship", "Airplane": "tabler-plane",
    "Vehicle": "tabler-road", "BankAccount": "tabler-coin", "CryptoWallet": "tabler-bolt", "Security": "chart-donut-3",
    "Contract": "tabler-shield-check", "License": "tabler-shield-lock", "UserAccount": "tabler-lock",
    "Event": "tabler-calendar-event", "Trip": "route", "Project": "rocket", "CourtCase": "library",
    "CallForTenders": "list-check", "Assessment": "checklist", "Note": "pencil",
    "Place": "tabler-map-pin", "Feature": "tabler-polygon", "Address": "tabler-mailbox",
    # documents
    "Document": "tabler-file-text", "Article": "tabler-news", "Artifact": "palette", "Folder": "layers",
    "Package": "tabler-pipeline", "Workbook": "grid-2x2", "Table": "table", "Pages": "stack-2", "Page": "file-text",
    "PlainText": "type", "HyperText": "globe", "Email": "mail", "Image": "image", "Video": "video", "Audio": "music",
    "Message": "arrow-left-right", "Mention": "cursor-text", "Similar": "shuffle", "Analyzable": "zoom-in",
    # relationships
    "Interval": "timeline", "Interest": "network", "Value": "tabler-chart-bar", "Associate": "affiliate",
    "Call": "clock", "ContractAward": "award", "CourtCaseParty": "tabler-swords", "Debt": "hourglass",
    "Directorship": "tabler-tie", "Documentation": "book-open", "EconomicActivity": "chart-no-axes-column",
    "Employment": "briefcase", "Family": "house", "GeoLink": "crosshair", "Identification": "tags",
    "Passport": "tabler-id-badge-2", "Membership": "users", "Occupancy": "building-2", "Ownership": "crown",
    "Payment": "coins", "Placement": "move", "Post": "star-2", "ProjectParticipant": "git-fork",
    "Representation": "tabler-flag", "Sanction": "tabler-barrier-block", "Succession": "history", "TaxRoll": "list",
    "UnknownLink": "link",
    "Thing": "circle-dashed"}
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
    k, now = ("dirs", str(root)), time.monotonic()
    gen = gencache.generation(root) if root else None
    hit = _cache.get(k)
    if hit is None or (hit[0] != ("gen", gen) if gen is not None else (hit[0][0] == "gen" or now - hit[0][1] > 1.0)):
        hit = _cache[k] = (("gen", gen) if gen is not None else ("at", now), backdrop.dirs(root, "icons"))
    return hit[1]


FULL = 'data-colour="full"'                      # on an icon's <svg>: its own colours, drawn as an image, never the text's colour


def is_full(text: str) -> bool:
    """True when the icon file's root <svg> says data-colour="full" (a rank insignia, a coat of arms, a wrapped PNG)."""
    m = re.search(r"<svg[\s>][^>]*>", text)
    return bool(m and FULL in m.group())


def full_img(text: str, size: int = 14) -> str:
    """A full-colour icon as an <img> of the file itself: its colours, gradients and ids stay its own (an inline copy would
    take the page's colour and share ids with the other icons on it), scaled to `size`, never recoloured."""
    data = base64.b64encode(text.encode("utf-8")).decode()
    return f'<img class="ico ico-full" alt="" aria-hidden="true" width="{size}" height="{size}" src="data:image/svg+xml;base64,{data}">'


def svg(root, token: str, size: int = 14) -> str:
    """The icon inline, or "" when no file has that name."""
    name = FILE.get(token, token)
    if not re.fullmatch(r"(?:(?:tabler|game):)?[a-z0-9-]+", name or ""):
        return ""
    key = (str(root), name, size)
    got = _cache.get(key)
    if got is None:
        got = ""                                      # found in full before it is kept: the live wiki draws pages on several
        if ":" in name:                               # this machine's icon library (iconlib.py)
            found = [iconlib.path(name)]
        else:                                         # the archive's, its universe backdrop's, this machine's, hydra's
            found = [base / f"{n}.svg" for n in (name, f"tabler-{name}") for base in _dirs(root)]    # a bare name is also the library's tabler- file
        for f in found:
            if f and f.is_file():
                text = re.sub(r"<!--.*?-->", "", f.read_text(encoding="utf-8"), flags=re.S)
                if is_full(text):
                    got = full_img(text, size)
                    break
                text, n = re.subn(r'class="[^"]*"', 'class="ico" aria-hidden="true"', text, count=1)
                if not n:
                    text = text.replace("<svg", '<svg class="ico" aria-hidden="true"', 1)
                text = text.replace('width="24"', f'width="{size}"', 1).replace('height="24"', f'height="{size}"', 1)
                got = re.sub(r"\s*\n\s*", " ", text).strip()
                break
        _cache[key] = got
    return got


TYPE_DESC = {"icons.*": [rk.key("icon", "icon")]}         # wiki.yaml `icons: {Schema: icon-name}`, described once (archive/rulekeys.py)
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
    chain = hschema.ancestors(schema) or (schema,)
    return next((OVERRIDE[n] for n in chain if n in OVERRIDE), None) or next((SCHEMA_ICON[n] for n in chain if n in SCHEMA_ICON), "")


def for_schema(root, schema: str, size: int = 14) -> str:
    return svg(root, token(schema), size)
