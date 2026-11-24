"""todo.py — what in the last build needs a person: the open rows by kind, and the one line a build ends with.

Moved down from cli/todo.py (the rows) and cli/build.py (the line) so the wiki, the MCP server and `build.report`
read the same rows; the `todo` and `build` commands keep their argv parsing and tables."""
from __future__ import annotations

from pathlib import Path

from hydra.archive import layout, resources, yamlcache
from hydra.cli import style

KINDS = ("merges", "references", "placements", "stale", "contradictions", "verdicts")


def kind_of(row: dict) -> str | None:
    """The review kind an open row belongs to, or None when nothing is asked."""
    st = row.get("status")
    if row.get("stale") or st == "confirmed-stale":
        return "stale"
    rel = row.get("rel")
    if rel == "sameAs" and st in ("proposed", "conflict"):
        return "merges"
    if rel == "references" and st in ("proposed", "unresolved"):
        return "references"
    if rel == "placedUnder" and st == "proposed":
        return "placements"
    if rel == "contradiction":
        return "contradictions"
    return None


def collect(root) -> dict[str, list[dict]]:
    root = Path(root)
    if not (root / layout.BUILD_YAML).is_file():
        raise SystemExit(f"hydra: {root / layout.BUILD_YAML} not found; build the archive first")
    out: dict[str, list[dict]] = {k: [] for k in KINDS}
    for row in resources.read_jsonl(root / layout.IDENTICAL_JSONL) + resources.read_jsonl(root / layout.LEDGER_JSONL):
        k = kind_of(row)
        if k:
            out[k].append(row)
    summary = yamlcache.parse_kept((root / layout.BUILD_YAML).read_text(encoding="utf-8")) or {}      # the Review page reads it on every visit
    out["verdicts"] = [{"id": i["where"], "rel": "issue", "status": i["level"], "message":
                        f"{i['code']}: {i['message']}"} for i in summary.get("issues") or []
                       if i["code"].startswith("verdicts.")]
    return out


def report(root, summary: dict, seconds: float | None = None, verb: str = "Built") -> str:
    """The one line a build ends with: what went in, what came out, what is left."""
    left = sum(len(rows) for rows in collect(root).values())
    counts = summary["issue_counts"]
    parts = [style.plural(summary["records"], "record"), style.plural(summary["entities"], "entity", "entities"),
             style.plural(left, "open question")]
    parts += [style.plural(counts[lv], lv) for lv in ("error", "warning") if counts.get(lv)]
    took = style.aside(f" ({seconds:.1f}s)") if seconds is not None else ""
    return f"{style.verb(verb)} {style.name(summary['name'])}: {', '.join(parts)}{took}"
