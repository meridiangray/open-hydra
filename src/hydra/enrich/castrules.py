"""castrules.py — the rule files of Suggest: casts.yaml (Transform) and enrichers.yaml (Enrich). Moved out of suggest.py
so `check` can name the keys they read without importing the suggestion engine; suggest re-exports every name.

    casts(root)        {rule id: {from, to, lookup, link}}: a value in the entry becomes a typed entity
    enrichers(root)    [{id, label, tip, needs, source}]: ask an outside source about an entry

An archive's own `.hydra/rules/<file>` replaces the one hydra ships in `.hydra/rules/defaults/`.
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive import layout, resources, yamlcache

CASTS = f"{layout.RULES_DIR}/casts.yaml"
ENRICHERS = f"{layout.RULES_DIR}/enrichers.yaml"
SHIPPED = resources.TEMPLATE / layout.RULES_DIR / "defaults"
# the keys suggest reads (archive/rulekeys.py): a cast rule, an enricher
CAST_READS = {"*": ("from", "to", "lookup", "link")}
ENRICHER_READS = {"*": ("label", "tip", "needs", "source")}


def _rules(root, rel: str) -> dict:
    own = Path(root) / rel
    f = own if yamlcache.is_file(own) else SHIPPED / Path(rel).name
    doc = yamlcache.load(f) if yamlcache.is_file(f) else {}
    return doc if isinstance(doc, dict) else {}


def casts(root) -> dict[str, dict]:
    return {str(k): v for k, v in _rules(root, CASTS).items() if isinstance(v, dict)}


def _enrichers(root) -> dict[str, dict]:
    return {str(k): v for k, v in _rules(root, ENRICHERS).items() if isinstance(v, dict)}


def enrichers(root) -> list[dict]:
    """The enrichers: [{id, label, tip, needs, source}]."""
    return [{"id": k, "label": v.get("label") or k.title(), "tip": v.get("tip") or "", "needs": v.get("needs") or {},
             "source": v.get("source")} for k, v in _enrichers(root).items()]
