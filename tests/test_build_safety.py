"""Build safety (health check H4, M5): an edit made while a build runs is not recorded as built; the universe build
never leaves `universe/.parsed` emptied or half-written; a publish with no parsed canon refuses."""
import os
import shutil
from pathlib import Path

import pytest

import test_fold as t  # noqa: E402
from hydra.build import run as build, freshness  # noqa: E402
from hydra.archive import layout  # noqa: E402
from hydra.checks import lint  # noqa: E402
from hydra.universe import build as ubuild, layer, review  # noqa: E402
from _template import copy_template  # noqa: E402

NOW = "2026-01-01T00:00:00+00:00"


def _archive(dest: Path) -> Path:
    copy_template(dest)
    for f in t.DEMO.glob("*.json"):
        shutil.copy(f, dest / layout.COLLECTIONS_DIR / f.name)
    return dest


def _edit_one_collection(root: Path) -> Path:
    f = sorted((root / layout.COLLECTIONS_DIR).glob("*.json"))[0]
    f.write_text(f.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))     # a distinct mtime on any file system
    return f


def test_an_edit_made_during_a_build_leaves_it_stale(tmp_path, monkeypatch):
    root = _archive(tmp_path / "arch")
    build.build_archive(root, now=NOW)
    assert freshness.up_to_date(root)

    real, done = lint.check, []

    def check_and_edit(*a, **kw):              # mid-build: the records are read, the outputs not all written
        if not done:
            _edit_one_collection(root)
            done.append(1)
        return real(*a, **kw)

    monkeypatch.setattr(lint, "check", check_and_edit)
    build.build_archive(root, now=NOW)
    monkeypatch.setattr(lint, "check", real)
    assert done
    assert not freshness.up_to_date(root)


def test_a_build_nothing_touched_is_still_up_to_date(tmp_path):
    root = _archive(tmp_path / "arch")
    build.build_archive(root, now=NOW)
    assert freshness.up_to_date(root)
    build.build_archive(root, now=NOW)
    assert freshness.up_to_date(root)


def _universe(tmp_path):
    root = _archive(tmp_path / "arch")
    layer.init(root, "Test")
    build.build_archive(root, now=NOW)
    parsed = root / layout.UNIVERSE_PARSED
    ubuild.build(root, now=NOW)
    assert (parsed / "canon.jsonl").is_file() and (parsed / "pages.jsonl").is_file()
    return root, parsed


def test_the_universe_build_swaps_the_parsed_folder_in(tmp_path, monkeypatch):
    root, parsed = _universe(tmp_path)
    (parsed / "old-marker.txt").write_text("old", encoding="utf-8")
    seen = []
    real_fill = ubuild._fill

    def fill(out, *a, **kw):                   # while the new folder is written, a reader finds the old one whole
        seen.append(((parsed / "canon.jsonl").is_file(), (parsed / "old-marker.txt").is_file(), out != parsed))
        return real_fill(out, *a, **kw)

    monkeypatch.setattr(ubuild, "_fill", fill)
    ubuild.build(root, now=NOW)
    assert seen == [(True, True, True)]
    assert (parsed / "canon.jsonl").is_file() and not (parsed / "old-marker.txt").exists()
    assert [p.name for p in parsed.parent.iterdir() if ".parsed." in p.name] == []     # no sibling left behind


def test_a_failed_build_leaves_the_old_parsed_folder_intact(tmp_path, monkeypatch):
    root, parsed = _universe(tmp_path)
    before = {p.relative_to(parsed).as_posix(): p.read_bytes() for p in parsed.rglob("*") if p.is_file()}

    def boom(*a, **kw):
        raise RuntimeError("disk full")

    monkeypatch.setattr(ubuild, "_fill", boom)
    with pytest.raises(RuntimeError):
        ubuild.build(root, now=NOW)
    after = {p.relative_to(parsed).as_posix(): p.read_bytes() for p in parsed.rglob("*") if p.is_file()}
    assert after == before
    assert [p.name for p in parsed.parent.iterdir() if ".parsed." in p.name] == []


def test_a_failed_swap_puts_the_old_folder_back(tmp_path, monkeypatch):
    root, parsed = _universe(tmp_path)
    before = (parsed / "canon.jsonl").read_bytes()
    real_rename = os.rename

    def rename(src, dst):                      # the new folder cannot be moved into place
        if Path(src).name.startswith(".parsed.new-"):
            raise PermissionError("held")
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", rename)
    with pytest.raises(PermissionError):
        ubuild.build(root, now=NOW)
    assert (parsed / "canon.jsonl").read_bytes() == before
    assert [p.name for p in parsed.parent.iterdir() if ".parsed." in p.name] == []


def test_a_canon_only_build_keeps_the_pages_and_geo(tmp_path):
    root, parsed = _universe(tmp_path)
    pages = (parsed / "pages.jsonl").read_bytes()
    ubuild.build(root, pages=False, now=NOW)
    assert (parsed / "pages.jsonl").read_bytes() == pages


def test_publish_on_a_universe_never_built_is_a_no_op(tmp_path):
    root = _archive(tmp_path / "arch")
    assert not (root / layout.UNIVERSE_PARSED).exists()
    assert review.publish_one(root, "H-abcdefghjkmn") == "abcdefghjkmn"


def test_publish_with_the_parsed_canon_gone_raises(tmp_path):
    root, parsed = _universe(tmp_path)
    (parsed / "canon.jsonl").unlink()
    with pytest.raises(RuntimeError, match="no parsed canon"):
        review.publish_one(root, "H-abcdefghjkmn")
