"""Two review-answer bugs: the CLI's `clear` left nested verdicts in force; the wiki's answer took no archive lock."""
import threading

import pytest

from hydra.archive import writelock
from hydra.cli import answer as cli_answer
from hydra.review import decide, verdicts as vd


def _archive(tmp_path):
    top = tmp_path / ".hydra" / "review"
    (top / "sub").mkdir(parents=True)
    (top / "verdicts.yaml").write_text("merge-a: confirmed\nmerge-b: rejected\n", encoding="utf-8")
    (top / "sub" / "verdicts.yaml").write_text("merge-a: rejected\n# kept\n", encoding="utf-8")
    return tmp_path


def _cli(monkeypatch, root, *args):
    monkeypatch.setattr(cli_answer.build, "ensure_built", lambda r: r)
    monkeypatch.setattr(cli_answer.resources, "archive", lambda d: root)
    monkeypatch.setattr(cli_answer, "value_for", lambda r, k, c: None if c == "clear" else c)
    monkeypatch.setattr(cli_answer, "h_key", lambda r, k: k)
    return cli_answer.main([str(root), *args, "--no-build"])


def test_clear_everywhere_returns_only_files_changed(tmp_path):
    root = _archive(tmp_path)
    changed = vd.clear_everywhere(root, "merge-a")
    assert [f.parent.name for f in changed] == ["review", "sub"]
    assert vd.load(root)[0] == {"merge-b": "rejected"}
    assert vd.clear_everywhere(root, "merge-a") == []


def test_cli_clear_removes_nested_and_top_and_says_so(tmp_path, monkeypatch, capsys):
    root = _archive(tmp_path)
    assert _cli(monkeypatch, root, "merge-a", "clear") == 0
    out = capsys.readouterr().out
    assert ".hydra/review/verdicts.yaml" in out and ".hydra/review/sub/verdicts.yaml" in out
    assert "merge-a" not in vd.load(root)[0]
    assert "merge-b" in vd.load(root)[0]


def test_cli_clear_of_unset_key_says_so_and_changes_nothing(tmp_path, monkeypatch, capsys):
    root = _archive(tmp_path)
    before = [f.read_text(encoding="utf-8") for f in vd.files(root)]
    _cli(monkeypatch, root, "merge-zzz", "clear")
    assert "not set" in capsys.readouterr().out
    assert [f.read_text(encoding="utf-8") for f in vd.files(root)] == before


def test_wiki_answer_while_archive_lock_held_is_busy_and_writes_nothing(tmp_path, monkeypatch):
    root = _archive(tmp_path)
    (root / ".hydra" / "review" / "verdicts.yaml").write_text("sug-x: rejected\n", encoding="utf-8")
    monkeypatch.setattr(decide.history, "auto", lambda *a, **k: None)
    monkeypatch.setattr(writelock, "WAIT", 0.2)
    held, release = threading.Event(), threading.Event()

    def other():
        with writelock.hold(root, "other-writer"):
            held.set()
            release.wait(10)

    t = threading.Thread(target=other)
    t.start()
    try:
        assert held.wait(5)
        with pytest.raises(writelock.Busy) as e:
            decide.answer(root, "sug-x", "clear")
        assert e.value.payload["error"] == "busy"
    finally:
        release.set()
        t.join()
    assert vd.load(root)[0] == {"sug-x": "rejected", "merge-a": "rejected"}
    assert decide.answer(root, "sug-x", "clear") == "Cleared sug-x"       # free again: it goes through
    assert vd.load(root)[0] == {"merge-a": "rejected"}
