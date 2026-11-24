"""Which way an edge schema points, from `direction.yaml` (model layer: needs only `schema` and `yamlcache`).

`load_direction` reads the file; `infer_direction` says, for one schema, whether it is vertical, dual or
lateral and which end is the parent. fold.py re-exports both, so `fold.infer_direction` still works."""
from __future__ import annotations

from pathlib import Path

from hydra.schema import loader as schema
from hydra.archive import yamlcache

_DEFAULT_DIRECTION = {"above": [], "lateral": [], "dual": [], "governing": [], "edge_positions": {},
                     "exclude": []}


def load_direction(direction_path: str | Path | None) -> dict:
    """Read direction.yaml if given; an empty-but-well-formed dict otherwise
    (nothing vertical resolves, everything is an unclassified gap — same
    "correct from defaults alone" spirit as classify.py's acceptance test,
    just with an honestly empty default rather than a guessed one)."""
    if not direction_path:                    # a GeoLink (where an entity is, geo.yaml) is sideways whatever the file says
        return {**_DEFAULT_DIRECTION, "lateral": ["GeoLink"]}
    doc = yamlcache.load(direction_path) or {}
    return {
        "above": doc.get("above") or [], "lateral": list(dict.fromkeys([*(doc.get("lateral") or []), "GeoLink"])),
        "dual": doc.get("dual") or [], "governing": doc.get("governing") or [],
        "edge_positions": doc.get("edge_positions") or {},
        "exclude": doc.get("exclude") or [],
    }


def infer_direction(schema_name: str, direction: dict) -> dict:
    """-> {kind: "vertical"|"dual", parent_prop, child_prop}
       | {kind: "lateral"}
       | {kind: None}   (unclassified — a direction.yaml gap, reported by
                         fold(), never silently treated as lateral)
    `kind: None` also covers every non-edge schema — a schema with no
    `schema.SCHEMA[...]["edge"]` has no single "direction" (it may have
    several independent entity-typed properties, each its own candidate —
    that's the deferred direct-property-fold case, handled per-property by
    a later version of fold(), not here)."""
    above = set(direction.get("above") or [])
    lateral = set(direction.get("lateral") or [])
    dual = set(direction.get("dual") or [])
    edge = (schema.SCHEMA.get(schema_name) or {}).get("edge")

    if schema_name in lateral and schema_name not in dual:
        return {"kind": "lateral"}
    if not edge:
        return {"kind": None}

    src, tgt = edge.get("source"), edge.get("target")
    if tgt in above:
        parent_prop, child_prop = tgt, src
    elif src in above:
        parent_prop, child_prop = src, tgt
    elif schema_name in lateral:
        return {"kind": "lateral"}
    else:
        return {"kind": None}

    return {"kind": "dual" if schema_name in dual else "vertical",
            "parent_prop": parent_prop, "child_prop": child_prop}
