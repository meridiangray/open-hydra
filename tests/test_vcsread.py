"""archive.vcsread: log with trailers, blobs, describe (headline, parts, collections) and first_added over a git repo."""
import json
import subprocess

import pytest

from hydra.archive import layout, vcsread

COL = f"{layout.COLLECTIONS_DIR}/people.json"


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                   cwd=root, check=True, capture_output=True)


def rec(i, name):
    return {"id": i, "schema": "Person", "properties": {"name": [name]}}


def put(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode() if isinstance(text, str) else text)


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-m", msg)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    put(tmp_path, COL, json.dumps([rec("a", "Ann")]))
    c1 = commit(tmp_path, "Lane X: start\n\nKind: lane\nLane: X")
    put(tmp_path, COL, json.dumps([rec("a", "Anne"), rec("b", "Bob")]))
    put(tmp_path, "notes.txt", "hi")
    c2 = commit(tmp_path, "Read · src: 1 added\n\nbody line\n\nKind: run\nRun: r1\nSource: src")
    return tmp_path, c1, c2


def test_log_has_trailers_newest_first(repo):
    root, c1, c2 = repo
    got = vcsread.log(root, "HEAD", 10)
    assert [e["sha"] for e in got] == [c2, c1]
    assert got[0]["subject"] == "Read · src: 1 added" and got[0]["body"] == "body line"
    assert got[0]["trailers"] == {"Kind": "run", "Run": "r1", "Source": "src"}
    assert got[0]["parents"] == [c1] and got[1]["parents"] == []
    assert len(vcsread.log(root, "HEAD", 1)) == 1
    assert vcsread.log(root, "nosuchref", 5) == []


def test_blobs_bytes_and_missing(repo):
    root, c1, c2 = repo
    got = vcsread.blobs(root, c2, [COL, "notes.txt", "gone.txt"])
    assert got["notes.txt"] == b"hi" and got["gone.txt"] is None
    assert [r["id"] for r in json.loads(got[COL])] == ["a", "b"]
    assert vcsread.blobs(root, c1, ["notes.txt"]) == {"notes.txt": None}
    assert vcsread.blobs(root, c1, []) == {}


def test_describe_matches_the_store_shape(repo):
    root, c1, c2 = repo
    d = vcsread.describe(root, c1, c2)
    assert d["sid"] == c2 and d["message"] == "Read · src: 1 added"
    assert d["collections"] == [{"name": "people", "path": COL, "added": ["b"], "changed": ["a"], "removed": []}]
    assert d["headline"] == "Added 1 record, corrected 1 record in people"
    assert set(d) >= {"sid", "time", "author", "message", "headline", "parts", "collections", "published", "decisions",
                      "settings", "squashed", "kind", "signed", "description"}
    first = vcsread.describe(root, None, c1)                  # a root commit: against nothing
    assert first["collections"][0]["added"] == ["a"] and first["kind"] == "lane"
    same = vcsread.describe_changes(vcsread._diff_files({}, {}, None))
    assert same["headline"] == "No change to the records"


def test_first_added(repo):
    root, c1, c2 = repo
    assert vcsread.first_added(root, "notes.txt")["sha"] == c2
    assert vcsread.first_added(root, COL)["sha"] == c1
    assert vcsread.first_added(root, "nope.txt") is None
