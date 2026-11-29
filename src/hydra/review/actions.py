"""actions.py — what a Review question's option writes when the person picks it (the record ones; a place-fit option is
geo/fit.py's `run_action`). The person's click is the consent; each is one existing write:

    {do: amend, collection, records}          replace or add records (amend_records): a party end swapped for the
                                              government, holder or body a "schema range" question suggested
    {do: pin, collection, record, h}          the record is that entity from now on (pin_upstream): a short form merged
    {do: merge, id, choice?, quote?, source?} a Review merge confirmed, or a reference pointed at a record (answer),
                                              the passage kept as its evidence
    {do: split, collection, record, field, old, parts}
                                              one value of a property becomes its parts, separate values, in the
                                              value's place (the split flow's proposal): refused if the value changed
    {do: keep-as-written, record, prop, end, note}
                                              nothing changes: the note is kept with the question, and the range check
                                              does not raise that end again (checks/rules.kept_as_written)
"""
from __future__ import annotations

from pathlib import Path

from hydra.api.answers import answer
from hydra.api.edits import pin_upstream
from hydra.api.records import amend_records
from hydra.archive import collections_io
from hydra.schema import loader as schema

DOS = ("amend", "pin", "merge", "split", "keep-as-written")


def split_record(root, collection: str, rid: str, field: str, old: str, parts: list) -> dict:
    """The record with `old` in its `field` replaced by `parts`, in its place (a part the field already holds is not added
    twice). ValueError when the record or the value is not there any more."""
    rec = next((r for r in collections_io.read(collections_io.path(root, collection))[0] or []
                if isinstance(r, dict) and r.get("id") == rid), None)
    vals = list(((rec or {}).get("properties") or {}).get(field) or [])
    if rec is None or old not in vals:
        raise ValueError(f"{rid} no longer has {old!r} under {field}; nothing was split")
    new = [str(p).strip() for p in parts or () if str(p).strip()]
    i = vals.index(old)
    keep = [v for v in vals if v != old]
    out = keep[:i] + [p for p in dict.fromkeys(new) if p not in keep] + keep[i:]
    return {**rec, "properties": {**rec["properties"], field: out}}


def run(root, action: dict, who: str | None = None) -> dict:
    root = Path(root)
    do = (action or {}).get("do")
    if do == "keep-as-written":
        return {"kept": action.get("note") or f"{action.get('record')}.{action.get('prop')} kept as written"}
    if do == "amend":
        out = amend_records(root, action["collection"], action.get("records") or [], action.get("remove") or [],
                            confirm=True)
        if not out.get("saved"):
            raise ValueError(f"the change was refused: {(out.get('errors') or ['no reason given'])[0]}")
        return {k: out.get(k) for k in ("collection", "changed", "added", "removed") if out.get(k) is not None}
    if do == "pin":
        out = pin_upstream(root, action["collection"], action["record"], action["h"], True)
        return {k: out.get(k) for k in ("record", "h", "entity", "pinned")}
    if do == "split":                                    # one value into its parts: one amend, one history step
        schema.ensure_for(root)                          # a caller that has not loaded the archive's schema (Apollo) can check the record
        rec = split_record(root, action["collection"], action["record"], action["field"], action["old"], action.get("parts"))
        out = amend_records(root, action["collection"], [rec], [], confirm=True)
        if not out.get("saved"):
            raise ValueError(f"the change was refused: {(out.get('errors') or ['no reason given'])[0]}")
        return {"record": action["record"], "field": action["field"], "values": rec["properties"][action["field"]]}
    if do == "merge":                                    # a merge confirmed, or a reference pointed at its record
        out = answer(root, action["id"], action.get("choice") or "confirm", True, action.get("quote"), action.get("source"))
        return {k: out.get(k) for k in ("id", "recorded")}
    raise ValueError(f"no action {do!r}")
