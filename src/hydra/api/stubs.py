"""api/stubs.py — graduating a stub: a name links hold that no record has becomes one bare entity.

Moved from hydra-mcp (plans/imports.md I2c); `hydra_mcp.pipeline` re-exports `graduate`. The rebuilding work is
`hydra.review.stubs.graduate` (moved down from cli/stubs.py in I3)."""
from __future__ import annotations

from pathlib import Path

from hydra.records import stubs as st
from hydra.api import hooks
from hydra.api.errors import IngestError
from hydra.api.records import _snap
from hydra.review import stubs as sc


def graduate(root: Path, name: str, as_schema: str = "", confirm: bool = False) -> dict:
    """Preview (default) or graduate a stub: every link naming it points at one entity."""
    e = next((x for x in st.found(root) if x["slug"] == st.slug(name)), None)
    if e is None:
        raise IngestError(f"no link names '{name}' without a record (`stubs` lists the names)")
    out = {"name": e["name"], "links": e["links"], "fields": e["fields"], "as": as_schema or e["fits"]}
    if not out["as"]:
        raise IngestError(f"the fields naming '{name}' fit no one schema; give as_schema")
    if not confirm:
        return {**out, "next": "a graduated stub is an entity with a name and nothing else; a record with its "
                               "facts is better when the source has them. Confirm with the person, then confirm=true"}
    said = []
    try:
        sc.graduate(root, name, as_schema, False, said.append)
    except SystemExit as x:
        raise IngestError(str(x).removeprefix("hydra: ")) from None
    hooks.emit("log", root, f"graduate {name} ({as_schema})")
    return {**out, "graduated": True, "build": said[-1] if said else None, "snapshot": _snap(root, f"graduate {name}")}
