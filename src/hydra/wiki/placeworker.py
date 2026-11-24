"""placeworker.py — the place worker's child process: `python -m hydra.wiki.placeworker`.

The page server's side (starting the child, sending it jobs) is geo/worker.py; this is the child it starts. It lives in
the wiki layer because the jobs call upward: `suggest._places_for` matches a written place against the register, and
`labgeo` reads an entry's text for the places it names. Messages are JSON lines over stdin and stdout, as worker.py
describes. The child runs below normal priority, one job at a time, and drops its caches when its working set passes
`worker.LIMIT_MB`. It ends when its stdin closes."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from hydra.enrich import suggest
from hydra.geo import register
from hydra.geo.worker import LIMIT_MB, _memory
from hydra.wiki.labels import labgeo


def trim(deep: bool = True) -> None:
    """Drop what the register keeps (its town shards, its normalised names): cheap to load again. `deep` drops the
    names of each country's regions and towns the leads read as well (seconds to make again)."""
    import gc
    if deep:
        labgeo._FINE.clear()
    try:
        st = register.store()
        with st._lock:
            st._shards.clear()
    except Exception:
        pass
    register._norm_name.cache_clear()
    register._words.cache_clear()
    gc.collect()


def _run(op: str, args: dict):
    if op == "places":
        return suggest._places_for(args["text"], list(args.get("countries") or ()))
    if op == "leads":
        return list(labgeo._leads_in(Path(args["root"]), args["page"], set(args.get("held") or ()), args["context"]))
    if op == "prime":                                           # the names of the countries an archive deals in, ahead of need
        reg = register.store()
        labgeo._adm0(reg)
        for cc in args.get("scope") or ():
            labgeo._fine(reg, cc)
        return True
    if op == "stats":
        return _memory()
    if op == "trim":
        trim()
        return _memory()
    raise ValueError(f"no such job: {op}")


def main() -> int:
    proto = os.fdopen(os.dup(1), "wb")                          # the answers; anything else printed goes to stderr
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    if os.name != "nt":
        try:
            os.nice(5)
        except OSError:
            pass
    floor = 0                                                  # the working set after the last trim: no trim again until it grows
    for line in sys.stdin.buffer:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        try:
            reply = {"id": msg.get("id"), "ok": _run(str(msg.get("op")), msg.get("args") or {})}
        except BaseException as exc:                            # an answer for every job, whatever happened
            import traceback
            reply = {"id": msg.get("id"), "error": f"{type(exc).__name__}: {exc}",
                     "trace": traceback.format_exc(limit=6)}
        proto.write((json.dumps(reply, ensure_ascii=False, default=list) + "\n").encode("utf-8"))
        proto.flush()
        ws = _memory().get("ws_mb") or 0
        if ws > max(LIMIT_MB, floor + 100):
            trim(deep=False)                                   # the shards and name caches first: they come back cheaply
            ws = _memory().get("ws_mb") or 0
            if ws > LIMIT_MB * 1.25:
                trim(deep=True)
                ws = _memory().get("ws_mb") or 0
            floor = ws
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
