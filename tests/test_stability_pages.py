"""Stability audit fixes F1, F3, F4, F7 (hydra-docs plans/stability-audit.md): the pages build fingerprints what it reads
and takes the write lock; large files are judged by their bytes; a killed swap's folders are cleared."""
import json
import os
import shutil
import threading
from pathlib import Path

import pytest

import test_fold as t  # noqa: E402
from hydra.build import run as build, freshness  # noqa: E402
from hydra.archive import layout, writelock, yamlcache  # noqa: E402
from hydra.universe import build as ubuild, layer, pages as pages_mod  # noqa: E402
from _template import copy_template  # noqa: E402

NOW = "2026-01-01T00:00:00+00:00"


def _archive(dest: Path) -> Path:
    copy_template(dest)
    for f in t.DEMO.glob("*.json"):
        shutil.copy(f, dest / layout.COLLECTIONS_DIR / f.name)
    return dest


def _universe(tmp_path) -> Path:
    root = _archive(tmp_path / "arch")
    layer.init(root, "Test")
    build.build_archive(root, now=NOW)
    ubuild.build(root, now=NOW)
    return root


def _same_size_edit(f: Path, old: bytes, new: bytes) -> None:
    """Change bytes in place, keep the size, and put the old mtime back."""
    assert len(old) == len(new)
    st = os.stat(f)
    data = f.read_bytes()
    assert old in data
    f.write_bytes(data.replace(old, new, 1))
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert (os.stat(f).st_size, os.stat(f).st_mtime_ns) == (st.st_size, st.st_mtime_ns)


# ---- F3: files over 1 MB -----------------------------------------------------------------------------------

def test_a_same_size_edit_with_the_mtime_restored_to_a_large_collection_is_seen(tmp_path):
    root = _archive(tmp_path / "arch")
    rows = [{"id": f"bulk-{i:05d}", "schema": "Person", "properties": {"name": [f"Bulk Person {i:05d}"],
                                                                      "notes": ["x" * 200]}} for i in range(5000)]
    big = root / layout.COLLECTIONS_DIR / "bulk.json"
    big.write_text(json.dumps(rows), encoding="utf-8")
    assert big.stat().st_size > yamlcache.HASH_MAX
    build.build_archive(root, now=NOW)
    assert freshness.up_to_date(root)
    before = freshness.fingerprint(root)
    _same_size_edit(big, b"Bulk Person 00007", b"Bulk Persun 00007")
    assert not freshness.up_to_date(root)
    assert freshness.changed_inputs(before, freshness.fingerprint(root)) == ["collections/bulk.json"]


@pytest.mark.skipif(os.name == "nt", reason="Windows has no ctime to trust: it reads the bytes each time")
def test_a_kept_hash_is_reused_until_the_inode_is_touched(tmp_path, monkeypatch):
    monkeypatch.setattr(freshness, "_RACY_NS", -1)                 # keep hashes at once (a real file waits 2 s)
    monkeypatch.setattr(freshness, "_HASHES", {})
    reads = []
    real = yamlcache.hash_file
    monkeypatch.setattr(yamlcache, "hash_file", lambda p: reads.append(p) or real(p))
    f = tmp_path / "a.json"
    f.write_bytes(b'{"name": "Ann Lee"}')
    first = freshness.file_hash(f)
    assert freshness.file_hash(f) == first and len(reads) == 1     # not read again
    _same_size_edit(f, b"Ann Lee", b"Ann Lea")                     # size and mtime restored; the ctime moved
    assert freshness.file_hash(f) != first and len(reads) == 2


def test_a_recently_changed_file_is_read_each_time(tmp_path, monkeypatch):
    monkeypatch.setattr(freshness, "_HASHES", {})
    f = tmp_path / "a.json"
    f.write_bytes(b'{"name": "Ann Lee"}')
    freshness.file_hash(f)
    assert freshness._HASHES == {}                                 # changed a moment ago: nothing kept


def test_yamlcache_sees_a_same_size_edit_to_a_large_file(tmp_path):
    root = _archive(tmp_path / "arch")
    f = root / layout.RULES_DIR / "big.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x: " + "a" * (yamlcache.HASH_MAX + 1) + "\n", encoding="utf-8")
    assert yamlcache.load(f)["x"].startswith("aaaa")
    _same_size_edit(f, b"x: aaaa", b"x: bbbb")
    assert yamlcache.load(f)["x"].startswith("bbbb")


# ---- F4: pages-only inputs ---------------------------------------------------------------------------------

def test_pages_are_current_after_their_build(tmp_path):
    root = _universe(tmp_path)
    assert ubuild.pages_current(root)
    assert json.loads((root / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))["pages_inputs"]


def test_an_edit_to_universe_yaml_with_the_mtime_restored_is_seen(tmp_path):
    root = _universe(tmp_path)
    assert ubuild.pages_current(root)
    _same_size_edit(root / layout.UNIVERSE_MANIFEST, b"title: Test", b"title: Tent")
    assert not ubuild.pages_current(root)
    ubuild.build(root, now=NOW)
    assert ubuild.pages_current(root)
    assert json.loads((root / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))["title"] == "Tent"


def test_the_pages_fingerprint_does_not_depend_on_where_the_archive_is(tmp_path):
    root = _universe(tmp_path)
    copy = tmp_path / "copy"
    shutil.copytree(root, copy)
    assert freshness.content_digest(ubuild.pages_inputs(root)) == freshness.content_digest(ubuild.pages_inputs(copy))
    assert not any(str(root) in name for name in ubuild.pages_inputs(root))


def test_a_canon_only_build_does_not_leave_pages_current(tmp_path):
    root = _universe(tmp_path)
    ubuild.build(root, pages=False, now=NOW)
    assert not ubuild.pages_current(root)


# ---- F1: an input that moves while the pages build runs ----------------------------------------------------

def _slow_pages(monkeypatch, during):
    """Run `during()` after the pages build has read its inputs and before it writes (the audit's ubuild_slow.py)."""
    real = pages_mod.build_pages

    def slow(*a, **kw):
        out = real(*a, **kw)
        during()
        return out

    monkeypatch.setattr(pages_mod, "build_pages", slow)


def test_a_write_that_lands_during_a_pages_build_leaves_the_pages_stale(tmp_path, monkeypatch):
    root = _universe(tmp_path)
    f = sorted((root / layout.COLLECTIONS_DIR).glob("*.json"))[0]

    def amend():                                                  # a writer that got in (here: the build's own thread)
        recs = json.loads(f.read_text(encoding="utf-8"))
        recs[0].setdefault("properties", {})["notes"] = ["stability audit writer"]
        f.write_text(json.dumps(recs), encoding="utf-8")
        build.build_archive(root, now=NOW)
    _slow_pages(monkeypatch, amend)
    ubuild.build(root, now=NOW)
    monkeypatch.undo()
    assert not ubuild.pages_current(root)
    ubuild.build(root, now=NOW)
    assert ubuild.pages_current(root)


def test_a_pages_build_holds_the_write_lock_while_it_runs(tmp_path, monkeypatch):
    root = _universe(tmp_path)
    seen = {}

    def other_writer():
        def run():
            try:
                with writelock.hold(root, "amend", wait=0.3):
                    seen["got"] = True
            except writelock.Busy as e:
                seen["busy"] = e.payload["error"]
        th = threading.Thread(target=run)
        th.start()
        th.join()
        seen["status"] = writelock.status(root)

    _slow_pages(monkeypatch, other_writer)
    ubuild.build(root, now=NOW)
    assert seen.get("busy") == "busy" and "got" not in seen
    assert seen["status"] is not None
    assert writelock.status(root) is None                          # released afterwards


def test_a_pages_build_under_a_held_lock_does_not_wait_for_it(tmp_path):
    root = _universe(tmp_path)
    with writelock.hold(root, "amend"):                           # a locked amend that rebuilds
        old = writelock.WAIT
        writelock.WAIT = 0.2
        try:
            ubuild.build(root, now=NOW)
        finally:
            writelock.WAIT = old
    assert ubuild.pages_current(root)


# ---- F7: swap folders left by a killed build ---------------------------------------------------------------

def _dead_pid() -> int:
    pid = 4_000_000
    while writelock.alive(pid):
        pid -= 1
    return pid


def test_a_dead_pids_swap_folders_are_removed_and_a_live_ones_are_not(tmp_path):
    root = _universe(tmp_path)
    parent = (root / layout.UNIVERSE_PARSED).parent
    dead, live = _dead_pid(), os.getppid()
    assert writelock.alive(live)
    made = [parent / f".parsed.old-{dead}", parent / f".parsed.new-{dead}",
            parent / f".parsed.old-{live}", parent / f".parsed.new-{live}"]
    for d in made:
        d.mkdir()
        (d / "canon.jsonl").write_text("{}\n", encoding="utf-8")
    ubuild.build(root, now=NOW)
    assert [d.exists() for d in made] == [False, False, True, True]
    assert (root / layout.UNIVERSE_PARSED / "pages.jsonl").is_file()
