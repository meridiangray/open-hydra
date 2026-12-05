"""The wiki reads git: the idle sweep, Recent changes and one change, and the Found times."""
import json
import os
import shutil
import stat
import subprocess
import threading

from hydra.archive import layout, vcs
from hydra.sources import found as foundmod
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import landing

from test_wiki import dynasty

COL = f"{layout.COLLECTIONS_DIR}/extra.json"


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root, msg):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", msg)
    return git(root, "rev-parse", "HEAD")


def rec(i, name):
    return {"id": i, "schema": "Person", "properties": {"name": [name]}}


def put(root, recs):
    (root / COL).write_text(json.dumps(recs), encoding="utf-8")


def test_the_sweeper_calls_sweep_until_stopped_and_survives_errors(monkeypatch):
    calls, stop = [], threading.Event()

    def sweep(root, idle, author):
        calls.append((idle, author))
        if len(calls) == 1:
            raise RuntimeError("boom")
        if len(calls) == 3:
            stop.set()
    monkeypatch.setattr(vcs, "sweep", sweep, raising=False)
    monkeypatch.setattr(site, "SWEEP_EVERY", 0.01)
    t = threading.Thread(target=site._sweeper, args=("x", stop), daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive() and calls[:3] == [(60.0, "wiki")] * 3


def test_the_server_starts_and_stops_its_sweeper(tmp_path, monkeypatch):
    root = dynasty(tmp_path)
    hit = threading.Event()
    monkeypatch.setattr(vcs, "sweep", lambda *a, **k: hit.set(), raising=False)
    monkeypatch.setattr(site, "SWEEP_EVERY", 0.01)
    httpd, _ = site.serve(root, 0)
    try:
        assert hit.wait(10)
    finally:
        httpd.server_close()
    assert httpd.stop.is_set()


def test_changes_and_one_change_read_git(tmp_path):
    root = dynasty(tmp_path)
    git(root, "init", "-q")
    put(root, [rec("a", "Ann")])
    commit(root, "first")
    put(root, [rec("a", "Ann"), rec("b", "Bob")])
    sha = commit(root, "Added Bob")
    w = site.Wiki(root)
    rows = landing.changes(w, 8)
    assert rows[0]["sid"] == sha and rows[0]["message"] == "Added Bob"
    page = w.render_change(Links(static=False), sha[:12])
    assert "Added Bob" in page and "extra" in page
    assert "No such change" in w.render_change(Links(static=False), "../etc")
    assert "No such change" in w.render_change(Links(static=False), "0" * 12)


def test_no_repository_is_an_empty_history(tmp_path):
    root = dynasty(tmp_path)
    shutil.rmtree(root / ".git", onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
    w = site.Wiki(root)
    assert landing.changes(w, 8) == []
    assert "<h1>History</h1>" in w.render_changes(Links(static=False))
    assert "No such change" in w.render_change(Links(static=False), "abcdef12")


def test_found_times_are_when_git_first_held_the_record(tmp_path):
    root = tmp_path
    git(root, "init", "-q")
    (root / layout.COLLECTIONS_DIR).mkdir()
    put(root, [rec("a", "Ann")])
    commit(root, "one")
    put(root, [rec("a", "Ann"), rec("b", "Bob")])
    commit(root, "two")
    got = foundmod._times(root, {COL: {"a", "b", "zz"}})
    assert set(got) == {"a", "b"} and got["a"] <= got["b"]
    assert foundmod._times(tmp_path / "nowhere", {COL: {"a"}}) == {}
