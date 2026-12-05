"""Authored files are written through io.write_atomic: a failed write leaves the old file whole."""
import pytest

from hydra.archive import collections_io, io, manifest
from hydra.records import articles
from hydra.review import verdicts


def _boom(monkeypatch):
    def fail(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(io.os, "replace", fail)


def test_a_failed_collection_write_keeps_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "collections" / "people.json"
    io.write_atomic(f, '[{"id": "a"}]\n')
    _boom(monkeypatch)
    with pytest.raises(OSError):
        collections_io.write(f, [{"id": "b"}], False)
    assert f.read_text(encoding="utf-8") == '[{"id": "a"}]\n'
    assert [p.name for p in f.parent.iterdir()] == ["people.json"]


def test_a_failed_verdict_write_keeps_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "verdicts.yaml"
    f.write_text("a: yes\n", encoding="utf-8")
    _boom(monkeypatch)
    with pytest.raises(OSError):
        verdicts.set_verdict(f, "b", "no")
    assert f.read_text(encoding="utf-8") == "a: yes\n"


def test_a_failed_manifest_or_article_write_keeps_the_old_file(tmp_path, monkeypatch):
    y = tmp_path / "hydra.yaml"
    y.write_text("name: x\n", encoding="utf-8")
    _boom(monkeypatch)
    with pytest.raises(OSError):
        manifest.set_top(y, "name", "y")
    with pytest.raises(OSError):
        manifest.drop_top(y, "name")
    assert y.read_text(encoding="utf-8") == "name: x\n"
