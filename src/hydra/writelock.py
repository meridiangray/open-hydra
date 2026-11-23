"""writelock.py — one writer at a time per archive.

    with writelock.hold(root, holder="cli·7f3a"):   # every command, wiki POST and MCP tool that writes
        ...
    writelock.status(root)                            # {holder, pid, since} of the writer now, else None

`<archive>/.hydra/write.lock` names the writer (holder, pid, since) for as long as it writes. It is
re-entrant within a process (a wiki POST that rebuilds takes it again without waiting). A second writer waits
up to `WAIT` seconds, then raises `Busy` (`.payload`: {error: "busy", why, do}). A lock whose process is gone
is cleared."""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

WAIT = 5.0
REL = ".hydra/write.lock"
_mine: dict[str, list] = {}                 # resolved archive -> [RLock, depth]
_guard = threading.Lock()


class Busy(RuntimeError):
    def __init__(self, payload: dict):
        super().__init__(f"busy: {payload['why']}")
        self.payload = payload


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return k.GetLastError() == 5                 # access denied: it exists
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def path(root) -> Path:
    return Path(root) / REL


def _read(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def status(root) -> dict | None:
    """The writer now ({holder, pid, since}), or None (no lock, or its process is gone)."""
    d = _read(path(root))
    return d if d and alive(d.get("pid")) else None


def _since_words(since: str | None) -> str:
    try:
        t = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
        s = int((datetime.now(timezone.utc) - t).total_seconds())
    except (TypeError, ValueError):
        return "a moment ago"
    return f"{s} s ago" if s < 90 else f"{s // 60} min ago"


def _busy(d: dict | None) -> Busy:
    who = (d or {}).get("holder") or "another process"
    return Busy({"error": "busy", "why": f"{who} is writing since {(d or {}).get('since') or '?'} "
                 f"({_since_words((d or {}).get('since'))})", "do": "try again"})


def _take(p: Path, holder: str, wait: float) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"holder": holder, "pid": os.getpid(), "since": _now()}).encode()
    end = time.monotonic() + wait
    while True:
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            d = _read(p)
            if d is None or not alive(d.get("pid")) or (d.get("pid") == os.getpid() and p not in _held_files):
                if _read(p) == d:                       # still the same dead lock: clear it
                    with contextlib.suppress(OSError):
                        p.unlink()
                continue
            if time.monotonic() >= end:
                raise _busy(d)
            time.sleep(0.05)
            continue
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        return


_held_files: set = set()


@contextlib.contextmanager
def hold(root, holder: str | None = None, wait: float | None = None):
    """Take the archive's write lock for the block. Re-entrant in this process; Busy after `wait` seconds."""
    key = str(Path(root).resolve())
    wait = WAIT if wait is None else wait
    with _guard:
        slot = _mine.setdefault(key, [threading.RLock(), 0])
    if not slot[0].acquire(timeout=wait):               # another thread of this process is writing
        raise _busy(status(root))
    try:
        if slot[1] == 0:
            p = path(root)
            if holder is None:
                from hydra import tasks
                holder = tasks.process_holder()
            _take(p, holder, wait)
            _held_files.add(p)
        slot[1] += 1
        try:
            yield
        finally:
            slot[1] -= 1
            if slot[1] == 0:
                p = path(root)
                _held_files.discard(p)
                with contextlib.suppress(OSError):
                    p.unlink()
    finally:
        slot[0].release()
