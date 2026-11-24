"""worker.py — the place worker: register matching and place leads in a process of their own (P5 in hydra-docs
plans/responsiveness.md).

Matching a written place against the local register (`suggest._places_for`) and reading an entry's text for the places
it names (`labgeo._leads_in`) load the register's town shards and normalise hundreds of thousands of names: seconds of
CPU and several hundred MB. In the page server that work held the interpreter while pages waited, and its memory stayed.
Here it runs in one long-lived child process, started on first need by the live wiki and ended with it:

    w = worker.active()                       # the live wiki's worker, or None (command line, MCP, static export, tests)
    w.submit("places", {...}, done)           # asynchronous: done(result, error) on the worker's reader thread
    w.call("leads", {...}, timeout=30)        # synchronous

Messages are JSON lines over the child's stdin and stdout: {"id", "op", "args"} in, {"id", "ok"} or {"id", "error"} out.
The child runs below normal priority, one job at a time (at most one core), and drops its caches when its working set
passes `LIMIT_MB` (HYDRA_WORKER_MB). It ends when its stdin closes: when the wiki stops it, or when the wiki's process
dies. It computes exactly what the page server computed before; only where changes."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
import hydra

LIMIT_MB = int(os.environ.get("HYDRA_WORKER_MB") or 600)       # the formal expectation: at most this working set, one core
CHILD = "hydra.wiki.placeworker"                                # the child's module (it calls upward, so it is not under geo)
RESTARTS = 3                                                   # deaths within a minute before the wiki works without it


# ---- the page server's side ----------------------------------------------------------------------------------------

class Worker:
    def __init__(self, module: str = CHILD):
        self.module = module                                    # the child's module, run as `-m <module>`
        self.proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._next = 0
        self._waiting: dict[int, tuple] = {}
        self._deaths: list[float] = []
        self.broken = False
        self._out = None                                        # the lines for the child, written by a thread of their own

    @property
    def pid(self) -> int | None:
        return self.proc.pid if self.proc and self.proc.poll() is None else None

    def _start(self) -> None:
        paths = [str(Path(hydra.__file__).resolve().parents[1])]    # labgeo reads kept sources through hydra.api
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]))
        flags = 0x08000000 | 0x00004000 if os.name == "nt" else 0          # CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS
        self.proc = subprocess.Popen([sys.executable, "-m", self.module], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=env, creationflags=flags, close_fds=True)
        import queue
        self._out = queue.SimpleQueue()
        threading.Thread(target=self._read, args=(self.proc,), name="hydra-place-worker", daemon=True).start()
        threading.Thread(target=self._write, args=(self.proc, self._out), name="hydra-place-worker-in", daemon=True).start()

    def _write(self, proc, out) -> None:
        """Lines to the child, in order. A pipe holds a few KB: while the child works, a write waits, and a page's
        request must never be the one waiting (it only queues)."""
        while True:
            item = out.get()
            if item is None:
                break
            jid, line = item
            try:
                proc.stdin.write(line)
                proc.stdin.flush()
            except (OSError, ValueError):
                with self._lock:
                    job = self._waiting.pop(jid, None)
                if job:
                    self._finish(job, None, "the place worker stopped")
        try:
            proc.stdin.close()                                  # the child ends at the end of its input
        except (OSError, ValueError):
            pass

    def _read(self, proc) -> None:
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            with self._lock:
                job = self._waiting.pop(msg.get("id"), None)
            if job:
                self._finish(job, msg.get("ok"), msg.get("error"))
        with self._lock:                                        # the child is gone: what it held fails, the next job starts another
            jobs = list(self._waiting.values())
            self._waiting.clear()
            if self.proc is proc:
                self.proc = None
                now = time.monotonic()
                self._deaths = [t for t in self._deaths if now - t < 60] + [now]
                self.broken = len(self._deaths) > RESTARTS
        for job in jobs:
            self._finish(job, None, "the place worker stopped")

    @staticmethod
    def _finish(job, ok, error) -> None:
        event, box, done = job
        box[:] = [ok, error]
        event.set()
        if done:
            try:
                done(ok, error)
            except Exception:
                pass

    def submit(self, op: str, args: dict, done=None) -> tuple:
        """Send one job; -> (event, box): box holds [result, error] once the event is set. `done(result, error)` is
        called then, on the reader thread."""
        event, box = threading.Event(), []
        with self._lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            self._next += 1
            jid = self._next
            self._waiting[jid] = (event, box, done)
            out = self._out
        out.put((jid, (json.dumps({"id": jid, "op": op, "args": args}, ensure_ascii=False) + "\n").encode("utf-8")))
        return event, box

    def call(self, op: str, args: dict, timeout: float | None = None):
        event, box = self.submit(op, args)
        if not event.wait(timeout):
            raise TimeoutError(f"the place worker did not answer {op} in {timeout} s")
        if box[1]:
            raise RuntimeError(box[1])
        return box[0]

    def stop(self) -> None:
        with self._lock:
            proc, self.proc, out = self.proc, None, self._out
        if proc is None:
            return
        out.put(None)                                           # after what is queued, the input closes and the child ends
        try:
            proc.wait(3)
        except Exception:
            proc.kill()


_ACTIVE: list = [None, 0]                                       # [the worker, live wikis using it]
_GUARD = threading.Lock()


def enable(module: str = CHILD) -> Worker:
    """A live wiki starts using the worker (it starts on the first job). `module` is the child it runs."""
    with _GUARD:
        if _ACTIVE[0] is None:
            _ACTIVE[0] = Worker(module)
        _ACTIVE[1] += 1
        return _ACTIVE[0]


def disable() -> None:
    """A live wiki stopped; the last one stops the worker."""
    with _GUARD:
        _ACTIVE[1] = max(0, _ACTIVE[1] - 1)
        if _ACTIVE[1] or _ACTIVE[0] is None:
            return
        w, _ACTIVE[0] = _ACTIVE[0], None
    w.stop()


def active() -> Worker | None:
    """The live wiki's worker, unless none runs here (then the work is done in place, as before) or it keeps dying."""
    w = _ACTIVE[0]
    if w is None or w.broken or os.environ.get("HYDRA_NO_WORKER"):
        return None
    return w


# ---- the child's side: `_memory` here (both sides read it); the child itself is wiki/placeworker.py ------------------

def _memory() -> dict:
    """This process's working set and private bytes (MB) and its CPU seconds."""
    out = {"cpu_s": round(time.process_time(), 2)}
    try:
        if os.name == "nt":
            import ctypes
            import ctypes.wintypes as W

            class PMC(ctypes.Structure):
                _fields_ = [("cb", W.DWORD), ("PageFaultCount", W.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, W.DWORD]
            p = PMC()
            p.cb = ctypes.sizeof(p)
            ctypes.windll.psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(p), p.cb)
            out.update(ws_mb=round(p.WorkingSetSize / 2**20), private_mb=round(p.PagefileUsage / 2**20),
                       peak_mb=round(p.PeakWorkingSetSize / 2**20))
        else:
            pages = int(Path("/proc/self/statm").read_text().split()[1])
            out.update(ws_mb=round(pages * os.sysconf("SC_PAGE_SIZE") / 2**20))
    except Exception:
        pass
    return out


