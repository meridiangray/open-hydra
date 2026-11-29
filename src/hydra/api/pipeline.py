"""api/pipeline.py — the one place a write happens (hydra-docs plans/imports.md §2b, item 3).

**Preview and apply.** A writing operation's function is a planner:

    @operation(name="collection_note", writes=True, toolset="core", cli="collection note")
    def note(ctx: Ctx, args: NoteArgs) -> Plan:
        recs = ...                                   # read what it needs; write nothing
        return Plan(would={"add": 1}, message="note on main", apply=lambda: _write(ctx.root, recs))

It reads, decides, and returns a `Plan`: `would` (what the change is, shown in the preview), `message` (the history
step's message) and `apply` (a function that makes the writes and returns the result). The planner never writes;
every write is inside `apply`, and only this module calls `apply`, only with `confirm`, only under the lock. So
"a preview writes nothing" holds by construction: without `confirm` the pipeline returns
`{preview: true, would, message, lines}` and `apply` is never called. Two functions in one (the planner returns its
apply) keep the plan and the apply on the same reading of the archive, with no state passed between calls.

**With confirm**, in this order:
1. `writelock.hold(root, actor + run)`; a busy lock gives ApiError `busy`.
2. The planner runs again, under the lock, so `apply` works on the archive as it is now.
3. The authored files (what history tracks) are read aside.
4. `apply()` runs. `history.auto` calls inside it take no step of their own.
5. The result is checked against the operation's result model.
6. If files changed: one history step (`history.snapshot`, author `ctx.actor`, message
   `<message> (run <run>, task <task>)`; errors are not swallowed, unlike `history.auto`). Inside a caller's
   `history.hold` none: the caller's one step covers every write it made (the engine flows' apply).
7. If 4–6 fail: the authored files are put back as they were in 3 (files the apply added are removed), and the error
   is raised as ApiError (health-check L1). Nothing is stepped.
8. The lock is released, then `ctx.rebuild()` is called once if files changed (a failing rebuild leaves the step).

Result: `{applied: true, step, changed: [paths], result, rebuild, event}`; `rebuild` is "requested", "failed",
"not_needed" (nothing changed) or "left_to_caller" (no `ctx.rebuild`). `event` is the write's event (the event feed,
api-surface §3, is not built yet: it is returned, not stored).

A write operation called (with confirm) from inside another's `apply` on the same archive runs inline: no lock
again, no step, no rollback of its own; the outer operation's step and rollback cover it.

**Confirm** is read from the validated input (a strict bool: `"true"` is refused) when the caller sent one, else from
`ctx.confirm`, which Ctx only takes as a real bool (health-check M6)."""
from __future__ import annotations

import contextlib
import threading
from dataclasses import dataclass, field
from datetime import timezone
from pathlib import Path
from typing import Any, Callable

import pydantic
import pydantic_core

from hydra.archive import io, layout, writelock
from hydra.archive.history import store as history
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError, from_exception


@dataclass(frozen=True)
class Plan:
    """What a writing operation would do. `apply` makes the writes and returns the result (a model or plain data)."""
    would: Any
    apply: Callable[[], Any] = field(repr=False)
    message: str
    lines: tuple[str, ...] = ()


_active = threading.local()                    # .roots: archives with an apply running on this thread


class _NoStep(Exception):
    """Passed to `history.hold.__exit__` so it takes no step: the pipeline takes it itself."""


@contextlib.contextmanager
def _inner_steps_held(root, message: str, who: str):
    h = history.hold(root, message, who)
    h.__enter__()
    try:
        yield
    finally:
        h.__exit__(_NoStep, _NoStep(), None)


def jsonable(x):
    """Plain JSON data: models dumped, paths and dates as text."""
    return pydantic_core.to_jsonable_python(x, fallback=str)


def _dump(model, out):
    if model is None:
        return jsonable(out)
    if isinstance(out, pydantic.BaseModel) and not isinstance(out, model):
        out = out.model_dump()
    if not isinstance(out, model):
        out = model.model_validate(out)
    return out.model_dump(mode="json")


def _api(e: BaseException) -> ApiError:
    """`e` as an ApiError, keeping the original as its cause."""
    err = from_exception(e)
    if err is not e:
        err.__cause__ = e
    return err


def validate(op, ctx: Ctx, raw) -> tuple[pydantic.BaseModel, Ctx]:
    """The operation's input, validated by its model, and the Ctx with `confirm` taken from it when it was sent."""
    if not isinstance(ctx, Ctx):
        raise ApiError("invalid", "an operation is called with a Ctx first")
    if isinstance(raw, op.args):
        args = raw
    elif raw is None or isinstance(raw, dict):
        try:
            args = op.input.model_validate(raw or {})
        except pydantic.ValidationError as e:
            raise from_exception(e) from None
    else:
        raise ApiError("invalid", f"{op.name}: arguments are an object of named values")
    if op.writes and "confirm" in args.model_fields_set and "confirm" in type(args).model_fields:
        ctx = ctx.replace(confirm=getattr(args, "confirm"))
    return args, ctx


def run(op, ctx: Ctx, raw=None) -> dict:
    """Run operation `op` for `ctx` with arguments `raw` (a dict, or an instance of its args model). Reads return their
    result; writes return a preview, or with confirm the applied change (module docstring)."""
    args, ctx = validate(op, ctx, raw)
    if not op.writes:
        try:
            return _dump(op.result, op.fn(ctx, args))
        except Exception as e:
            raise _api(e)
    if not ctx.confirm:
        plan = _plan(op, ctx, args)
        return {"preview": True, "would": jsonable(plan.would), "message": plan.message, "lines": list(plan.lines)}
    return _apply(op, ctx, args)


def _plan(op, ctx: Ctx, args) -> Plan:
    try:
        plan = op.fn(ctx, args)
    except Exception as e:
        raise _api(e)
    if not isinstance(plan, Plan):
        raise ApiError("refused", f"{op.name}: a writing operation returns a Plan, not {type(plan).__name__}")
    return plan


def _apply(op, ctx: Ctx, args) -> dict:
    root = ctx.root
    if not (root / layout.MANIFEST).is_file():
        raise ApiError("not_found", f"no archive at {root}", "pass the archive folder")
    key = str(root.resolve())
    roots = _active.__dict__.setdefault("roots", [])
    if key in roots:                                       # inside another operation's apply: it steps for both
        plan = _plan(op, ctx, args)
        try:
            return {"applied": True, "step": None, "nested": True, "result": _dump(op.result, plan.apply())}
        except Exception as e:
            raise _api(e)
    try:
        with writelock.hold(root, ctx.holder()):
            plan = _plan(op, ctx, args)
            before = _backup(root)
            roots.append(key)
            try:
                with _inner_steps_held(root, plan.message, ctx.actor):
                    out = plan.apply()
                result = _dump(op.result, out)
                changed = _changed(root, before)
                step = _step(ctx, plan.message) if changed else None
            except BaseException as e:
                unrestored = _rollback(root, before)
                if not isinstance(e, Exception):
                    raise
                err = _api(e)
                err.message += (" (nothing was changed)" if not unrestored else
                                f" (and {len(unrestored)} file(s) could not be put back: {', '.join(unrestored[:5])})")
                err.args = (err.message,)
                raise err
            finally:
                roots.remove(key)
    except writelock.Busy as e:
        raise from_exception(e) from None
    rebuild = "not_needed" if not changed else "left_to_caller" if ctx.rebuild is None else "requested"
    if rebuild == "requested":
        try:
            ctx.rebuild()
        except Exception:
            rebuild = "failed"
    event = {"kind": "write", "op": op.name, "actor": ctx.actor, "run": ctx.run, "task": ctx.task, "step": step,
             "changed": changed, "at": ctx.now()}
    return {"applied": True, "step": step, "changed": changed, "result": result, "rebuild": rebuild, "event": event}


# ---- the authored files: aside, compared, put back -----------------------------------------------------------------

def _backup(root: Path) -> dict[str, tuple]:
    out = {}
    for rel, f in history.tracked(root).items():
        st = f.stat()
        out[rel] = (st.st_size, st.st_mtime_ns, f.read_bytes())
    return out


def _changed(root: Path, before: dict) -> list[str]:
    now = history.tracked(root)
    out = [rel for rel in before if rel not in now]
    for rel, f in now.items():
        old = before.get(rel)
        if old is None:
            out.append(rel)
            continue
        st = f.stat()
        if (st.st_size, st.st_mtime_ns) != old[:2] and f.read_bytes() != old[2]:
            out.append(rel)
    return sorted(out)


def _rollback(root: Path, before: dict) -> list[str]:
    """Put the authored files back as `before` had them. -> the paths that could not be."""
    bad = []
    for rel, f in history.tracked(root).items():
        if rel not in before:
            try:
                f.unlink()
            except OSError:
                bad.append(rel)
    for rel, (_, _, data) in before.items():
        f = root / rel
        try:
            if not f.is_file() or f.read_bytes() != data:
                io.write_atomic(f, data)
        except OSError:
            bad.append(rel)
    return bad


def _step(ctx: Ctx, message: str) -> str | None:
    if not history.enabled(ctx.root) or history.held():
        return None                                  # a caller's `history.hold` takes the one step for all its writes
    where = ", ".join(f"{k} {v}" for k, v in (("run", ctx.run), ("task", ctx.task)) if v)
    text = f"{message} ({where})" if where else message
    when = ctx.clock().astimezone(timezone.utc).isoformat(timespec="seconds")           # as history writes it
    return history.snapshot(ctx.root, text, who=ctx.actor, auto=True, now=when)
