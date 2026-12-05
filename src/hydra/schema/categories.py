"""categories.py — the entity categories, written once: People, Bodies, Places, Events, Ties, Positions, Money, Assets, Documents.

Apollo's Collections cards and Found chips, the page-flow progress chart and the wiki all read this table; none keeps a copy.
A record's category follows its type alone (never the name of the collection it sits in). A type the table does not list takes
the category of its nearest FtM ancestor that it does: an Organization subtype is Bodies, an unlisted Interval is Ties, anything
else is Other. For people: guide/docs/concepts/categories.md, whose table guide/scripts/categories.py writes from this one.

    CATEGORIES            [{key, label, icon, token, schemas}] in display order; `icon` is a Tabler name, `token` a theme CSS
                          variable (never a colour)
    category(schema)      the key of a record's type: one of CATEGORIES' keys, or "other"
    label(key)            the word shown for a key ("Other" for "other")
    listing()             CATEGORIES as the plain dicts a server sends to its UI
"""
from __future__ import annotations

from hydra.schema import loader

OTHER = "other"

CATEGORIES = [
    {"key": "people", "label": "People", "icon": "user", "token": "--cat-1", "schemas": ("Person",)},
    {"key": "bodies", "label": "Bodies", "icon": "building", "token": "--cat-3",
     "schemas": ("Organization", "PublicBody", "Company", "LegalEntity")},
    {"key": "places", "label": "Places", "icon": "map-pin", "token": "--cat-5", "schemas": ("Place", "Address")},
    {"key": "events", "label": "Events", "icon": "calendar-event", "token": "--cat-2", "schemas": ("Event", "Trip")},
    {"key": "ties", "label": "Ties", "icon": "link", "token": "--cat-7",
     "schemas": ("Employment", "Membership", "Directorship", "Representation", "Family", "Associate", "Succession",
                 "UnknownLink", "GeoLink")},
    {"key": "posts", "label": "Positions", "icon": "id-badge-2", "token": "--cat-4", "schemas": ("Position", "Occupancy")},
    {"key": "money", "label": "Money", "icon": "coins", "token": "--cat-8", "schemas": ("Payment", "Debt", "Ownership")},
    {"key": "assets", "label": "Assets", "icon": "package", "token": "--cat-6",
     "schemas": ("Asset", "Vessel", "Airplane", "Vehicle", "RealEstate", "Security", "BankAccount", "CryptoWallet")},
    {"key": "documents", "label": "Documents", "icon": "file-text", "token": "--muted",
     "schemas": ("Document", "Pages", "Page", "PlainText", "HyperText", "Email", "Article", "Note", "Image", "Audio",
                 "Video", "Table", "Workbook", "Folder")},
]
_BY_SCHEMA = {s: c["key"] for c in CATEGORIES for s in c["schemas"]}
_BY_KEY = {c["key"]: c for c in CATEGORIES}


def category(schema: str) -> str:
    """The category key of a record's type, by the table, else by its nearest listed ancestor (Interval: Ties), else "other"."""
    name = str(schema or "")
    if name in _BY_SCHEMA:
        return _BY_SCHEMA[name]
    for anc in loader.ancestors(name)[1:]:
        if anc in _BY_SCHEMA:
            return _BY_SCHEMA[anc]
    return "ties" if loader.is_a(name, "Interval") else OTHER


def label(key: str) -> str:
    return _BY_KEY[key]["label"] if key in _BY_KEY else "Other"


def token(key: str) -> str:
    return _BY_KEY[key]["token"] if key in _BY_KEY else "--muted"


def listing() -> list[dict]:
    """The table as a server sends it: [{key, label, icon, token, schema}] where `schema` is the type whose own icon the key takes."""
    return [{"key": c["key"], "label": c["label"], "icon": c["icon"], "token": c["token"], "schema": c["schemas"][0]} for c in CATEGORIES]
