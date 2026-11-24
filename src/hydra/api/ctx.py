"""api/ctx.py — who is calling an operation, on which archive, and whether the write is confirmed.

    ctx = Ctx(root, actor="agent:claude-code", run="mcp#k3f9", task="T12", confirm=False)

Every operation takes a Ctx first: no globals, no current directory, no printing. Fields:

- `root`: the archive folder (a Path).
- `actor`: who acts, written as the history step's author: `person`, `cli`, `agent:<client>` (an MCP client's name,
  lowercased) or `tool:<name>` (`enrich`, `portrait`).
- `run`, `task`: the session (`mcp#k3f9`, a window id) and the checked-out task, or None; they go in the step.
- `confirm`: True applies a write; False (the default) previews it. Only a real bool is taken: `"true"` is refused
  (health-check M6). Front ends set it from the operation's validated input model, never from a raw value.
- `clock`: what "now" is (a callable giving an aware datetime); tests pass a fixed one.
- `rebuild`: called once after a write that changed files (the desktop passes its `Rebuilder.request`; the CLI and
  MCP a build of their own), or None to leave the rebuild to the caller."""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from hydra.api.errors import ApiError

ACTOR = re.compile(r"^(person|cli|(agent|tool):[a-z0-9][a-z0-9._-]{0,63})$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Ctx:
    root: Path
    actor: str = "cli"
    run: str | None = None
    task: str | None = None
    confirm: bool = False
    clock: Callable[[], datetime] = field(default=utcnow, repr=False)
    rebuild: Callable[[], object] | None = field(default=None, repr=False)

    def __post_init__(self):
        if not isinstance(self.root, (str, Path)) or not str(self.root):
            raise ApiError("invalid", "ctx.root: an archive folder is needed")
        object.__setattr__(self, "root", Path(self.root))
        if not isinstance(self.actor, str) or not ACTOR.match(self.actor):
            raise ApiError("invalid", f"ctx.actor: {self.actor!r} is not person, cli, agent:<client> or tool:<name>")
        if type(self.confirm) is not bool:
            raise ApiError("invalid", f"ctx.confirm: {self.confirm!r} is not true or false")
        for name in ("run", "task"):
            v = getattr(self, name)
            if v is not None and (not isinstance(v, str) or not v.strip() or "\n" in v):
                raise ApiError("invalid", f"ctx.{name}: {v!r} is not a one-line name")

    def now(self) -> str:
        """The clock's time, ISO 8601 in UTC to the second (`2026-11-23T10:00:00Z`)."""
        return self.clock().astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    def holder(self) -> str:
        """The write lock's holder name: the actor, and the run when there is one."""
        return f"{self.actor} {self.run}" if self.run else self.actor

    def replace(self, **changes) -> "Ctx":
        return dataclasses.replace(self, **changes)
