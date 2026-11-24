"""api/registry.py — each operation defined once, exposed to every front end (hydra-docs plans/imports.md §2b).

    @operation(name="amend_records", writes=True, toolset="core", cli="records amend", route="POST /records/amend")
    def amend_records(ctx: Ctx, args: AmendArgs) -> Plan: ...

    registry.get("amend_records")(ctx, {"collection": "people", ...})     # through the pipeline
    registry.all(), registry.for_toolsets(["core", "geo"])

The function's second parameter is annotated with its arguments model (pydantic v2); a read's return annotation (or
`result=`) is its result model, and for a write `result=` names the model of what `apply` returns. The docstring is
the description every front end shows (MCP tool, CLI help). A write gets a `confirm` input (a strict bool) beside
its arguments: `Operation.input` is the model the doors validate with, so a write's arguments may not use the name
`confirm` themselves.

`name` is the MCP tool name (`[a-z][a-z0-9_]*`); `cli` the `hydra-ctl` words (`"records amend"`); `route` the
wiki's `"METHOD /path"`. A `Registry()` of one's own keeps test operations out of the shared one (`into=`)."""
from __future__ import annotations

import inspect
import re
import typing
from dataclasses import dataclass, field
from typing import Callable

import pydantic

from hydra.api import pipeline
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError

NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
CLI = re.compile(r"^[a-z][a-z0-9-]*( [a-z][a-z0-9-]*)*$")
ROUTE = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) (/[A-Za-z0-9._~/-]*)$")


@dataclass(frozen=True)
class Operation:
    name: str
    fn: Callable = field(repr=False)
    args: type[pydantic.BaseModel] = field(repr=False)
    input: type[pydantic.BaseModel] = field(repr=False)
    result: type[pydantic.BaseModel] | None = field(repr=False)
    writes: bool = False
    toolset: str = "core"
    cli: str | None = None
    route: tuple[str, str] | None = None
    doc: str = ""

    def __call__(self, ctx: Ctx, args=None, /, **kw) -> dict:
        """Run through the pipeline: `op(ctx, {...})` or `op(ctx, field=value, ...)`."""
        return pipeline.run(self, ctx, args if args is not None else kw)

    @property
    def summary(self) -> str:
        return self.doc.split("\n\n")[0].replace("\n", " ").strip()


def _input_model(name: str, args: type[pydantic.BaseModel], writes: bool) -> type[pydantic.BaseModel]:
    if not writes:
        return args
    if "confirm" in args.model_fields:
        raise ValueError(f"{name}: `confirm` is the pipeline's; leave it out of {args.__name__}")
    return pydantic.create_model(f"{args.__name__}Input", __base__=args, __module__=args.__module__,
                                 confirm=(pydantic.StrictBool, pydantic.Field(
                                     False, description="true applies the change; false (the default) previews it")))


class Registry:
    def __init__(self):
        self._ops: dict[str, Operation] = {}

    def add(self, op: Operation) -> Operation:
        old = self._ops.get(op.name)
        if old is not None and (old.fn.__module__, old.fn.__qualname__) != (op.fn.__module__, op.fn.__qualname__):
            raise ValueError(f"operation {op.name!r} is already defined by {old.fn.__module__}.{old.fn.__qualname__}")
        for other in self._ops.values():
            if other.name == op.name:
                continue
            if op.cli and other.cli == op.cli:
                raise ValueError(f"{op.name}: CLI words {op.cli!r} are taken by {other.name}")
            if op.route and other.route == op.route:
                raise ValueError(f"{op.name}: route {' '.join(op.route)} is taken by {other.name}")
        self._ops[op.name] = op
        return op

    def all(self) -> list[Operation]:
        return sorted(self._ops.values(), key=lambda o: o.name)

    def get(self, name: str) -> Operation:
        try:
            return self._ops[name]
        except KeyError:
            raise ApiError("not_found", f"no operation {name!r}") from None

    def for_toolsets(self, sets) -> list[Operation]:
        sets = {sets} if isinstance(sets, str) else set(sets)
        return [o for o in self.all() if o.toolset in sets]

    def remove(self, name: str) -> None:
        self._ops.pop(name, None)


REGISTRY = Registry()


def all() -> list[Operation]:                     # noqa: A001 - the registry's own word
    return REGISTRY.all()


def get(name: str) -> Operation:
    return REGISTRY.get(name)


def for_toolsets(sets) -> list[Operation]:
    return REGISTRY.for_toolsets(sets)


def operation(*, name: str | None = None, writes: bool = False, toolset: str = "core", cli: str | None = None,
              route: str | None = None, result: type[pydantic.BaseModel] | None = None, into: Registry | None = None):
    """Register the decorated function as an operation; the name then stands for the Operation (call it with a Ctx
    and arguments, through the pipeline)."""
    def wrap(fn: Callable) -> Operation:
        op_name = name or fn.__name__
        if not NAME.match(op_name):
            raise ValueError(f"operation name {op_name!r}: lowercase letters, digits and _")
        if cli is not None and not CLI.match(cli):
            raise ValueError(f"{op_name}: CLI words {cli!r}: lowercase words separated by one space")
        m = ROUTE.match(route) if route is not None else None
        if route is not None and not m:
            raise ValueError(f"{op_name}: route {route!r} is 'METHOD /path'")
        hints = typing.get_type_hints(fn)
        params = list(inspect.signature(fn).parameters)
        if len(params) != 2:
            raise TypeError(f"{op_name}: an operation is fn(ctx, args)")
        args = hints.get(params[1])
        if not (isinstance(args, type) and issubclass(args, pydantic.BaseModel)):
            raise TypeError(f"{op_name}: annotate `{params[1]}` with a pydantic model")
        res = result
        if res is None and not writes:
            ret = hints.get("return")
            res = ret if isinstance(ret, type) and issubclass(ret, pydantic.BaseModel) else None
        doc = inspect.cleandoc(fn.__doc__ or "")
        if not doc:
            raise ValueError(f"{op_name}: an operation's docstring is its description; write one")
        op = Operation(name=op_name, fn=fn, args=args, input=_input_model(op_name, args, writes), result=res,
                       writes=writes, toolset=toolset, cli=cli, route=(m.group(1), m.group(2)) if m else None, doc=doc)
        return (into or REGISTRY).add(op)
    return wrap
