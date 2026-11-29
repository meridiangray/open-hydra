"""gencache.py — one generation key per archive the live wiki serves (P2 in hydra-docs plans/responsiveness.md).

A cache of something read from an archive keeps it here, under the archive's root and a name:

    gencache.kept(root, "geo.model", make, built=stamp_of_build_files, authored=stamp_of_hand_files)

While a live wiki serves the archive (`live(root)` .. `release(root)`, site.serve does both), what `make()` gave is kept
for the wiki's generation: every value of the archive is dropped together when the generation moves (`advance`: each
reload of the wiki, each build this process runs). No file is looked at per call. Files the build does not write
(collections, hydra.yaml, rules a person edits by hand) may still change between two builds; their stamps
(`authored()`) are compared again once per request (`touch`, at the start of each request the wiki serves), not on
every call.

Without a live wiki (the command line, MCP tools, a static export, tests) nothing is kept on trust: the stamps of both
kinds are compared on every call, as each cache did before.

Each value is per root (a normalised absolute path), so two archives open in one process, or a static export of one
while it is served, never see each other's values."""
from __future__ import annotations

import itertools
import os
import threading

_lock = threading.Lock()
_LIVE: dict[str, dict] = {}         # root -> {"n": live servers, "gen": int, "epoch": int, "build": str}
_VALUES: dict[tuple, tuple] = {}    # (root, name) -> (gen, epoch, built stamp, authored stamp, value)
_HOOKS: list = []                   # called with the root on every advance (module caches not keyed by root)
_GEN = [0]                          # moves on every advance of any root: for caches shared by every archive
_TICK = itertools.count(1)          # every epoch ever given out is new: a kept epoch never meets a later slot's


def key(root) -> str:
    return os.path.normcase(os.path.abspath(str(root)))


def live(root, build: str = "") -> int:
    """A live wiki now serves `root` (counted: two servers of one archive both hold it). -> the generation."""
    k = key(root)
    with _lock:
        slot = _LIVE.setdefault(k, {"n": 0, "gen": 0, "epoch": 0, "build": ""})
        slot["n"] += 1
    return advance(root, build)


def release(root) -> None:
    """The live wiki of `root` stopped: its values go, and calls compare stamps again."""
    k = key(root)
    with _lock:
        slot = _LIVE.get(k)
        if slot is None:
            return
        slot["n"] -= 1
        if slot["n"] <= 0:
            _LIVE.pop(k, None)
        _drop(k)


def advance(root, build: str | None = None) -> int | None:
    """A new generation of `root` (a reload, a build): its kept values are dropped. -> the generation (None: not live)."""
    k = key(root)
    with _lock:
        _GEN[0] += 1
        slot = _LIVE.get(k)
        _drop(k)
        if slot is not None:
            slot["gen"] += 1
            slot["epoch"] = next(_TICK)
            if build is not None:
                slot["build"] = build
        gen = slot["gen"] if slot else None
    for hook in list(_HOOKS):
        try:
            hook(k)
        except Exception:
            pass
    return gen


def touch(root=None) -> None:
    """A request begins (or a write ended): files the build does not own are compared again on next use."""
    with _lock:
        for k, slot in _LIVE.items():
            if root is None or k == key(root):
                slot["epoch"] = next(_TICK)


def generation(root) -> int | None:
    slot = _LIVE.get(key(root))
    return slot["gen"] if slot else None


def epoch(root) -> int | None:
    """The live wiki's current request of `root`: it moves with every request (`touch`) and every `advance`, and never
    repeats. None when no live wiki serves it (then nothing is kept on trust)."""
    slot = _LIVE.get(key(root))
    return slot["epoch"] if slot else None


def build_id(root) -> str:
    """The build id of the generation the live wiki serves ('' when none is known)."""
    slot = _LIVE.get(key(root))
    return slot["build"] if slot else ""


def stamp() -> int:
    """A number that moves whenever any archive moves on: for a cache shared by every archive (flags)."""
    return _GEN[0]


def on_advance(hook) -> None:
    if hook not in _HOOKS:
        _HOOKS.append(hook)


def _drop(k: str) -> None:
    for name in [n for n in _VALUES if n[0] == k]:
        _VALUES.pop(name, None)


def kept(root, name: str, make, built=None, authored=None):
    """make(), kept per archive and name. `built()` stamps the build's files make() reads, `authored()` the others
    (each optional, any comparable value). Live: kept for the generation; `authored()` again once per request. Not
    live: both compared on every call."""
    k = key(root)
    slot = _LIVE.get(k)
    hit = _VALUES.get((k, name))
    if slot is not None:
        gen, epoch = slot["gen"], slot["epoch"]
        if hit is not None and hit[0] == gen:
            if authored is None or hit[1] == epoch:
                return hit[4]
            a = authored()
            if a == hit[3]:
                _VALUES[(k, name)] = (gen, epoch, hit[2], a, hit[4])
                return hit[4]
        else:
            a = authored() if authored is not None else None
        value = make()
        with _lock:
            now = _LIVE.get(k)
            if now is not None and now["gen"] == gen:       # a build moved it on meanwhile: what was read may be older
                _VALUES[(k, name)] = (gen, epoch, None, a, value)
        return value
    b = built() if built is not None else None
    a = authored() if authored is not None else None
    if hit is not None and hit[0] is None and hit[2] == b and hit[3] == a:
        return hit[4]
    value = make()
    _VALUES[(k, name)] = (None, None, b, a, value)
    return value


def forget(root, name: str | None = None) -> None:
    """Drop one kept value of `root` (or all of them) without moving the generation."""
    k = key(root)
    with _lock:
        if name is None:
            _drop(k)
        else:
            _VALUES.pop((k, name), None)


def files_stamp(paths) -> tuple:
    """(size, mtime) of each path, None for a missing one."""
    out = []
    for p in paths:
        try:
            s = os.stat(p)
            out.append((s.st_size, s.st_mtime_ns))
        except OSError:
            out.append(None)
    return tuple(out)
