"""B358 identity: H-table writers promote from a current build, the table is written whole and under the lock,
and a failed geo step leaves the old build current."""
import threading

import pytest

import test_build_safety as tb  # noqa: E402
from hydra.archive import layout, writelock  # noqa: E402
from hydra.geo import located  # noqa: E402
from hydra.universe import build as ubuild, review, table  # noqa: E402


def _stale(root):
    (root / "wiki.yaml").write_text("title: Changed\n", encoding="utf-8")


def _a_body(parsed):
    import json
    rows = [json.loads(l) for l in (parsed / "canon.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows[0]["body"]


def test_table_save_is_atomic_and_waits_for_the_lock(tmp_path):
    root = tmp_path / "arch"
    root.mkdir()
    rows = {"abcdefghjkmn": {"h": "H-p0-abcdefghjkmn", "anchor": "self/x", "members": ["self/x"], "seq": 1}}
    started, done = threading.Event(), threading.Event()

    def other():
        started.set()
        table.save(root, rows)
        done.set()

    with writelock.hold(root):
        t = threading.Thread(target=other)
        t.start()
        started.wait(2)
        assert not done.wait(0.3)                       # another thread's save waits for the held lock
    t.join(10)
    assert done.is_set() and "abcdefghjkmn" in table.load(root)
    assert not [p for p in (root / layout.CANON).parent.iterdir() if p.name.endswith(".part")]


def test_a_failed_geo_step_leaves_the_old_build_current(tmp_path, monkeypatch):
    root, parsed = tb._universe(tmp_path)
    before = {p.relative_to(parsed).as_posix(): p.read_bytes() for p in parsed.rglob("*") if p.is_file()}

    def boom(*a, **kw):
        raise RuntimeError("geo failed")

    monkeypatch.setattr(located, "compute", boom)
    with pytest.raises(RuntimeError):
        ubuild.build(root, now=tb.NOW)
    after = {p.relative_to(parsed).as_posix(): p.read_bytes() for p in parsed.rglob("*") if p.is_file()}
    assert after == before
