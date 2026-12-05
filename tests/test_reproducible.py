"""Reproducible: an archive built, committed and cloned builds to the same bytes in the clone, and the build writes
nothing git tracks."""
import json
import shutil
from pathlib import Path

import yaml

import test_fold as t  # noqa: E402
from _template import copy_template  # noqa: E402
from hydra.archive import layout, vcs, vcsread  # noqa: E402
from hydra.build import run as build  # noqa: E402

# VOLATILE: the only fields a build in a fresh clone may write differently, {file under .hydra/parsed/: fields}.
# `built` is the clock; `build_id` hashes the summary, so it follows it. `config` is not here: the vendored FtM schema is tracked,
# so a clone hashes the same files.
VOLATILE = {"build.yaml": {"built", "build_id"}}


def _archive(dest: Path) -> Path:
    copy_template(dest)
    for f in t.DEMO.glob("*.json"):
        shutil.copy(f, dest / layout.COLLECTIONS_DIR / f.name)
    return dest


def _parsed(root: Path) -> dict[str, bytes]:
    d = root / layout.PARSED_DIR
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file() and p.name != ".gitkeep"}


def _rows(data: bytes) -> list:
    text = data.decode("utf-8")
    try:
        return [json.loads(text)]                       # one JSON document
    except ValueError:
        return [json.loads(x) for x in text.splitlines() if x.strip()]     # jsonl


def _fields(a: bytes, b: bytes, yaml_: bool = False) -> set[str]:
    """The top-level keys (per row for jsonl) whose values differ; {'<bytes>'} when the file is not JSON."""
    try:
        la, lb = (_rows(a), _rows(b)) if not yaml_ else ([yaml.safe_load(a)], [yaml.safe_load(b)])
    except ValueError:
        return {"<bytes>"}
    if len(la) != len(lb):
        return {"<rows>"}
    out = set()
    for x, y in zip(la, lb):
        if isinstance(x, dict) and isinstance(y, dict):
            out |= {k for k in set(x) | set(y) if x.get(k) != y.get(k)}
        elif x != y:
            out.add("<value>")
    return out


def test_a_fresh_clone_builds_the_same_bytes(tmp_path):
    src = _archive(tmp_path / "src")
    build.build_archive(src)
    vcs.init(src)
    clone = tmp_path / "clone"
    vcs.run(tmp_path, "clone", "-q", str(src), str(clone))
    assert not (clone / layout.PARSED_DIR).exists() or not _parsed(clone)                  # derived files are not in git
    build.build_archive(clone)
    a, b = _parsed(src), _parsed(clone)
    assert set(a) == set(b)
    differ = {n: _fields(a[n], b[n], n.endswith(".yaml")) for n in a if a[n] != b[n]}
    assert {n: f - VOLATILE.get(n, set()) for n, f in differ.items() if f - VOLATILE.get(n, set())} == {}
    assert vcsread.dirty(clone) == [] and vcs.run(clone, "status", "--porcelain").stdout.strip() == ""

