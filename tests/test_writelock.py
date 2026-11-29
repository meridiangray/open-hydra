"""The archive write lock (one writer at a time), holder names, the task lease, and the task CLI that reports them."""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from hydra.agents import tasks
from hydra.archive import writelock
from hydra.cli import init as hinit, main as cli
from hydra.cli import task as ctask


@pytest.fixture
def arch(tmp_path):
    root = tmp_path / "case"
    hinit.create(root, name="case", prefix="c")
    return root


def _task(arch):
    return tasks.create_task(arch, "Check", "places", collection="main", views=["map"], confirm=True, context="general")["id"]


def _age(arch, tid, hours):
    """Make a task's last activity `hours` old (what waiting would do)."""
    p, t = tasks._read(arch, tid)
    t["meta"]["last_activity"] = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds").replace("+00:00", "Z")
    tasks._write(p, t)


# ---- the write lock ---------------------------------------------------------------

def test_lock_is_reentrant_and_released(arch):
    with writelock.hold(arch, "a"):
        assert writelock.status(arch)["holder"] == "a"
        with writelock.hold(arch, "b"):                      # the same process: no wait, still a's lock
            assert writelock.status(arch)["holder"] == "a"
        assert writelock.path(arch).is_file()
    assert not writelock.path(arch).exists() and writelock.status(arch) is None


def test_another_thread_waits_then_gets_busy(arch):
    got = []

    def other():
        try:
            with writelock.hold(arch, "t2", wait=0.3):
                got.append("in")
        except writelock.Busy as e:
            got.append(e.payload)
    with writelock.hold(arch, "t1"):
        th = threading.Thread(target=other)
        th.start()
        th.join()
    assert got[0]["error"] == "busy" and got[0]["do"] == "try again"


def test_a_dead_pid_lock_is_cleared(arch):
    writelock.path(arch).write_text(json.dumps({"holder": "ghost", "pid": 2 ** 22 + 12345, "since": "2026-01-01T00:00:00Z"}))
    assert writelock.status(arch) is None
    with writelock.hold(arch, "me", wait=0.3):
        assert writelock.status(arch)["holder"] == "me"


HOLD = ("import sys, time\nfrom hydra.archive import writelock\n"
        "with writelock.hold(sys.argv[1], 'other-abcd'):\n    print('held', flush=True)\n    time.sleep(float(sys.argv[2]))\n")


def test_two_processes_one_writes_the_other_is_busy(arch, monkeypatch):
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(arch), "3"], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "held"
        t0 = time.monotonic()
        with pytest.raises(writelock.Busy) as e:
            with writelock.hold(arch, "me", wait=0.5):
                pass
        assert time.monotonic() - t0 >= 0.4
        assert "other-abcd is writing since" in e.value.payload["why"] and e.value.payload["error"] == "busy"
        # the CLI reports it the same way, without a traceback
        monkeypatch.setattr(writelock, "WAIT", 0.3)
        with pytest.raises(SystemExit, match="busy: other-abcd is writing"):
            cli(["task", "new", str(arch), "--title", "x", "--workflow", "enrich", "--confirm"])
    finally:
        p.wait(timeout=10)
    with writelock.hold(arch, "me", wait=1):                 # released when the other process ended
        pass


def test_a_killed_writer_does_not_block(arch):
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(arch), "60"], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    p.kill()
    p.wait()
    assert writelock.path(arch).is_file()
    with writelock.hold(arch, "me", wait=1):
        assert writelock.status(arch)["holder"] == "me"


def _foreign(arch, *, age: float, pid=None, host="wsl:Fake:elsewhere", token="f0reign"):
    """A lock written on another host (the other OS), its heartbeat `age` seconds old."""
    p = writelock.path(arch)
    p.write_text(json.dumps({"holder": "far·0001", "pid": pid or os.getpid(), "since": "2026-01-01T00:00:00Z",
                             "host": host, "token": token, "beat": 1.0}), encoding="utf-8")
    t = time.time() - age
    os.utime(p, (t, t))
    return p


def test_the_lock_names_its_host_and_is_never_empty(arch):
    with writelock.hold(arch, "me"):
        d = json.loads(writelock.path(arch).read_text(encoding="utf-8"))
        assert d["host"] == writelock.HOST and d["pid"] == os.getpid() and len(d["token"]) == 32
        assert writelock.status(arch)["host"] == writelock.HOST
    assert not [f.name for f in writelock.path(arch).parent.iterdir() if f.name.endswith(".part")]


def test_an_empty_lock_is_one_being_made(arch, monkeypatch):
    """M3: the moment between another writer's create and its write is not a dead lock."""
    writelock.path(arch).write_bytes(b"")
    assert writelock.status(arch) is not None
    with pytest.raises(writelock.Busy):
        with writelock.hold(arch, "me", wait=0.3):
            pass
    monkeypatch.setattr(writelock, "GRACE", 0.2)                    # one left behind by a crash: cleared in time
    with writelock.hold(arch, "me", wait=2):
        assert writelock.status(arch)["holder"] == "me"


def test_a_foreign_lock_is_judged_by_its_heartbeat_not_its_pid(arch, monkeypatch):
    """CZ3: a pid from the other OS says nothing here; a live one (ours) must not keep a dead lock, a dead one must
    not clear a live lock."""
    _foreign(arch, age=0, pid=2 ** 22 + 12345)                       # no such pid here, but it beats: held
    assert writelock.status(arch)["holder"] == "far·0001"
    with pytest.raises(writelock.Busy, match="far·0001 is writing"):
        with writelock.hold(arch, "me", wait=0.3):
            pass
    _foreign(arch, age=60, pid=os.getpid())                         # a pid alive here, but no heartbeat: dead
    assert writelock.status(arch) is None
    monkeypatch.setattr(writelock, "CONFIRM", 0.2)
    with writelock.hold(arch, "me", wait=2):
        assert writelock.status(arch)["holder"] == "me"


def test_a_foreign_lock_is_cleared_only_after_watching_it(arch, monkeypatch):
    """A clock that runs ahead makes a live heartbeat look old: a waiter also watches the file before clearing it."""
    p = _foreign(arch, age=60)
    monkeypatch.setattr(writelock, "CONFIRM", 1.0)
    stop = threading.Event()

    def beat():                                                     # the far writer is alive after all
        while not stop.wait(0.1):
            t = time.time() - 60 + time.monotonic() % 1
            os.utime(p, (t, t))
    th = threading.Thread(target=beat)
    th.start()
    try:
        with pytest.raises(writelock.Busy):
            with writelock.hold(arch, "me", wait=1.5):
                pass
    finally:
        stop.set()
        th.join()
    assert json.loads(p.read_text(encoding="utf-8"))["token"] == "f0reign"


def test_the_holder_beats(arch, monkeypatch):
    monkeypatch.setattr(writelock, "BEAT", 0.05)
    with writelock.hold(arch, "me"):
        p = writelock.path(arch)
        os.utime(p, (1_000_000, 1_000_000))
        deadline = time.time() + 3
        while p.stat().st_mtime < time.time() - 60 and time.time() < deadline:
            time.sleep(0.02)
        assert p.stat().st_mtime > time.time() - 60


def test_release_keeps_a_lock_that_is_no_longer_ours(arch):
    """M3: a writer whose lock was taken over must not delete the new holder's lock."""
    with writelock.hold(arch, "me"):
        _foreign(arch, age=0, token="newholder")
    d = json.loads(writelock.path(arch).read_text(encoding="utf-8"))
    assert d["token"] == "newholder"


def test_a_lock_from_this_process_not_held_is_dead(arch):
    p = writelock.path(arch)
    p.write_text(json.dumps({"holder": "old", "pid": os.getpid(), "since": "2026-01-01T00:00:00Z",
                             "host": writelock.HOST, "token": "gone"}), encoding="utf-8")
    assert writelock.status(arch) is None
    with writelock.hold(arch, "me", wait=0.5):
        pass


def test_the_lock_file_is_not_part_of_a_snapshot(arch):
    from hydra.archive.history import store as history
    with writelock.hold(arch, "me"):
        assert not any(k.endswith("write.lock") for k in history.tracked(arch))


# ---- holder names -----------------------------------------------------------------

def test_holder_names(monkeypatch, tmp_path):
    monkeypatch.delenv("HYDRA_HOLDER", raising=False)
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path))
    first = tasks.process_holder()
    assert first.startswith("cli·") and (tmp_path / "holder").read_text(encoding="utf-8") == first
    (tmp_path / "holder").write_text("cli·0a0a", encoding="utf-8")        # one per machine user: the file decides
    assert tasks.process_holder() == "cli·0a0a"
    assert tasks.process_holder("Claude Code") == f"claude-code·{tasks.PROCESS_ID}"
    assert len(tasks.PROCESS_ID) == 4 and int(tasks.PROCESS_ID, 16) >= 0
    monkeypatch.setenv("HYDRA_HOLDER", "ci-bot")
    assert tasks.process_holder("Claude Code") == "ci-bot"


# ---- the lease --------------------------------------------------------------------

def test_stale_lock_is_taken_over_live_lock_needs_force(arch):
    tid = _task(arch)
    tasks.checkout_task(arch, tid, holder="claude-code·7f3a")
    live = tasks.get_task(arch, tid)
    assert live["stale"] is False and live["idle"] and live["last_activity"]
    with pytest.raises(tasks.TaskError) as e:
        tasks.checkout_task(arch, tid, holder="cli·1111")
    assert "claude-code·7f3a" in str(e.value) and "idle" in str(e.value) and "force=true" in str(e.value)

    _age(arch, tid, 3)
    row = [t for t in tasks.list_tasks(arch) if t["id"] == tid][0]
    assert row["stale"] is True and row["idle"] == "3 h" and row["holder"] == "claude-code·7f3a"
    out = tasks.checkout_task(arch, tid, holder="cli·1111")
    assert out["holder"] == "cli·1111" and out["stale"] is False
    assert any("taken over from claude-code·7f3a (stale, idle 3 h)" in l for l in out["log"])


def test_forced_takeover_logs_the_reason(arch):
    tid = _task(arch)
    tasks.checkout_task(arch, tid, holder="a·0001")
    out = tasks.checkout_task(arch, tid, holder="b·0002", force=True, reason="the person said so")
    assert any("taken over from a·0001 (forced: the person said so)" in l for l in out["log"])


def test_stale_after_comes_from_hydra_yaml(arch):
    from hydra.archive import manifest
    assert tasks.stale_after(arch) == timedelta(hours=2)
    manifest.set_top(manifest.path(arch), "tasks", {"stale_after": "30m"})
    assert tasks.stale_after(arch) == timedelta(minutes=30)
    tid = _task(arch)
    tasks.checkout_task(arch, tid, holder="a·0001")
    _age(arch, tid, 1)
    assert tasks.get_task(arch, tid)["stale"] is True


def test_activity_refreshes_the_lease(arch):
    tid = _task(arch)
    tasks.checkout_task(arch, tid, holder="a·0001")
    for call in (lambda: tasks.add_to_task(arch, tid, code="Z1", step="one more"),
                 lambda: tasks.step_task(arch, tid, "Z1", result="did it", holder="a·0001"),
                 lambda: tasks.log_action(arch, tid, "save x: 1 records")):
        _age(arch, tid, 3)
        assert tasks.get_task(arch, tid)["stale"]
        call()
        assert not tasks.get_task(arch, tid)["stale"]


# ---- the CLI ----------------------------------------------------------------------

def test_cli_status_log_unlock(arch):
    tid = _task(arch)
    assert cli(["task", "checkout", str(arch), tid, "--holder", "claude-code·7f3a"]) == 0
    out = []
    assert ctask.main(["status", str(arch)], say=out.append) == 0
    text = "\n".join(out)
    assert tid in text and "claude-code·7f3a" in text and "idle" in text and "next:" in text
    out.clear()
    assert ctask.main(["log", str(arch), tid], say=out.append) == 0
    assert any("checkout by claude-code·7f3a" in l for l in out)
    with pytest.raises(SystemExit):
        ctask.main(["unlock", str(arch), tid], say=out.append)               # --reason is required
    assert ctask.main(["unlock", str(arch), tid, "--reason", "owner asked"], say=out.append) == 0
    t = tasks.get_task(arch, tid)
    assert t["status"] == "open" and t["holder"] is None
    assert any("unlock: owner asked (was claude-code·7f3a)" in l for l in t["log"])
    assert tasks.status(arch)["tasks"] == []


def test_a_writing_command_leaves_no_lock_behind(arch):
    assert cli(["task", "new", str(arch), "--title", "x", "--workflow", "enrich", "--confirm"]) == 0
    assert not writelock.path(arch).exists()
