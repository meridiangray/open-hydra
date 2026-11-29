"""softfork.py — what Hydra adds to FollowTheMoney: the "soft fork" (owner, 2026-11-19), kept as data, never by hand.

FtM's own types live in `.hydra/schema/ftm/followthemoney/`. Everything Hydra adds lives in `.hydra/schema/extensions/*.yaml`:
whole types of its own (Place, Feature, GeoLink…) and properties patched onto FtM types (Event.amount, Representation.capacity…).
This module diffs the two, so the record of which entity types carry which extra properties is always the files themselves.

    added(root=None) -> {"types": [{type, file, extends, label}],
                         "properties": [{type, prop, label, ftm_type, file, wikidata}]}
    table(root=None) -> markdown: the two lists, for docs/notes/ftm-soft-fork.md

`root`: an archive (its own schema files), else the shipped template. A Wikidata code comes from hydra/wdprops (the Wikidata layer,
.hydra/schema/wikidata/, with rules/wikidata.yaml on top), the same table every write stamps into `_meta.wd`.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from hydra.schema import wdprops
from hydra.archive import layout, resources

_FTM = "ftm/followthemoney"
_EXT = "extensions"


def _schema_dir(root) -> Path:
    own = Path(root) / layout.SCHEMA_DIR if root else None
    return own if own and (own / _FTM).is_dir() else resources.TEMPLATE / layout.SCHEMA_DIR


def _read(f: Path) -> dict:
    try:
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {k: v for k, v in doc.items() if isinstance(v, dict)} if isinstance(doc, dict) else {}


def added(root=None) -> dict:
    d = _schema_dir(root)
    core: dict[str, dict] = {}
    for f in sorted((d / _FTM).glob("*.yaml")):
        core.update(_read(f))
    codes = wdprops.table(root)
    types, props = [], []
    for f in sorted((d / _EXT).glob("*.yaml")):
        for name, spec in _read(f).items():
            mine = (core.get(name) or {}).get("properties") or {}
            if name not in core:
                types.append({"type": name, "file": f"{_EXT}/{f.name}", "extends": list(spec.get("extends") or []),
                              "label": str(spec.get("label") or name)})
            for p, pd in (spec.get("properties") or {}).items():
                if p in mine:
                    continue                                    # a patch that only restates an FtM property
                pd = pd if isinstance(pd, dict) else {}
                props.append({"type": name, "prop": p, "label": str(pd.get("label") or p), "ftm_type": str(pd.get("type") or "string"),
                              "file": f"{_EXT}/{f.name}", "wikidata": codes.get(f"{name}.{p}") or ""})   # exact only: a bare name
                                                                     # (`parent`) means another thing on another type
    return {"types": types, "properties": props}


def table(root=None) -> str:
    a = added(root)
    out = ["| Type | Extends | Label | File |", "|---|---|---|---|"]
    out += [f"| {t['type']} | {', '.join(t['extends']) or '—'} | {t['label']} | `{t['file']}` |" for t in a["types"]]
    out += ["", "| Type | Property | Label | FtM type | Wikidata | File |", "|---|---|---|---|---|---|"]
    out += [f"| {p['type']} | `{p['prop']}` | {p['label']} | {p['ftm_type']} | {p['wikidata'] or '—'} | `{p['file']}` |"
            for p in a["properties"]]
    return "\n".join(out)
