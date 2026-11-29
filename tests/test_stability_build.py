"""Stability audit F5 and F6: a clean build and an incremental one agree after a decided record is deleted; build
outputs are written atomically; a damaged or half-written output raises one clear "rebuild" error from its readers."""
import json
import os
import shutil
from pathlib import Path

import pytest
import yaml

import test_fold as t  # noqa: E402
from _template import copy_template  # noqa: E402
from hydra.build import run as build  # noqa: E402
from hydra.archive import io as hio, layout, resources  # noqa: E402
from hydra.cli import main as cli  # noqa: E402
from hydra.universe import layer  # noqa: E402

NOW = "2026-01-01T00:00:00+00:00"


def _archive(dest: Path) -> Path:
    copy_template(dest)
    for f in t.DEMO.glob("*.json"):
        shutil.copy(f, dest / layout.COLLECTIONS_DIR / f.name)
    return dest


def _jl(root, rel):
    return resources.read_jsonl(root / rel)


def _parsed(root) -> dict:
    d = root / layout.PARSED_DIR
    return {p.name: p.read_bytes() for p in sorted(d.iterdir()) if p.is_file() and p.name != ".gitkeep"}


def _clean(root) -> None:
    shutil.rmtree(root / layout.PARSED_DIR, ignore_errors=True)
    shutil.rmtree(root / layout.INTERNAL / "cache", ignore_errors=True)


def _drop_record(root, rid: str) -> None:
    """Delete the record whose prefixed id ends with `rid`'s local part, as a person editing the collection would."""
    local = rid.split(":", 1)[1]
    for f in (root / layout.COLLECTIONS_DIR).glob("*.json"):
        recs = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(recs, list):                      # a manifest or index, not a collection (glob order differs by OS)
            continue
        keep = [r for r in recs if r["id"] != local]
        if len(keep) != len(recs):
            f.write_text(json.dumps(keep, indent=1), encoding="utf-8")
            return
    raise AssertionError(rid)


# ---- F6 writes ------------------------------------------------------------------------------------------------------

def test_builds_in_separate_trees_are_byte_identical(tmp_path):
    a, b = _archive(tmp_path / "a"), _archive(tmp_path / "b")
    build.build_archive(a, now=NOW)
    build.build_archive(b, now=NOW)
    assert _parsed(a) == _parsed(b)
    build.build_archive(a, now=NOW)                      # a build on top of a build: a fixed point
    assert _parsed(a) == _parsed(b)


def test_a_build_leaves_no_part_files(tmp_path):
    root = _archive(tmp_path / "a")
    build.build_archive(root, now=NOW)
    assert not list(root.rglob("*.part"))


def test_an_interrupted_write_leaves_the_old_file_whole(tmp_path, monkeypatch):
    root = _archive(tmp_path / "a")
    build.build_archive(root, now=NOW)
    before = _parsed(root)
    f = root / layout.COLLECTIONS_DIR / "hawthorne.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    recs[0]["properties"]["name"] = ["Renamed Person"]
    f.write_text(json.dumps(recs), encoding="utf-8")

    real, seen = os.replace, []

    def die_on_claims(src, dst):                         # the rename of the second file fails: the kill point
        seen.append(Path(dst).name)
        if Path(dst).name == Path(layout.CLAIMS_JSONL).name:
            raise OSError("killed")
        return real(src, dst)

    monkeypatch.setattr(hio.os, "replace", die_on_claims)
    with pytest.raises(OSError):
        build.build_archive(root, now=NOW)
    monkeypatch.setattr(hio.os, "replace", real)
    assert Path(layout.CLAIMS_JSONL).name in seen
    after = _parsed(root)
    for name, data in after.items():                     # every file is whole: the old one or a complete new one
        if name == Path(layout.CLAIMS_JSONL).name:
            assert data == before[name]
        if name.endswith(".jsonl"):
            [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
        elif name.endswith(".json"):
            json.loads(data)
    assert not list(root.rglob("*.part"))
    build.build_archive(root, now=NOW)                   # the next build repairs
    assert b"Renamed Person" in _parsed(root)[Path(layout.CLAIMS_JSONL).name]


# ---- F5 -------------------------------------------------------------------------------------------------------------

def test_deleting_a_decided_record_gives_the_same_files_clean_or_incremental(tmp_path):
    root = _archive(tmp_path / "a")
    build.build_archive(root, now=NOW)
    merge = next(r for r in _jl(root, layout.IDENTICAL_JSONL) if r["status"] == "proposed")
    (root / layout.VERDICTS).write_text(yaml.safe_dump({merge["id"]: {"status": "confirmed", "basis": merge["basis"]}}),
                                        encoding="utf-8")
    build.build_archive(root, now=NOW)
    assert any(r["id"] == merge["id"] and r["status"] == "confirmed" for r in _jl(root, layout.IDENTICAL_JSONL))
    _drop_record(root, merge["b"])

    clean = tmp_path / "clean"
    shutil.copytree(root, clean)
    _clean(clean)
    build.build_archive(clean, now=NOW)
    build.build_archive(root, now=NOW)                   # incremental: the previous ledger is on disk
    assert not any(r["id"] == merge["id"] for r in _jl(root, layout.IDENTICAL_JSONL))
    assert not any(r.get("stale") for r in _jl(root, layout.IDENTICAL_JSONL) + _jl(root, layout.LEDGER_JSONL))
    codes = [(i["code"], i["where"]) for i in yaml.safe_load((root / layout.BUILD_YAML).read_text(encoding="utf-8"))["issues"]]
    assert ("verdicts.orphan", merge["id"]) in codes
    assert _parsed(root) == _parsed(clean)


def test_merge_ledgers_carries_nothing_from_a_previous_build():
    row = {"id": "merge-x", "rel": "sameAs", "status": "proposed", "a": "p", "b": "q", "reads": ["generic"]}
    assert build.merge_ledgers([row], [dict(row, reads=["declared"])]) == [dict(row, reads=["generic", "declared"])]
    assert build.merge_ledgers([], []) == []


# ---- F6 readers -----------------------------------------------------------------------------------------------------

def _truncate(path: Path) -> None:
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])


@pytest.fixture
def built(tmp_path):
    root = _archive(tmp_path / "a")
    build.build_archive(root, now=NOW)
    return root


@pytest.mark.parametrize("cmd", ["claims", "sources"])
def test_the_cli_says_rebuild_for_a_half_written_claims_file(built, cmd, capsys):
    _truncate(built / layout.CLAIMS_JSONL)
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        cli([cmd, str(built)])
    msg = str(e.value.code)
    assert msg.startswith("hydra: ") and "claims.jsonl" in msg and "hydra-ctl build" in msg and "\n" not in msg


def test_the_cli_prints_the_rebuild_error_in_one_line(built, capsys):
    from hydra.cli import run
    _truncate(built / layout.CLAIMS_JSONL)
    import sys
    old, sys.argv = sys.argv, ["hydra-ctl", "claims", str(built)]
    try:
        assert run() == 1
    finally:
        sys.argv = old
    err = capsys.readouterr().err
    assert "hydra-ctl build" in err and "Traceback" not in err and len(err.strip().splitlines()) == 1


def test_a_garbled_declared_read_says_rebuild(built):
    (built / layout.READS["declared"]).write_text('{"nodes": {"a"', encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        resources.declared_nodes(built)
    assert "hydra-ctl build" in str(e.value.code)


def test_a_garbled_or_missing_pages_file_says_rebuild_the_pages(built):
    pdir = built / layout.UNIVERSE_PARSED
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "pages.jsonl").write_text('{"body": "x"}\n{"body": "y', encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        layer.read_parsed(built, "pages.jsonl")
    assert "universe build" in str(e.value.code) and "universe_build" in str(e.value.code)
    (pdir / "pages.jsonl").unlink()
    with pytest.raises(SystemExit) as e:
        layer.read_parsed(built, "pages.jsonl")
    assert "universe build" in str(e.value.code)


def test_the_mcp_layer_reports_a_damaged_output_as_a_refusal(built):
    """hydra_mcp turns a SystemExit from hydra into its error (kind SystemExit, message shown): the reader raises one."""
    _truncate(built / layout.CLAIMS_JSONL)
    with pytest.raises(SystemExit) as e:
        resources.read_jsonl_kept(built / layout.CLAIMS_JSONL)
    assert isinstance(e.value.code, str) and "rebuild" in e.value.code


def test_an_authored_jsonl_that_does_not_parse_keeps_its_own_error(tmp_path):
    p = tmp_path / "citations.jsonl"
    p.write_text('{"a": 1}\n{"b', encoding="utf-8")
    with pytest.raises(ValueError):
        resources.read_jsonl(p)


def test_a_missing_output_reads_as_empty_for_an_unbuilt_archive(tmp_path):
    assert resources.read_jsonl(tmp_path / ".hydra" / "parsed" / "claims.jsonl") == []
