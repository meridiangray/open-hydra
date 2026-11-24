"""api/hooks.py — what a front end hears after the record and source functions wrote something.

    hooks.on("source", "mcp", lambda root, source_id, note="": ...)     # a source was kept or cited
    hooks.on("log", "mcp", lambda root, message: ...)                   # one line for the session's task log
    hooks.emit("log", root, "save people: 3 records")

hydra-mcp listens (its checked-out task logs each save, amend and kept source); in a process where nothing listens,
`emit` does nothing. A listener's own failure is swallowed: a log line never undoes a write. Listeners are keyed by
name, so registering the same name again replaces it."""
from __future__ import annotations

from typing import Callable

KINDS = ("source", "log")
_LISTENERS: dict[str, dict[str, Callable]] = {k: {} for k in KINDS}


def on(kind: str, name: str, fn: Callable) -> None:
    if kind not in KINDS:
        raise ValueError(f"no hook kind {kind!r}; one of {', '.join(KINDS)}")
    _LISTENERS[kind][name] = fn


def off(kind: str, name: str) -> None:
    _LISTENERS.get(kind, {}).pop(name, None)


def emit(kind: str, root, *args, **kw) -> None:
    for fn in list(_LISTENERS.get(kind, {}).values()):
        try:
            fn(root, *args, **kw)
        except Exception:
            pass
