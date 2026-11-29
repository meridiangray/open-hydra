"""api/suggestions.py — the one place a suggestion's named tool is run (api-surface A6).

Moved from hydra-mcp (plans/imports.md I2c); `hydra_mcp.suggestions._run_tool` is this function. A suggestion names a
tool and its arguments; `run_tool` runs the write that tool stands for, confirmed (the caller already previewed and
the person agreed). Both the wiki's Suggestions panel and the MCP `apply_suggestion` call it.

`hydra.enrich.suggest` is imported inside the function (it imports `hydra.api`)."""
from __future__ import annotations

from pathlib import Path

from hydra.api import answers, edits, geolinks, images, sources, stubs
from hydra.api.errors import IngestError
from hydra.api.records import ingest
from hydra.shape import archetypes
from hydra.enrich import suggest


def run_tool(root: Path, tool: str, a: dict):
    if tool == "site":
        return geolinks.site(root, a["geolinks"], confirm=True)
    if tool == "answer":
        return answers.answer(root, a["id"], a["choice"], True, a.get("quote"), a.get("source"))   # the passage kept
    if tool == "save":
        return ingest(root, a["records"], {}, None)
    if tool == "graduate_stub":
        return stubs.graduate(root, a["name"], a.get("as_schema") or "", True)
    if tool == "fetch_source":
        return sources.fetch(root, a["url"])
    if tool == "link_image":
        return images.link_image(root, a["image"], a["kind"], {"titled": a.get("titled")}, True)
    if tool == "swap_source":
        return edits.swap_source(root, a["collection"], a["record"], a["source"], a["quote"], True)
    if tool == "archetypes.decide":
        return {"said": archetypes.decide(root, a["body"], a["archetype"], a["choice"])}
    if tool == "pin_upstream":                         # Match: the chosen Wikidata item becomes a key of the entry's record
        return edits.pin_upstream(root, a["collection"], a["record"], a["h"], True)
    if tool in suggest.LOCAL:                          # Compare, Lead, Resource: run by the engine itself
        try:
            return suggest.run(root, tool, a)
        except SystemExit as e:
            raise IngestError(str(e.code).removeprefix("hydra: ")) from None
    raise IngestError(f"{tool} is not run from here; call it yourself with {a}")
