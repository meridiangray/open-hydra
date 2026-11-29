"""history: the one-walk snapshot and the stat index (.hydra/history/index.json)."""
import json
import os
import time
from pathlib import Path

import pytest

from hydra.archive import layout
from hydra.archive.history import store as H
from hydra.cli import init as hinit

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: [v] for k, v in p.items()}}


def write(root, name, recs):
    (root / "collections" / f"{name}.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")


def age(root, seconds=60):
    """Make every file old enough for the index to trust it."""
    t = time.time() - seconds
    for p in root.rglob("*"):
        if p.is_file():
            os.utime(p, (t, t))


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    write(root, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    write(root, "more", [P("p3", "Person", name="Cy Day")])
    age(root)
    return root


def _old_tracked(root):
    out = {}
    for top in H.TRACKED_TOP:
        p = root / top
        items = [p] if p.is_file() else sorted(p.rglob("*"), key=lambda f: f.relative_to(root).parts) if p.is_dir() else []
        for f in items:
            rel = f.relative_to(root).as_posix()
            if any(x in H._SKIP_PARTS for x in f.parts) or rel.startswith(H.UNTRACKED) or f.is_symlink():
                continue
            if f.is_file() and not H._SKIP_FILES.search(f.name):
                out[rel] = f
    return out


def _reads(monkeypatch):
    seen = []
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: (seen.append(self.name), real(self))[1])
    return seen


def test_walk_matches_the_old_rglob_walk(arch):
    (arch / "collections" / "x.bak").write_text("b", encoding="utf-8")
    (arch / "collections" / "__pycache__").mkdir()
    (arch / "collections" / "__pycache__" / "y.json").write_text("{}", encoding="utf-8")
    (arch / layout.PARSED_DIR).mkdir(parents=True, exist_ok=True)
    (arch / layout.PARSED_DIR / "z.json").write_text("{}", encoding="utf-8")
    new = H.tracked(arch)
    assert list(new) == list(_old_tracked(arch))
    assert new == _old_tracked(arch)


def test_snapshot_is_identical_to_the_old_path(arch, tmp_path):
    old = {rel: H._sha(f.read_bytes()) for rel, f in _old_tracked(arch).items()}
    sid = H.snapshot(arch, "m", who="t", now="2026-01-01T00:00:00+00:00")
    assert H.snap(arch, sid)["files"] == dict(sorted(old.items()))
    for sha in old.values():
        assert H._obj(arch, sha).is_file()
    # a snapshot taken from the index gives the same files
    write(arch, "more", [P("p3", "Person", name="Cy Day"), P("p4", "Person", name="Di Ell")])
    age(arch)
    sid2 = H.snapshot(arch, "m2", who="t", now="2026-01-01T00:00:00+00:00")
    old2 = {rel: H._sha(f.read_bytes()) for rel, f in _old_tracked(arch).items()}
    assert H.snap(arch, sid2)["files"] == dict(sorted(old2.items()))
    (arch / layout.HISTORY_DIR / "index.json").unlink()
    assert H.snapshot(arch, "m3", force=True, who="t", now="2026-01-01T00:00:00+00:00") is not None
    assert H.dirty(arch) is False


def test_index_hit_skips_reads(arch, monkeypatch):
    H.snapshot(arch, "first")
    assert (arch / layout.HISTORY_DIR / "index.json").is_file()
    seen = _reads(monkeypatch)
    assert H.snapshot(arch, "second") is None
    assert seen == []


def test_changed_file_is_read_again(arch, monkeypatch):
    H.snapshot(arch, "first")
    write(arch, "more", [P("p3", "Person", name="Changed")])
    old = time.time() - 30
    os.utime(arch / "collections" / "more.json", (old, old))
    seen = _reads(monkeypatch)
    sid = H.snapshot(arch, "second")
    assert sid and seen == ["more.json"]


def test_recent_file_is_always_read(arch, monkeypatch):
    write(arch, "more", [P("p3", "Person", name="Fresh")])      # mtime is now
    H.snapshot(arch, "first")
    seen = _reads(monkeypatch)
    H.snapshot(arch, "second")
    assert "more.json" in seen and "case.json" not in seen


@pytest.mark.parametrize("junk", [None, "not json", "[1, 2]", '{"collections/case.json": "x"}'])
def test_missing_or_corrupt_index_still_correct(arch, junk):
    sid = H.snapshot(arch, "first")
    ix = arch / layout.HISTORY_DIR / "index.json"
    ix.unlink() if junk is None else ix.write_text(junk, encoding="utf-8")
    assert H.snapshot(arch, "second") is None
    assert H.snap(arch, sid)["files"] == H.current_files(arch)
    assert json.loads(ix.read_text(encoding="utf-8"))          # rebuilt


def test_index_is_never_tracked_or_packed(arch, tmp_path):
    H.snapshot(arch, "first")
    assert not any(r.endswith("index.json") and r.startswith(layout.HISTORY_DIR) for r in H.tracked(arch))
    from hydra.archive import packer
    files, _ = packer._files(arch, False, True)
    assert not any(f.endswith("history/index.json") for f in files)
    assert any(f.startswith(layout.HISTORY_DIR + "/snapshots/") for f in files)


def test_secrets_checked_on_new_and_changed_files(arch):
    H.snapshot(arch, "first")
    (arch / "collections" / "secrets.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="secret"):
        H.snapshot(arch, "second")
    (arch / "collections" / "secrets.json").unlink()
    (arch / layout.INTERNAL / "id_rsa").write_text("k", encoding="utf-8")
    with pytest.raises(SystemExit, match="secret"):
        H.snapshot(arch, "third")


def test_secret_never_slips_past_through_the_index(arch):
    H.snapshot(arch, "first")
    f = arch / "collections" / "token.key"
    f.write_text("k", encoding="utf-8")
    age(arch)
    H.current_files(arch)                      # a reader that does not refuse: must not index the secret
    with pytest.raises(SystemExit, match="secret"):
        H.snapshot(arch, "second")
