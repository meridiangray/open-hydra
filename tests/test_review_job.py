"""The Review page's answer is written at once and rebuilt behind the reader (wiki/pages/reviewjob.py)."""
import threading
import time

import pytest

from hydra.review import decide
from hydra.wiki.pages import reviewjob


def _wait(jobs, limit=10):
    end = time.monotonic() + limit
    while jobs.building() and time.monotonic() < end:
        time.sleep(.01)
    assert not jobs.building()


@pytest.fixture
def seen(tmp_path, monkeypatch):
    log = {"record": [], "rebuild": [], "gate": threading.Event(), "inside": threading.Event()}

    def record(root, key, choice):
        if choice == "bad":
            raise ValueError("no such choice")
        log["record"].append((key, choice))
        return f"said {key}", key.startswith("mrg-")

    def rebuild(root, message):
        log["rebuild"].append(message)
        log["inside"].set()
        assert log["gate"].wait(10)

    monkeypatch.setattr(decide, "record", record)
    monkeypatch.setattr(decide, "rebuild", rebuild)
    return log


def test_an_answer_returns_before_its_rebuild_is_done(tmp_path, seen):
    after = []
    jobs = reviewjob.Jobs(tmp_path, after=lambda: after.append(1))
    out = jobs.answer("mrg-a", "confirm")
    assert out == {"said": "said mrg-a", "building": True}
    assert seen["inside"].wait(5) and jobs.building() and not after       # the rebuild is running, the answer is back
    seen["gate"].set()
    _wait(jobs)
    assert seen["rebuild"] == ["wiki review: answer mrg-a confirm"] and after == [1]
    assert jobs.state() == {"building": False, "errors": []}


def test_answers_during_a_rebuild_wait_and_make_one_more(tmp_path, seen):
    jobs = reviewjob.Jobs(tmp_path)
    jobs.answer("mrg-a", "confirm")
    assert seen["inside"].wait(5)
    assert jobs.answer("mrg-b", "reject") == {"said": None, "building": True}
    assert jobs.answer("mrg-c", "bad") == {"said": None, "building": True}      # refused only when its turn comes
    assert seen["record"] == [("mrg-a", "confirm")]
    seen["gate"].set()
    _wait(jobs)
    assert seen["record"] == [("mrg-a", "confirm"), ("mrg-b", "reject")]
    assert len(seen["rebuild"]) == 2
    assert jobs.state() == {"building": False, "errors": ["no such choice"]}
    assert jobs.state()["errors"] == []                                         # read once


def test_a_kind_that_changes_no_record_makes_no_rebuild(tmp_path, seen):
    jobs = reviewjob.Jobs(tmp_path)
    out = jobs.answer("sug-x", "clear")
    assert out == {"said": "said sug-x", "building": False, "reload": True} and not seen["rebuild"]


def test_a_refused_answer_raises_and_starts_nothing(tmp_path, seen):
    jobs = reviewjob.Jobs(tmp_path)
    with pytest.raises(ValueError):
        jobs.answer("mrg-a", "bad")
    assert not jobs.building() and not seen["rebuild"]


def test_a_failed_rebuild_is_reported_and_the_job_ends(tmp_path, seen, monkeypatch):
    def broken(root, message):
        raise SystemExit("hydra: the build broke")
    monkeypatch.setattr(decide, "rebuild", broken)
    jobs = reviewjob.Jobs(tmp_path)
    jobs.answer("mrg-a", "confirm")
    _wait(jobs)
    assert jobs.state()["errors"] == ["The rebuild failed: the build broke"]
