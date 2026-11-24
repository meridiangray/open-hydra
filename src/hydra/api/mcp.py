"""api/mcp.py — MCP tools from the registry (used by hydra-mcp; hydra-docs plans/imports.md §7 M1).

    specs = tools(["core", "geo"])          # [{name, description, inputSchema}] for tools/list
    out = call("amend_records", arguments, ctx)

A tool's name is the operation's name, its description the operation's docstring, and its input schema the JSON
schema of the operation's input model (a write's includes `confirm`), plus `archive`: every hydra tool names the
archive it works in. hydra-mcp resolves `archive` to a folder and builds the Ctx (actor `agent:<client>`, run, task);
`call` drops `archive` from the arguments and validates the rest with the same model. An error comes back in the
shape the tools answer with today: {error, why, do}."""
from __future__ import annotations

import copy

from hydra.api import registry as _registry
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError

ARCHIVE = {"type": "string", "description": "the archive folder (or its name) to work in"}


def tool_spec(op, archive: bool = True) -> dict:
    """{name, description, inputSchema} of one operation."""
    schema = copy.deepcopy(op.input.model_json_schema())
    schema.pop("title", None)
    if archive and "archive" not in op.input.model_fields:
        schema["properties"] = {"archive": ARCHIVE, **schema.get("properties", {})}
        schema["required"] = ["archive", *[r for r in schema.get("required", []) if r != "archive"]]
    return {"name": op.name, "description": op.doc, "inputSchema": schema}


def tools(sets, registry=None, archive: bool = True) -> list[dict]:
    """The tool specs of the operations in toolsets `sets`."""
    reg = registry or _registry.REGISTRY
    return [tool_spec(op, archive) for op in reg.for_toolsets(sets)]


def call(name: str, arguments: dict | None, ctx: Ctx, registry=None) -> dict:
    """Run tool `name`; an ApiError comes back as {error, why, do}."""
    reg = registry or _registry.REGISTRY
    try:
        op = reg.get(name)
        args = dict(arguments or {})
        if "archive" not in op.input.model_fields:
            args.pop("archive", None)
        return op(ctx, args)
    except ApiError as e:
        return e.as_dict()
