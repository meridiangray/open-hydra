"""api/cli.py — `hydra-ctl` subcommands from the registry (argparse from each operation's input model).

    parser = build_parser()                         # every operation with `cli=` words, as nested subcommands
    main(["records", "amend", "ARCHIVE", "--collection", "people", "--confirm"])

Each command takes the archive folder first, then one `--option` per field of the operation's input model
(`snake_case` -> `--kebab-case`): text and numbers as given, a list as several values, a choice from a Literal or
Enum, true/false as `--x` / `--no-x`, and anything else (objects, lists of objects) as one JSON value. A write has
`--confirm`; without it the command prints the preview. Only options given are passed, so the model's defaults
apply, and the values are validated by the same model as at every other door. The output is the operation's JSON; an
error is `SystemExit("hydra: <why>. <do>")`, which `hydra.cli.run` prints styled."""
from __future__ import annotations

import argparse
import enum
import json
import types
import typing
from pathlib import Path

from hydra.api import registry as _registry
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError

_SCALARS = (str, int, float)


def _unwrap(tp):
    """X from Optional[X] / X | None; anything else as it is."""
    if typing.get_origin(tp) in (typing.Union, types.UnionType):
        rest = [a for a in typing.get_args(tp) if a is not type(None)]
        if len(rest) == 1:
            return rest[0]
    return tp


def _json(text: str):
    try:
        return json.loads(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"not valid JSON ({e})") from None


def add_arguments(parser: argparse.ArgumentParser, model) -> None:
    """One option per field of the pydantic model `model`."""
    for name, f in model.model_fields.items():
        flag = "--" + name.replace("_", "-")
        tp = _unwrap(f.annotation)
        origin = typing.get_origin(tp)
        kw: dict = {"dest": name, "help": f.description, "default": None}
        if f.is_required():
            kw["required"] = True
        if tp is bool:
            kw["action"] = argparse.BooleanOptionalAction
            kw.pop("required", None)
        elif origin is typing.Literal:
            kw.update(choices=list(typing.get_args(tp)))
        elif isinstance(tp, type) and issubclass(tp, enum.Enum):
            kw.update(choices=[m.value for m in tp])
        elif tp in _SCALARS:
            kw["type"] = tp
        elif origin in (list, set, tuple) and all(a in _SCALARS for a in typing.get_args(tp)[:1]):
            kw.update(nargs="*", type=(typing.get_args(tp) or (str,))[0])
        else:
            kw.update(type=_json, metavar="JSON")
        parser.add_argument(flag, **kw)


def build_parser(prog: str = "hydra-ctl", registry=None) -> argparse.ArgumentParser:
    """A parser with one subcommand per operation that has `cli=` words (nested: `records amend`)."""
    reg = registry or _registry.REGISTRY
    top = argparse.ArgumentParser(prog=prog)
    groups: dict[tuple, argparse._SubParsersAction] = {(): top.add_subparsers(dest="_cmd0", required=True)}
    made: dict[tuple, argparse.ArgumentParser] = {}
    for op in reg.all():
        if not op.cli:
            continue
        words = tuple(op.cli.split())
        for i in range(1, len(words)):                   # the group words: `records` of `records amend`
            head = words[:i]
            if head not in groups:
                if head in made:
                    raise ValueError(f"{op.name}: {' '.join(head)!r} is already a command of its own")
                p = groups[head[:-1]].add_parser(head[-1])
                made[head] = p
                groups[head] = p.add_subparsers(dest=f"_cmd{i}", required=True)
        if words in made:
            raise ValueError(f"{op.name}: {op.cli!r} is already a group of commands")
        p = groups[words[:-1]].add_parser(words[-1], help=op.summary, description=op.doc)
        p.add_argument("archive", help="the archive folder")
        add_arguments(p, op.input)
        p.set_defaults(_op=op.name)
        made[words] = p
    return top


def main(argv: list[str], *, registry=None, ctx_for=None, say=print) -> int:
    """Parse `argv`, run the operation, print its JSON. `ctx_for(archive_path)` builds the Ctx (default: actor
    `cli`)."""
    reg = registry or _registry.REGISTRY
    ns = vars(build_parser(registry=reg).parse_args(argv))
    op = reg.get(ns.pop("_op"))
    root = ns.pop("archive")
    raw = {k: v for k, v in ns.items() if not k.startswith("_cmd") and v is not None}
    try:
        ctx = ctx_for(root) if ctx_for else Ctx(Path(root), actor="cli")
        out = op(ctx, raw)
    except ApiError as e:
        raise SystemExit(f"hydra: {'busy: ' if e.code == 'busy' else ''}{e.message}. {e.hint}") from None
    say(json.dumps(out, indent=1, ensure_ascii=False))
    return 0
