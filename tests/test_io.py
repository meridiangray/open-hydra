"""hydra/archive/io.py: one way to read and write an archive's files (plans/imports.md §5)."""
import json
import os
import threading

import pytest
import yaml

from hydra.archive import io


def test_json_round_trips_without_a_diff(tmp_path):
    f = tmp_path / "people.json"
    records = [{"id": "p1", "schema": "Person", "properties": {"name": ["Zoë Ångström"], "alias": ["Z"]}},
               {"schema": "Person", "id": "p2"}]                    # key order is kept, not sorted
    text = json.dumps(records, indent=1, ensure_ascii=False) + "\n"                # collections_io's layout
    for ending in ("\n", "\r\n"):                                                  # WSL and Windows write each
        f.write_bytes(text.replace("\n", ending).encode("utf-8"))
        before = f.read_bytes()
        io.write_json(f, io.read_json(f))
        assert f.read_bytes() == before
    assert io.read_json(f)[1] == {"schema": "Person", "id": "p2"}
    g = tmp_path / "new.json"
    io.write_json(g, records)
    h = tmp_path / "today.json"
    h.write_text(text, encoding="utf-8")                                          # what hydra's write_text gives here
    assert g.read_bytes() == h.read_bytes()


def test_yaml_round_trips_without_a_diff(tmp_path):
    f = tmp_path / "rules.yaml"
    doc = {"zeta": 1, "alpha": {"names": ["Łódź", "a b"], "on": True}, "list": [{"b": 1, "a": 2}]}
    text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)                # hydra's usual dump
    for ending in ("\n", "\r\n"):
        f.write_bytes(text.replace("\n", ending).encode("utf-8"))
        before = f.read_bytes()
        io.write_yaml(f, io.read_yaml(f))
        assert f.read_bytes() == before
    assert list(io.read_yaml(f)) == ["zeta", "alpha", "list"]


def test_sorted_keys_when_asked(tmp_path):
    io.write_json(tmp_path / "a.json", {"b": 1, "a": 2}, sort_keys=True)
    assert (tmp_path / "a.json").read_text(encoding="utf-8") == '{\n "a": 2,\n "b": 1\n}\n'


def test_missing_gives_default_damaged_raises(tmp_path):
    assert io.read_json(tmp_path / "none.json") is None
    assert io.read_json(tmp_path / "none.json", default={}) == {}
    assert io.read_yaml(tmp_path / "none.yaml", default=[]) == []
    (tmp_path / "empty.yaml").write_text("", encoding="utf-8")
    assert io.read_yaml(tmp_path / "empty.yaml", default={}) == {}
    (tmp_path / "bad.json").write_text('{"a": ', encoding="utf-8")
    with pytest.raises(ValueError, match="bad.json"):
        io.read_json(tmp_path / "bad.json", default={})
    (tmp_path / "bad.yaml").write_text("a: [1,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="bad.yaml"):
        io.read_yaml(tmp_path / "bad.yaml")


def test_write_is_atomic_and_leaves_no_temp(tmp_path):
    f = tmp_path / "deep" / "er" / "x.json"
    io.write_json(f, {"n": 1})                                          # makes the folders
    assert io.read_json(f) == {"n": 1}
    assert [p.name for p in f.parent.iterdir()] == ["x.json"]


def test_a_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "x.json"
    io.write_json(f, {"n": 1})

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        io.write_json(f, {"n": 2})
    monkeypatch.undo()
    assert io.read_json(f) == {"n": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_readers_never_see_half_a_file(tmp_path):
    f = tmp_path / "big.json"
    small, big = {"rows": [1]}, {"rows": list(range(5_000))}
    io.write_json(f, small)
    bad, stop = [], threading.Event()

    def read():
        while not stop.is_set():
            try:
                got = io.read_json(f)                           # a read that meets the replace is tried again
            except (ValueError, OSError) as e:
                bad.append(repr(e))
                continue
            if got not in (small, big):
                bad.append(got)
    t = threading.Thread(target=read)
    t.start()
    try:
        for i in range(20):
            io.write_json(f, big if i % 2 else small)
    finally:
        stop.set()
        t.join()
    assert not bad


def test_jsonl_append_and_read(tmp_path):
    f = tmp_path / "log" / "calls.jsonl"
    assert io.read_jsonl(f) == []
    io.append_jsonl(f, [{"a": 1}, {"b": "é"}])
    io.append_jsonl(f, [])
    io.append_jsonl(f, [{"c": 3}])
    assert io.read_jsonl(f) == [{"a": 1}, {"b": "é"}, {"c": 3}]
    with open(f, "ab") as x:                                          # a crash left half a line
        x.write(b'{"half": ')
    io.append_jsonl(f, [{"d": 4}])
    assert io.read_jsonl(f) == [{"a": 1}, {"b": "é"}, {"c": 3}, {"d": 4}]
    assert f.read_text(encoding="utf-8").splitlines()[-2] == '{"half": '
    g = tmp_path / "crlf.jsonl"
    g.write_bytes(b'{"a": 1}\r\n')
    io.append_jsonl(g, [{"b": 2}])
    assert g.read_bytes() == b'{"a": 1}\r\n{"b": 2}\r\n'


def test_stamp_and_sha(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_bytes(b"one")
    s1 = io.stamp(a, b)
    assert s1[0][:2] == (str(a), 3) and s1[1] == (str(b), None, None)
    assert io.stamp(a, b) == s1
    b.write_bytes(b"two")
    assert io.stamp(a, b) != s1
    import hashlib
    assert io.sha256_file(a) == hashlib.sha256(b"one").hexdigest()
