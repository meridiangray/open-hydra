"""Test-only operations for the hydra.api skeleton (I2a): a read and a write on a scratch archive, registered in a
registry of their own so they never reach the shared one (hydra-mcp's tool list, the CLI)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field

from hydra.archive import io, layout, writelock
from hydra.archive.history import store as history
from hydra.api import Ctx, Plan, Registry, operation
from hydra.cli import init as hinit

OPS = Registry()
SEEN: dict = {}                                  # what the operations saw while they ran (the lock, calls)


class CountArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collection: str = Field("notes", description="the collection to count")


class CountResult(BaseModel):
    collection: str
    records: int


class NoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(description="the note's text")
    collection: str = "notes"
    tags: list[str] = []
    kind: Literal["note", "todo"] = "note"
    fail: Literal["", "apply", "after_write"] = ""
    inner_auto: bool = False
    nested: bool = False


class NoteResult(BaseModel):
    id: str
    records: int


def notes_path(root, collection="notes"):
    return root / layout.COLLECTIONS_DIR / f"{collection}.json"


@operation(name="test_count", toolset="test", cli="test count", route="GET /test/count", into=OPS)
def count_op(ctx: Ctx, args: CountArgs) -> CountResult:
    """Count the records of a collection.

    Reads only."""
    return CountResult(collection=args.collection, records=len(io.read_json(notes_path(ctx.root, args.collection), [])))


@operation(name="test_note", writes=True, toolset="test", cli="test note", route="POST /test/note", result=NoteResult,
           into=OPS)
def note_op(ctx: Ctx, args: NoteArgs) -> Plan:
    """Add a note record to a collection."""
    f = notes_path(ctx.root, args.collection)
    recs = io.read_json(f, [])
    rec = {"id": f"n{len(recs) + 1}", "schema": "Note", "properties": {"description": [args.text]}}

    def apply():
        SEEN["lock"] = writelock.status(ctx.root)
        SEEN["applies"] = SEEN.get("applies", 0) + 1
        io.write_json(f, recs + [rec])
        if args.inner_auto:                                # legacy code inside an apply takes its own step today
            history.auto(ctx.root, "inner step")
        if args.nested:
            OPS.get("test_note")(ctx, {"text": args.text + " (inner)", "collection": "inner"})
        if args.fail == "after_write":
            (ctx.root / layout.COLLECTIONS_DIR / "stray.json").write_text("[]\n", encoding="utf-8")
            raise ValueError("the second file could not be written")
        if args.fail == "apply":
            return {"id": rec["id"]}                       # missing `records`: the result model refuses it
        return NoteResult(id=rec["id"], records=len(recs) + 1)
    return Plan(would={"add": [rec], "collection": args.collection}, message=f"note on {args.collection}",
                apply=apply, lines=(f"add {rec['id']} to {args.collection}",))


def fixed_clock():
    return datetime(2026, 11, 23, 10, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    history.snapshot(root, "start", force=True)
    SEEN.clear()
    return root


def tree(root) -> dict:
    """Every file under the archive (derived and internal ones too) with its bytes."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
