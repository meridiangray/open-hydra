"""hydra.api's write pipeline on a scratch archive (plans/imports.md §3 I2a): a preview writes nothing; confirm takes
the lock, writes one history step and requests a build; a busy lock gives `busy`; a failed apply is put back."""
import json
import os
import time

import pydantic
import pytest

from api_testops import OPS, SEEN, arch, fixed_clock, notes_path, tree  # noqa: F401 (arch is a fixture)
from hydra.archive import writelock
from hydra.archive.history import store as history
from hydra.api import ApiError, Ctx, Plan, Registry, from_exception, operation


def ctx_for(root, **kw):
    return Ctx(root, actor=kw.pop("actor", "agent:test-client"), run=kw.pop("run", "mcp#k3f9"), task=kw.pop("task", "T12"),
               clock=fixed_clock, **kw)


def steps(root):
    return [s["id"] for s in history.log(root, limit=500)]


# ---- reads ----------------------------------------------------------------------------------------------------------

def test_a_read_returns_its_validated_result(arch):
    assert OPS.get("test_count")(ctx_for(arch), {}) == {"collection": "notes", "records": 0}
    with pytest.raises(ApiError) as e:
        OPS.get("test_count")(ctx_for(arch), {"collection": 3, "extra": 1})
    assert e.value.code == "invalid" and "collection" in e.value.message and "extra" in e.value.message


# ---- preview --------------------------------------------------------------------------------------------------------

def test_a_preview_writes_nothing(arch):
    before, top = tree(arch), steps(arch)
    calls = []
    out = OPS.get("test_note")(ctx_for(arch, rebuild=lambda: calls.append(1)), {"text": "hello"})
    assert out["preview"] is True and out["would"]["add"][0]["properties"]["description"] == ["hello"]
    assert out["message"] == "note on notes" and out["lines"] == ["add n1 to notes"]
    assert tree(arch) == before and steps(arch) == top and not calls and "applies" not in SEEN
    assert not writelock.path(arch).exists()


# ---- confirm --------------------------------------------------------------------------------------------------------

def test_confirm_locks_applies_steps_once_and_requests_a_build(arch):
    top = steps(arch)
    calls = []
    out = OPS.get("test_note")(ctx_for(arch, confirm=True, rebuild=lambda: calls.append(1)), {"text": "hello"})
    assert out["applied"] is True and out["result"] == {"id": "n1", "records": 1}
    assert SEEN["lock"]["holder"] == "agent:test-client mcp#k3f9"                    # the lock was held during apply
    assert not writelock.path(arch).exists()                                         # and released after
    assert json.loads(notes_path(arch).read_text(encoding="utf-8"))[0]["id"] == "n1"
    now = steps(arch)
    assert len(now) == len(top) + 1 and out["step"] == now[0]                        # exactly one step
    head = history.log(arch, limit=1)[0]
    assert head["author"] == "agent:test-client" and head["message"] == "note on notes (run mcp#k3f9, task T12)"
    assert out["changed"] == ["collections/notes.json"]
    assert calls == [1] and out["rebuild"] == "requested"
    assert out["event"] == {"kind": "write", "op": "test_note", "actor": "agent:test-client", "run": "mcp#k3f9",
                            "task": "T12", "step": out["step"], "changed": ["collections/notes.json"],
                            "at": "2026-11-23T10:00:00Z"}


def test_inner_auto_steps_fold_into_the_one_step(arch):
    top = steps(arch)
    out = OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "x", "inner_auto": True})
    assert len(steps(arch)) == len(top) + 1 and out["rebuild"] == "left_to_caller"


def test_a_nested_write_is_covered_by_the_outer_step(arch):
    top = steps(arch)
    out = OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "x", "nested": True})
    assert len(steps(arch)) == len(top) + 1
    assert out["changed"] == ["collections/inner.json", "collections/notes.json"] and SEEN["applies"] == 2


def test_no_change_no_step_no_build(arch):
    reg = Registry()

    class A(pydantic.BaseModel):
        pass

    @operation(name="noop", writes=True, into=reg)
    def noop(ctx: Ctx, args: A) -> Plan:
        """Change nothing."""
        return Plan(would={}, message="nothing", apply=lambda: {"ok": True})
    calls, top = [], steps(arch)
    out = noop(ctx_for(arch, confirm=True, rebuild=lambda: calls.append(1)))
    assert out["step"] is None and out["changed"] == [] and out["rebuild"] == "not_needed" and not calls
    assert steps(arch) == top and out["result"] == {"ok": True}


def test_a_failing_rebuild_keeps_the_step(arch):
    def boom():
        raise RuntimeError("no build today")
    out = OPS.get("test_note")(ctx_for(arch, confirm=True, rebuild=boom), {"text": "x"})
    assert out["applied"] and out["step"] and out["rebuild"] == "failed"


# ---- confirm is a real bool (M6) -------------------------------------------------------------------------------------

def test_confirm_must_be_a_real_bool(arch):
    before = tree(arch)
    for bad in ("true", 1, "yes"):
        with pytest.raises(ApiError) as e:
            OPS.get("test_note")(ctx_for(arch), {"text": "x", "confirm": bad})
        assert e.value.code == "invalid" and "confirm" in e.value.message
        with pytest.raises(ApiError):
            ctx_for(arch, confirm=bad)
    assert tree(arch) == before
    assert OPS.get("test_note")(ctx_for(arch), {"text": "x", "confirm": False})["preview"]
    assert OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "x", "confirm": False})["preview"]   # sent wins
    assert OPS.get("test_note")(ctx_for(arch), {"text": "x", "confirm": True})["applied"]


# ---- busy -----------------------------------------------------------------------------------------------------------

def test_a_busy_lock_gives_busy_and_writes_nothing(arch, monkeypatch):
    monkeypatch.setattr(writelock, "WAIT", 0.3)
    p = writelock.path(arch)
    p.write_text(json.dumps({"holder": "far·0001", "pid": 1, "since": "2026-11-23T09:59:00Z",
                             "host": "wsl:Other:box", "token": "x" * 32, "beat": 1.0}), encoding="utf-8")
    os.utime(p, (time.time(), time.time()))
    before = {k: v for k, v in tree(arch).items() if not k.endswith("write.lock")}
    with pytest.raises(ApiError) as e:
        OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "x"})
    assert e.value.code == "busy" and "far·0001 is writing" in e.value.message and e.value.hint == "try again"
    assert {k: v for k, v in tree(arch).items() if not k.endswith("write.lock")} == before
    assert "applies" not in SEEN


# ---- rollback (L1) --------------------------------------------------------------------------------------------------

def test_a_failed_apply_puts_the_files_back(arch):
    OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "first"})
    before, top = tree(arch), steps(arch)
    with pytest.raises(ApiError) as e:
        OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "second", "fail": "after_write"})
    assert e.value.code == "invalid" and "could not be written" in e.value.message and "nothing was changed" in e.value.message
    assert not (arch / "collections" / "stray.json").exists()
    assert notes_path(arch).read_bytes() == before["collections/notes.json"]
    assert steps(arch) == top and not writelock.path(arch).exists()


def test_a_result_the_model_refuses_is_put_back(arch):
    before, top = tree(arch), steps(arch)
    with pytest.raises(ApiError) as e:
        OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "x", "fail": "apply"})
    assert e.value.code == "invalid" and "records" in e.value.message
    assert not notes_path(arch).exists() and steps(arch) == top
    assert {k for k in tree(arch) if not k.startswith(".hydra/")} == {k for k in before if not k.startswith(".hydra/")}


def test_a_failed_step_puts_the_files_back(arch, monkeypatch):
    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(history, "snapshot", broken)
    with pytest.raises(ApiError) as e:
        OPS.get("test_note")(ctx_for(arch, confirm=True), {"text": "x"})
    assert "disk full" in e.value.message and not notes_path(arch).exists()


# ---- the registry ---------------------------------------------------------------------------------------------------

def test_the_registry_checks_definitions():
    reg = Registry()

    class WithConfirm(pydantic.BaseModel):
        confirm: bool = False

    class A(pydantic.BaseModel):
        x: int = 0

    with pytest.raises(ValueError, match="confirm"):
        @operation(name="bad", writes=True, into=reg)
        def bad(ctx: Ctx, args: WithConfirm) -> Plan:
            """Doc."""
    with pytest.raises(ValueError, match="docstring"):
        @operation(name="nodoc", into=reg)
        def nodoc(ctx: Ctx, args: A):
            pass
    with pytest.raises(TypeError, match="pydantic"):
        @operation(name="untyped", into=reg)
        def untyped(ctx, args):
            """Doc."""

    @operation(name="one", toolset="geo", cli="geo one", into=reg)
    def one(ctx: Ctx, args: A):
        """Doc."""
    with pytest.raises(ValueError, match="already defined"):
        @operation(name="one", into=reg)
        def other(ctx: Ctx, args: A):
            """Doc."""
    with pytest.raises(ValueError, match="taken"):
        @operation(name="two", cli="geo one", into=reg)
        def two(ctx: Ctx, args: A):
            """Doc."""
    assert [o.name for o in reg.for_toolsets(["geo"])] == ["one"] and reg.for_toolsets("core") == []
    with pytest.raises(ApiError) as e:
        reg.get("missing")
    assert e.value.code == "not_found"


def test_the_shared_registry_holds_no_test_operations():
    from hydra.api import registry
    assert not [o for o in registry.all() if o.name.startswith("test_")]


# ---- errors ---------------------------------------------------------------------------------------------------------

def test_todays_exceptions_map_to_codes():
    class IngestError(ValueError):
        def __init__(self, *a, kind=None):
            super().__init__(*a)
            self.kind = kind or type(self).__name__

    class OpError(ValueError):
        def __init__(self, error, why, do):
            super().__init__(f"{error}: {why}")
            self.error, self.why, self.do = error, why, do

    class TaskError(ValueError):
        pass

    class NotFound(LookupError):
        candidates = [{"h": "H-1"}]

    busy = writelock.Busy({"error": "busy", "why": "x is writing since now", "do": "try again"})
    cases = [
        (busy, "busy", "x is writing since now"),
        (SystemExit("hydra: busy: x is writing. try again"), "busy", "x is writing"),
        (SystemExit("hydra: no snapshot, branch or tag 'z'"), "not_found", "no snapshot, branch or tag 'z'"),
        (SystemExit("hydra: archive is read-only"), "refused", "archive is read-only"),
        (SystemExit(2), "refused", "stopped (exit 2)"),
        (IngestError("batch has 2 errors"), "invalid", "batch has 2 errors"),
        (IngestError("no task 'T9'", kind="TaskError"), "not_found", "no task 'T9'"),
        (OpError("not_found", "no collection 'x'", "list them"), "not_found", "no collection 'x'"),
        (OpError("conflict", "name taken", "pick another"), "refused", "name taken"),
        (TaskError("no task 'T9'"), "not_found", "no task 'T9'"),
        (TaskError("held by a·0001"), "refused", "held by a·0001"),
        (NotFound("nothing"), "not_found", "nothing"),
        (KeyError("k"), "refused", "KeyError: 'k'"),
        (ValueError("bad"), "invalid", "bad"),
    ]
    for exc, code, message in cases:
        got = from_exception(exc)
        assert (got.code, got.message) == (code, message), exc
    assert from_exception(NotFound("n")).payload == {"candidates": [{"h": "H-1"}]}
    assert from_exception(OpError("x", "y", "do this")).hint == "do this"
    e = ApiError("busy", "x is writing")
    assert e.as_dict() == {"error": "busy", "why": "x is writing", "do": "try again"} and e.status == 423
    with pytest.raises(ValueError):
        ApiError("oops", "no such code")


def test_ctx_checks_its_fields(tmp_path):
    for actor in ("person", "cli", "agent:claude-code", "tool:enrich"):
        assert Ctx(tmp_path, actor=actor).actor == actor
    for bad in ("agent:", "Person", "agent:Has Space", "", None):
        with pytest.raises(ApiError):
            Ctx(tmp_path, actor=bad)
    with pytest.raises(ApiError):
        Ctx(tmp_path, run="two\nlines")
    c = Ctx(str(tmp_path), clock=fixed_clock)
    assert c.now() == "2026-11-23T10:00:00Z" and c.holder() == "cli" and c.replace(run="r").holder() == "cli r"
