"""readers.py — whether a reader's request is being served, for background work to step aside.

The live wiki runs in one Python process: a background thread that computes (an entry's place leads reading the
register's names, the warm-up) holds the interpreter while it runs, and a reader's page waits behind it. Such work
calls `pause()` between its steps (never while holding a lock): while a reader's request is in flight, or was a
moment ago, it waits, at most `cap` seconds, so the page goes first.

    enter() / leave()      the server, around each reader request (not its own warm-up requests)
    pause(cap)             background work, between steps; a no-op on a reader's own request thread
    background()           marks the calling thread as background work (pause() only ever waits there)
"""
from __future__ import annotations

import threading
import time

QUIET = 0.25                    # seconds after a reader's request in which background work still waits (the next one is often close behind)
_state = {"n": 0, "at": 0.0}
_lock = threading.Lock()
_bg = threading.local()


def enter() -> None:
    with _lock:
        _state["n"] += 1


def leave() -> None:
    with _lock:
        _state["n"] = max(0, _state["n"] - 1)
        _state["at"] = time.monotonic()


def busy() -> bool:
    return bool(_state["n"]) or time.monotonic() - _state["at"] < QUIET


def background() -> None:
    _bg.on = True


def pause(cap: float = 3.0) -> None:
    if not getattr(_bg, "on", False):
        return
    end = time.monotonic() + cap
    while busy() and time.monotonic() < end:
        time.sleep(0.02)
