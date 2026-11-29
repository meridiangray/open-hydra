"""Stability audit F2 and F7 (history and pack): history changes take the write lock; stray pages folders are not kept."""
import json
import threading
import time
import zipfile

import pytest

from hydra.archive.history import store as H, read as history_read, branches, savedialog
from hydra.archive import layout, writelock
from hydra.cli import init as hinit
from hydra.cli import pack as hpack

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def write(root, name, recs):
    (root / "collections" / f"{name}.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")


def read(root, name="case"):
    return {r["id"]: r for r in json.loads((root / "collections" / f"{name}.json").read_text(encoding="utf-8"))}


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    write(root, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    H.snapshot(root, "base")
    return root


def change(root, rid, name, message):
    """A writer as the MCP and API do it: under the lock, change the file, then take its step."""
    with writelock.hold(root, "test-writer"):
        recs = read(root)
        recs[rid]["properties"]["name"] = [name]
        write(root, "case", list(recs.values()))
        return H.auto(root, message)


def test_restore_refused_while_another_writer_holds_the_lock(arch, monkeypatch):
    monkeypatch.setattr(writelock, "WAIT", 0.3)
    change(arch, "p1", "Ann One", "amend p1")
    held, go = threading.Event(), threading.Event()

    def writer():
        with writelock.hold(arch, "slow-writer"):
            recs = read(arch)
            recs["p2"]["properties"]["name"] = ["Bo Two"]
            write(arch, "case", list(recs.values()))
            held.set()
            go.wait(5)
            H.auto(arch, "amend p2")

    t = threading.Thread(target=writer)
    t.start()
    held.wait(5)
    try:
        for call in (lambda: savedialog.restore_to(arch, "HEAD~1", who="desktop"),
                     lambda: savedialog.discard(arch, files=["collections/case.json"]),
                     lambda: branches.restore(arch, "HEAD~1"),
                     lambda: branches.switch(arch, "main")):
            with pytest.raises(writelock.Busy) as e:
                call()
            assert e.value.payload["error"] == "busy"
        assert read(arch)["p2"]["properties"]["name"] == ["Bo Two"]       # the writer's file was not touched
    finally:
        go.set()
        t.join()
    assert read(arch)["p2"]["properties"]["name"] == ["Bo Two"]
    assert read(arch)["p1"]["properties"]["name"] == ["Ann One"]
    assert [s["message"] for s in H.log(arch)][:2] == ["amend p2", "amend p1"]


def test_restore_and_amend_in_turn_each_get_one_step(arch):
    change(arch, "p1", "Ann One", "amend p1")                 # HEAD~1 is "base"
    started, go = threading.Event(), threading.Event()
    out, got = {}, {}

    def writer():
        with writelock.hold(arch, "slow-writer"):
            started.set()
            go.wait(5)
            recs = read(arch)
            recs["p2"]["properties"]["name"] = ["Bo Two"]
            write(arch, "case", list(recs.values()))
            out["step"] = H.auto(arch, "amend p2")

    t = threading.Thread(target=writer)
    t.start()
    started.wait(5)
    rt = threading.Thread(target=lambda: got.update(savedialog.restore_to(arch, "HEAD~1", who="desktop")))
    rt.start()
    time.sleep(0.3)                                           # the restore is waiting for the lock
    assert rt.is_alive()
    go.set()
    t.join()
    rt.join(10)
    msgs = [s["message"] for s in H.log(arch)]
    assert msgs[1] == "amend p2" and msgs[0].startswith("Restored to")        # one step each; the restore came after
    assert msgs.count("amend p2") == 1 and "before restore" not in msgs
    assert out["step"] and got["snapshot"] and out["step"] != got["snapshot"]
    # the writer's step kept its change; the restore (HEAD~1 as of its turn) put the files back to the amend of p1
    kept = history_read.records_at(arch, out["step"], "collections/case.json")
    assert kept["p2"]["properties"]["name"] == ["Bo Two"] and kept["p1"]["properties"]["name"] == ["Ann One"]
    assert read(arch)["p2"]["properties"]["name"] == ["Bo Grant"] and read(arch)["p1"]["properties"]["name"] == ["Ann One"]
    assert not H.dirty(arch)


def test_a_caller_that_holds_the_lock_is_not_blocked(arch):
    with writelock.hold(arch, "caller"):
        write(arch, "case", [P("p1", "Person", name="Changed")])
        got = savedialog.restore_to(arch, "HEAD")
    assert got["changed"] == ["collections/case.json"]
    assert read(arch)["p1"]["properties"]["name"] == ["Ann Lee"]


def test_snapshot_leaves_out_stray_pages_folders(arch):
    for d in (".parsed", ".parsed.new-123", ".parsed.old-123"):
        (arch / layout.UNIVERSE_DIR / d).mkdir(parents=True, exist_ok=True)
        (arch / layout.UNIVERSE_DIR / d / "pages.jsonl").write_text("{}\n", encoding="utf-8")
    (arch / layout.UNIVERSE_DIR / "decisions.yaml").write_text("a: 1\n", encoding="utf-8")
    files = H.tracked(arch)
    assert "universe/decisions.yaml" in files
    assert not [f for f in files if ".parsed" in f]
    sid = H.snapshot(arch, "with strays")
    assert not [f for f in H.snap(arch, sid)["files"] if ".parsed" in f]


@pytest.mark.parametrize("with_parsed", [True, False])
def test_pack_leaves_out_stray_pages_folders(arch, tmp_path, with_parsed):
    (arch / layout.BUILD_YAML).parent.mkdir(parents=True, exist_ok=True)
    (arch / layout.BUILD_YAML).write_text("x: 1\n", encoding="utf-8")
    for d in (".parsed", ".parsed.new-123", ".parsed.old-123"):
        (arch / layout.UNIVERSE_DIR / d).mkdir(parents=True, exist_ok=True)
        (arch / layout.UNIVERSE_DIR / d / "pages.jsonl").write_text("{}\n", encoding="utf-8")
    out, _, _ = hpack.pack(arch, tmp_path / "p.hydra", with_parsed=with_parsed)
    names = zipfile.ZipFile(out).namelist()
    assert not [n for n in names if ".parsed.new-" in n or ".parsed.old-" in n]
    assert any(n.startswith("universe/.parsed/") for n in names) == with_parsed
