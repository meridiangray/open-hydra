"""sources/categories.py — the Trace's categories, written once (hydra-docs plans/trace.md §10's table).

The Documents Trace (`found`) and the selected entity's compact Trace (§11) both sort what an archive holds into these
twelve categories; each has one icon and one accent token (`--tc-<key>` in the wiki's CSS). A category is a row (a
thing the document gave) or a facet (a line under a row).

    CATEGORIES                 (key, word, icon, accent token, what it covers, "row" | "facet" | "both")
    category(schema, asset)    the key a record of type `schema` belongs to; `asset` is the type of an Ownership's
                               asset, when known; None for a source document
"""
from __future__ import annotations

from hydra.schema import loader as schema

CATEGORIES = [
    ("src", "Source", "file-download", "--tc-src", "the source's entry and its file", "row"),
    ("ent", "Entities", None, "--tc-ent", "people, companies, bodies (the row takes the type's own icon)", "row"),
    ("org", "Organization", "building", "--tc-org",
     "ownership of an organization, directorship, employment, membership, representation", "row"),
    ("kin", "Family", "hierarchy-2", "--tc-kin", "family and personal ties", "row"),
    ("post", "Position", "id-badge-2", "--tc-post", "occupancy, posts, succession", "row"),
    ("geo", "Geographic", "map-pin", "--tc-geo", "geo links and places; country, jurisdiction, address as facets", "both"),
    ("event", "Events", "calendar-event", "--tc-event", "events, payments, debts; who took part as a facet", "row"),
    ("hold", "Holdings", "coins", "--tc-hold", "assets (real estate, vessels, aircraft, art) and ownership of them", "row"),
    ("key", "Identifiers", "key", "--tc-key", "Wikidata keys, registration numbers, ISIN, IMO", "facet"),
    ("cite", "Quotes", "quote", "--tc-cite", "the words a record quotes", "both"),
    ("img", "Images", "image", "--tc-img", "images the document holds or names", "row"),
    ("rev", "Review", "help-circle", "--tc-rev", "open questions about a row's record", "facet"),
]

_BY_NAME = {
    "Directorship": "org", "Employment": "org", "Membership": "org", "Representation": "org",
    "Family": "kin", "Associate": "kin",
    "Occupancy": "post", "Position": "post", "Succession": "post",
    "GeoLink": "geo", "Place": "geo",
    "Event": "event", "Payment": "event", "Debt": "event",
}


def _is_holding(name: str) -> bool:
    """An asset that is not an entity: FtM's Company is also an Asset, here it counts as an entity."""
    return schema.is_a(name, "Asset") and not schema.is_a(name, "LegalEntity")


def category(schema_name: str, asset: str | None = None) -> str | None:
    """The category key of a record of type `schema_name` (see the module text); None for a source document."""
    if schema.is_a(schema_name, "Document"):
        return None
    if schema_name == "Ownership":
        return "hold" if asset and _is_holding(asset) else "org"
    if schema_name in _BY_NAME:
        return _BY_NAME[schema_name]
    if _is_holding(schema_name):
        return "hold"
    return "ent"
