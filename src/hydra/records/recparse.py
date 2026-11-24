"""recparse.py: a records file read into {id, schema, properties, ...} (split out of ingest, which re-exports these)."""
from __future__ import annotations

import json

from hydra.schema.renames import FTM_RENAMES, schema_name
from hydra.universe import hid


def raw_records(text: str) -> list[dict]:
    """The file's records as written (a list, {"entities": [...]}, or JSON lines): every
    key kept, as opposed to parse_records' normalized {id, schema, properties, _meta}."""
    text = text.strip()
    try:
        data = json.loads(text) if text else []
        items = data if isinstance(data, list) else data.get("entities", [data])
    except json.JSONDecodeError:
        items = [json.loads(l) for l in text.splitlines() if l.strip()]
    return [r for r in items if isinstance(r, dict) and r.get("id")]


def parse_records(text: str) -> list[dict]:
    text = text.strip()
    try:
        data = json.loads(text) if text else []
        items = data if isinstance(data, list) else data.get("entities", [data])
    except json.JSONDecodeError:            # FTM JSON lines
        items = [json.loads(l) for l in text.splitlines() if l.strip()]
    out = []
    for r in items or []:
        if not isinstance(r, dict):
            continue
        if r.get("id"):
            rec = {"id": r["id"], "schema": schema_name(r.get("schema") or "Thing"),
                   "properties": _props(r.get("properties"))}
            if "_meta" in r:
                rec["_meta"] = r["_meta"]
            pins = (r.get("properties") or {}).get("upstream")
            if pins:                             # as written, labels kept (`pollard:H-...`): the universe reads them
                rec["_upstream"] = [str(x) for x in (pins if isinstance(pins, list) else [pins])]
            upstream = [str(x) for x in r.get("referents") or [] if x] if isinstance(r.get("referents"), list) else []
            if upstream:                         # ids an upstream tool (OpenSanctions, nomenklatura) merged into it
                rec["_referents"] = upstream
            stmts = [s for s in r.get("statements") or []
                     if isinstance(s, dict) and s.get("prop") is not None]
            if stmts:                            # re-ingested entity_sources
                rec["statements"] = stmts
            out.append(rec)
        elif isinstance(r.get("entity"), dict) \
                and (r.get("composed") or r.get("statements")):
            # exchange.md's entity_sources: {entity, composed, statements}.
            # composed -> properties; statements ride the record so the
            # claims fuzz can source each (prop, value) properly.
            e, props = r["entity"], _props(r.get("composed"))
            stmts = [s for s in r.get("statements") or []
                     if isinstance(s, dict) and s.get("prop") is not None]
            if r.get("composed") is None:        # no fold shipped? make one
                for s in stmts:
                    props.setdefault(s["prop"], [])
                    if str(s.get("value")) not in props[s["prop"]]:
                        props[s["prop"]].append(str(s.get("value")))
            if not e.get("id"):
                continue
            rec = {"id": e["id"], "schema": schema_name(e.get("schema") or "Thing"),
                   "properties": props}
            if "_meta" in r:
                rec["_meta"] = r["_meta"]
            if stmts:
                rec["statements"] = stmts
            out.append(rec)
    return out



def _props(d) -> dict:
    out: dict[str, list] = {}
    for p, v in (d or {}).items():
        out.setdefault(FTM_RENAMES.get(p, p), []).extend(str(x) for x in (v if isinstance(v, list) else [v]))
    if out.get("upstream"):            # an H is its body: `H-d4-x`, `H-c0-x` and `u:H-x` are one pin
        out["upstream"] = list(dict.fromkeys(hid.pin_key(v) or v for v in out["upstream"]))
    return out
