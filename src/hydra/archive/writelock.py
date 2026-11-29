"""writelock.py — one writer at a time per archive.

    with writelock.hold(root, holder="cli·7f3a"):   # every command, wiki POST and MCP tool that writes
        ...
    writelock.status(root)                            # {holder, pid, since, host} of the writer now, else None

`<archive>/.hydra/write.lock` names the writer for as long as it writes: {holder, pid, since, host, token, beat}.
It is re-entrant within a process (a wiki POST that rebuilds takes it again without waiting). A second writer waits
up to `WAIT` seconds, then raises `Busy` (`.payload`: {error: "busy", why, do}). A lock whose writer is gone is
cleared.

How a lock is taken and judged (hydra-docs plans/health-check.md M3; tracker CZ3):

- **Whole or not at all.** The body is written to a temp file and hard-linked into place (`os.link` fails when the
  lock exists), so the lock file never exists empty. Where links are not supported (FAT, some shares) it falls back
  to create-exclusive-then-write; a lock file that cannot be read is then someone's lock being made, and is cleared
  only once it has stayed unreadable and unchanged for `GRACE` seconds.
- **Whose process.** Windows and WSL processes share an archive, and a pid means nothing on the other side
  (Windows rounds a WSL pid to an unrelated process; WSL never finds a Windows pid). `host` names where the writer
  runs (`nt:<computer>`, `wsl:<distro>:<computer>`, `linux:<computer>`, ...). A lock with this process's host is
  judged by its pid; a lock with no host (written before hosts were recorded) too.
- **Heartbeat.** While it holds the lock, a writer touches the file every `BEAT` seconds from a daemon thread. A
  lock from another host is judged by that alone: it is dead when its last touch is more than `DEAD_AFTER` seconds
  old by the clock, and, before a waiter clears it, its file has also stayed unchanged for `CONFIRM` seconds while
  the waiter watched (so a clock that runs ahead on one side never clears a live writer's lock).
- **Release** deletes the lock only while it still carries this holder's token."""
from __future__ import annotations

import contextlib
import json
import os
import platform
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hydra.records.holders import process_holder

WAIT = 5.0
BEAT = 1.0                                  # a holder touches its lock this often
DEAD_AFTER = 10.0                           # a foreign lock untouched this long (by the clock) is dead ...
CONFIRM = 3.0                               # ... once a waiter has also seen it unchanged this long
GRACE = 2.0                                 # an unreadable lock file is one being made, for this long
REL = ".hydra/write.lock"
_mine: dict[str, list] = {}                 # resolved archive -> [RLock, depth]
_guard = threading.Lock()
_held: dict[str, dict] = {}                 # resolved lock file -> {"token", "stop": Event} while this process holds it
_watch: dict[tuple, float] = {}             # (lock file, what it looked like) -> when a waiter first saw it so
_no_link: set[str] = set()                  # folders where os.link is not supported


def _host_id() -> str:
    node = platform.node() or "?"
    if os.name == "nt":
        return f"nt:{node}"
    if os.environ.get("WSL_DISTRO_NAME") or "microsoft" in platform.release().lower():
        return f"wsl:{os.environ.get('WSL_DISTRO_NAME') or '?'}:{node}"
    return f"{sys.platform}:{node}"


HOST = _host_id()


class Busy(RuntimeError):
    def __init__(self, payload: dict):
        super().__init__(f"busy: {payload['why']}")
        self.payload = payload


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def alive(pid) -> bool:
    """Is process `pid` of this machine and OS running?"""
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


def _stat(p: Path):
    try:
        return os.stat(p)
    except OSError:
        return None


def ours(d: dict) -> bool:
    """Was this lock written on this host and OS (or before hosts were recorded), so its pid can be checked here?"""
    return d.get("host") in (None, HOST)


def _key(p: Path) -> str:
    return str(Path(p).resolve())


def _dead_after(d: dict) -> float:
    try:
        return max(DEAD_AFTER, 5 * float(d.get("beat") or BEAT))
    except (TypeError, ValueError):
        return DEAD_AFTER


def _live(p: Path, d: dict | None, st) -> bool:
    """Is the lock `d` (file stat `st`) held by a running writer, as far as one look can tell?"""
    if st is None:
        return False
    if d is None:                                         # being made, or left damaged: held while young
        return abs(time.time() - st.st_mtime) < DEAD_AFTER
    if ours(d):
        if d.get("pid") == os.getpid():                   # this process: held only while hold() has it
            return (_held.get(_key(p)) or {}).get("token") == d.get("token")
        return alive(d.get("pid"))
    return time.time() - st.st_mtime <= _dead_after(d)    # another host: its heartbeat, by this side's clock


def status(root) -> dict | None:
    """The writer now ({holder, pid, since, host}), or None (no lock, or its writer is gone)."""
    p = path(root)
    st, d = _stat(p), _read(p)
    if not _live(p, d, st):
        return None
    if d is None:
        return {"holder": None, "pid": None, "since": None, "host": None}
    return {k: d.get(k) for k in ("holder", "pid", "since", "host")}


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


def _clearable(p: Path, d: dict | None, st) -> bool:
    """May a waiter clear this lock now? Ours: its pid is gone. Unreadable: unchanged for GRACE seconds of watching.
    Foreign: its heartbeat is stale by the clock and the file has stayed unchanged for CONFIRM seconds of watching."""
    if st is None:
        return False
    if d is not None and ours(d):
        return not _live(p, d, st)
    if d is not None and _live(p, d, st):
        return False
    look = (p, d.get("token") if d else None, st.st_size, st.st_mtime_ns)
    now = time.monotonic()
    first = _watch.setdefault(look, now)
    for k in [k for k in _watch if k[0] == p and k != look]:
        _watch.pop(k, None)
    return now - first >= (GRACE if d is None else CONFIRM)


def _clear(p: Path, d: dict | None) -> None:
    """Remove the dead lock `d`, and only it: it is renamed aside first (one step), then checked. A lock another
    waiter made in between is put back."""
    grave = p.with_name(f"{p.name}.{uuid.uuid4().hex[:8]}.dead.part")
    try:
        os.rename(p, grave)
    except OSError:
        return
    got = _read(grave)
    if (got or {}).get("token") != (d or {}).get("token") or (d is None and got is not None):
        try:                                         # someone else's new lock: back in place, unless a third took it
            os.link(grave, p)
        except FileExistsError:
            pass
        except OSError:                              # no hard links: a rename (on Windows it never overwrites)
            with contextlib.suppress(OSError):
                os.rename(grave, p)
    with contextlib.suppress(OSError):
        grave.unlink()
    _watch.clear()


def _create(p: Path, body: bytes) -> bool:
    """Make the lock file with `body`, whole, unless it exists. -> True when this call made it."""
    folder = str(p.parent)
    if folder not in _no_link:
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.part")
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(body)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, p)
                return True
            except FileExistsError:
                return False
            except OSError:                               # no hard links here: fall back below
                _no_link.add(folder)
        finally:
            with contextlib.suppress(OSError):
                tmp.unlink()
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0))
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    return True


def _take(p: Path, holder: str, wait: float) -> str:
    p.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    body = json.dumps({"holder": holder, "pid": os.getpid(), "since": _now(), "host": HOST,
                       "token": token, "beat": BEAT}).encode()
    end = time.monotonic() + wait
    quick = 0
    while True:
        if _create(p, body):
            return token
        d, st = _read(p), _stat(p)
        if st is None or _clearable(p, d, st):            # released just now, or dead: try again at once
            if st is not None:
                _clear(p, d)
            quick += 1
            if quick <= 3:
                continue
        if time.monotonic() >= end:                       # (a lock that cannot be cleared still ends in Busy)
            raise _busy(d)
        time.sleep(0.05)


def _touch(p: Path, token: str) -> bool:
    """Refresh the lock's heartbeat while it is still this holder's. -> False once it is not."""
    d = _read(p)
    if d is None:
        return _stat(p) is not None                       # a read that met a write: try at the next beat
    if d.get("token") != token:
        return False
    with contextlib.suppress(OSError):
        os.utime(p, None)
    return True


def _beat(p: Path, token: str, stop: threading.Event) -> None:
    while not stop.wait(BEAT):
        if not _touch(p, token):
            return


def _release(p: Path, token: str) -> None:
    """Delete the lock if it still names this holder (a lock another writer took over stays theirs)."""
    for i in range(20):
        d = _read(p)
        if d is None and _stat(p) is not None and i < 19:
            time.sleep(0.02)                              # a reader had it open: look again
            continue
        if (d or {}).get("token") != token:
            return
        try:
            p.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:                                   # Windows: a reader has it open
            time.sleep(0.05)


def held(root) -> bool:
    """Does this process hold the archive's write lock now (inside a `hold`)?"""
    slot = _mine.get(str(Path(root).resolve()))
    return bool(slot and slot[1] > 0)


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
                holder = process_holder()
            token = _take(p, holder, wait)
            stop = threading.Event()
            _held[_key(p)] = {"token": token, "stop": stop}
            threading.Thread(target=_beat, args=(p, token, stop), name="hydra-lock-beat", daemon=True).start()
        slot[1] += 1
        try:
            yield
        finally:
            slot[1] -= 1
            if slot[1] == 0:
                p = path(root)
                mine = _held.pop(_key(p), None)
                if mine:
                    mine["stop"].set()
                    _release(p, mine["token"])
    finally:
        slot[0].release()
