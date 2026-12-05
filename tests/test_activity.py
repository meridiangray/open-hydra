"""hydra.api.activity: the calls, tasks and questions an archive kept, read for a front end."""
import json
from datetime import datetime, timezone

import pytest

from hydra.agents import tasks
from hydra.api import activity
from hydra.cli import init as hinit
from hydra.review import questions as Q


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    made = tasks.create_task(root, "Read it", confirm=True)
    tid = made["id"]
    d = tasks.tasks_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{tid}.calls.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"at": "2026-11-25T20:30:05Z", "tool": "task_checkout", "args": {"task_id": tid}, "ms": 4, "ok": True},
        {"at": "2026-11-25T20:40:00Z", "tool": "save", "args": {"collection": "people"}, "ms": 9, "ok": False, "error": "no"},
    ]) + "\nnot json\n", encoding="utf-8")
    return root, tid


def epoch(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp()


def test_calls_come_in_time_order_with_the_task_title(arch):
    root, tid = arch
    got = activity.calls(root)
    assert [c["tool"] for c in got] == ["task_checkout", "save"]
    assert got[0]["at"] == "20:30:05" and got[0]["stamp"] == "2026-11-25T20:30:05Z" and got[0]["task"] == {"title": "Read it"}
    assert got[1]["ok"] is False and got[1]["error"] == "no" and got[1]["args"] == {"collection": "people"}


def test_calls_keep_those_inside_the_window(arch):
    root, _ = arch
    got = activity.calls(root, (epoch("2026-11-25T20:30:00Z"), epoch("2026-11-25T20:31:00Z")))
    assert [c["tool"] for c in got] == ["task_checkout"]


def test_tasks_say_their_steps_and_times(arch):
    root, tid = arch
    [t] = activity.tasks(root)
    assert t["id"] == tid and t["title"] == "Read it" and t["status"] == "open" and t["steps_total"] >= 0
    assert t["created"] and t["touched"] and activity.tasks(root / "nothing") == []


def test_questions_are_the_review_store(arch):
    root, _ = arch
    assert activity.questions(root) == []
    Q.save(root, [Q.make("Which Ann?", records=["ann"])])
    assert [q["question"] for q in activity.questions(root)] == ["Which Ann?"]
