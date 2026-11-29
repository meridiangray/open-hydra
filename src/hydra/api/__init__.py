"""hydra.api — each operation defined once, run through one write pipeline, exposed to every front end
(hydra-docs plans/imports.md §2b; step I2a: the skeleton, no operation moved yet).

    from hydra.api import Ctx, ApiError, Plan, operation, registry

    @operation(name="collection_note", writes=True, toolset="core", cli="collection note",
               route="POST /collection/note")
    def collection_note(ctx: Ctx, args: NoteArgs) -> Plan:
        "Add a note record to a collection."
        ...
        return Plan(would={...}, message="...", apply=lambda: ...)

    call("collection_note", Ctx(root, actor="cli", confirm=True), {"collection": "main", "text": "..."})

- `ctx.py`: Ctx (root, actor, run, task, confirm, clock, rebuild).
- `errors.py`: ApiError(code, message, hint) and `from_exception` for today's exceptions.
- `registry.py`: `@operation`, `all()`, `get(name)`, `for_toolsets(sets)`.
- `pipeline.py`: preview / confirm -> lock -> apply -> one history step -> rebuild request, with rollback (its
  docstring says how the preview and the apply are split).
- `mcp.py`, `cli.py`, `http.py`: the MCP tool specs, `hydra-ctl` subcommands and wiki routes from the registry.
- I2b, moved from hydra-mcp: `records.py` (check_records, amend_records as operations; ingest, storable),
  `sources.py` (page, fetch, text_of, page_labels_of, verbatim), `files.py` (a file's text), `mint.py` (new ids),
  `hooks.py` (what a front end hears after a save or a kept source). Import `hydra.api.records` to register its
  operations.
- `questions.py`: `ask_person` and `answer_question`, a question for the person kept in
  `.hydra/review/questions.yaml` and shown on Review (lag-check LC3). Import it to register them.

This package sits in the engine layer: it imports layers 0–2 only, never `hydra.cli`, `hydra.wiki`, the desktop or
hydra_mcp (tests/test_layers.py)."""
from __future__ import annotations

from hydra.api import registry
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError, from_exception
from hydra.api.pipeline import Plan
from hydra.api.registry import Operation, Registry, operation

__all__ = ["ApiError", "Ctx", "Operation", "Plan", "Registry", "call", "from_exception", "operation", "registry"]


def call(name: str, ctx: Ctx, args=None, registry_=None) -> dict:
    """Run the registered operation `name` through the pipeline."""
    return (registry_ or registry.REGISTRY).get(name)(ctx, args)
