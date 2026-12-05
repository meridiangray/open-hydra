"""answer.py — what a review answer means: the verdict value a choice stands for, and the key it is written under.

Moved down from cli/answer.py so the wiki, the MCP agent and the engine share one reading; the CLI keeps argv
parsing and the rebuild. Writing a verdict line is `verdicts.set_verdict`."""
from __future__ import annotations

from pathlib import Path

from hydra.archive import layout, resources
from hydra.review import cutoffs, ids
from hydra.geo import bind
from hydra.geo import query as gquery        # the module, not its names: query -> records -> review comes back here mid-import
from hydra.universe import bridge

_STATUS = {"confirm": "confirmed", "reject": "rejected"}


def _rows(root: Path) -> dict[str, dict]:
    rows = resources.review_rows(root)
    if not rows and not (root / layout.BUILD_YAML).is_file():
        raise SystemExit(f"hydra: {root} has no build; build the archive first")
    return rows


def value_for(root: Path, key: str, choice: str):
    """The verdict value `choice` means for `key`, or None for `clear`."""
    if choice == "clear":
        return None
    if key.startswith("cap-"):
        node = _caption_node(root, key)
        if node is None:
            raise SystemExit(f"hydra: no node '{key[4:]}' in the last build")
        names = (node.get("props") or {}).get("name") or []
        if choice not in names:
            raise SystemExit(f"hydra: '{choice}' is not one of its names: {names}")
        return choice
    if key.startswith("geo-"):
        try:
            return bind.choice_value(root, key, choice)
        except gquery.GeoError as e:
            raise SystemExit(f"hydra: {e}") from None
    if key.startswith("end-"):
        try:
            value = cutoffs.choice_value(choice)
        except ValueError as e:
            raise SystemExit(f"hydra: {e}") from None
        if key not in {x["key"] for x in cutoffs.links(root)}:
            raise SystemExit(f"hydra: '{key}' is not an Occupancy, Employment or Membership with a start and no stated end")
        return value
    row = _rows(root).get(key)
    if row is None:
        raise SystemExit(f"hydra: no row '{key}' in the last build (see `todo --list`)")
    if key.startswith(ids.MERGE):
        if choice not in _STATUS:
            raise SystemExit("hydra: a merge takes confirm, reject or clear")
        return {"status": _STATUS[choice], "basis": row.get("basis")} if row.get("basis") \
            else _STATUS[choice]
    if key.startswith(ids.PLACE):
        if choice not in _STATUS:
            raise SystemExit("hydra: a placement takes confirm, reject or clear")
        return _STATUS[choice]
    if key.startswith("ref-"):
        if choice == "none":
            return "none"                          # names nothing in this archive: not asked again
        cands = [c["id"] for c in row.get("candidates") or []]
        if choice.isdigit():
            n = int(choice)
            if not 1 <= n <= len(cands):
                raise SystemExit(f"hydra: pick 1..{len(cands)}")
            return cands[n - 1]
        known = set(cands) | {r for n in resources.declared_nodes(root).values() for r in n.get("referents") or []}
        if choice not in known:
            raise SystemExit(f"hydra: no record '{choice}' in the last build")
        return choice
    raise SystemExit(f"hydra: '{key}' is not an id answer takes")



def _caption_node(root: Path, key: str):
    """The node a caption pin names: `cap-<node id>`, or `cap-H-<body>` (whichever node holds that H)."""
    nodes = resources.declared_nodes(root)
    if not key.startswith(bridge.CAP_H):
        return nodes.get(key[4:])
    rids = set(bridge.records_by_body(root).get(key[len(bridge.CAP_H):], ()))
    return next((n for nid, n in nodes.items() if nid in rids or rids & set(n.get("referents") or ())), None)


def h_key(root: Path, key: str) -> str:
    """A caption pin on a node with a published or decided H is written by H
    (`cap-H-<body>`): it holds through merges and prefix changes alike. Otherwise by
    record id, which holds through merges (a pin on any merged record counts)."""
    if not key.startswith("cap-") or key.startswith("cap-H-"):
        return key
    body = bridge.node_body(root, key[4:])
    return bridge.caption_key(body) if body else key

