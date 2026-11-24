"""prefixes.py: a source name read from an id, and a collection's id prefix (split out of ingest, which re-exports these)."""
from __future__ import annotations

import re


_SOURCE = re.compile(r"^([a-z0-9][a-z0-9._-]{0,63}):")
RESERVED_SOURCES = {"main", "session", "parsed", "manifest", "dynamic"}


def source_of(record_id) -> str | None:
    """The source an id names: the part before the first colon, if it is a
    valid, non-reserved source name. None for an unprefixed id."""
    m = _SOURCE.match(str(record_id or ""))
    return m.group(1) if m and m.group(1) not in RESERVED_SOURCES else None


# ---- prefixes ------------------------------------------------------------------

_SLUG = re.compile(r"[^a-z0-9._-]+")


def default_prefix(collection: str) -> str:
    """A prefix made from the collection name: `Fairbank Condensed` -> `fairbank-condensed`."""
    slug = _SLUG.sub("-", str(collection or "").lower()).strip("-._") or "collection"
    slug = slug[:64]
    return slug + "-c" if slug in RESERVED_SOURCES else slug


def valid_prefix(p) -> bool:
    return isinstance(p, str) and source_of(f"{p}:x") == p


def resolve_prefixes(collections, manifest: dict | None = None, archive: str | None = None) -> dict[str, str]:
    """{collection: prefix}: the manifest's choice, else the archive's prefix
    (`prefix:` in hydra.yaml), else one made from the collection's name."""
    declared = ((manifest or {}).get("collections") or {})
    fallback = archive if valid_prefix(archive) else None
    out = {}
    for c in sorted(set(collections)):
        t = (declared.get(c) or {}).get("prefix") if isinstance(declared.get(c), dict) else None
        out[c] = t if valid_prefix(t) else fallback or default_prefix(c)
    return out

