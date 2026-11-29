"""favorites.py — the entities a reader keeps close, in the order they put them: the Favorites tab of the views' side
column. A reader preference, not a fact: one ordered list of entity ids (the pages' `body`, the id `#sel=` carries) in
`.hydra/ui/favorites.json`, per archive, so it outlives a rebuild and the desktop app's changing port. No record,
nothing the build reads. An id no page resolves any more is dropped when listing. An entry whose H the last build only
computed has it published when it is added (`entities.keep`, one history step), so the id it is kept under cannot
move; an archive this process may not write (read-only, or another writer's) keeps the favourite all the same."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from hydra.archive import layout, writelock
from hydra.archive.history import store as history
from hydra.records import entities
from hydra.universe import hid, redirects

_LOCK = threading.Lock()
MAX = 500


def _file(root) -> Path:
    return Path(root) / layout.FAVORITES


def _keep(root, body: str) -> None:
    """Publish a computed H before it is kept here; the favourite stands whether or not the archive can be written."""
    if not hid.BODY.match(body) or not entities.computed(root, body):
        return
    try:
        with writelock.hold(root, "favorites", wait=0), history.hold(root, f"favorite: H-{body} published", "favorites"):
            entities.keep(root, body, by="favorite")
    except (writelock.Busy, OSError, RuntimeError):
        pass                                     # not writable now: `check` names a favourite on a computed H


def _read(root) -> list[str]:
    try:
        got = json.loads(_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    ids = got.get("ids") if isinstance(got, dict) else None
    out: list[str] = []
    for x in ids if isinstance(ids, list) else ():
        x = redirects.live(root, x) if isinstance(x, str) and x else None      # a merged entry: its live body
        if x and x not in out:
            out.append(x)
    return out


def _write(root, ids: list[str]) -> None:
    f = _file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"ids": ids}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def listing(root, known) -> list[str]:
    """The favourites in order, those `known` (a container of entity ids) still resolving."""
    with _LOCK:
        return [b for b in _read(root) if b in known]


def add(root, known, body: str, before: str | None = None) -> list[str]:
    """Put `body` in the list, at the end or before `before`; one already in the list moves."""
    if body not in known:
        raise ValueError("No such entity")
    _keep(root, body)
    with _LOCK:
        ids = [b for b in _read(root) if b in known and b != body]
        at = ids.index(before) if before in ids else len(ids)
        ids.insert(at, body)
        _write(root, ids[:MAX])
        return ids[:MAX]


def remove(root, known, body: str) -> list[str]:
    with _LOCK:
        ids = [b for b in _read(root) if b in known and b != body]
        _write(root, ids)
        return ids


def act(root, known, data: dict) -> list[str]:
    """One change from the page: {op: add, id, before?} or {op: remove, id}; the list after it."""
    body, op = data.get("id"), data.get("op")
    if not isinstance(body, str):
        raise ValueError("bad request")
    if op == "add":
        before = data.get("before")
        return add(root, known, body, before if isinstance(before, str) else None)
    if op == "remove":
        return remove(root, known, body)
    raise ValueError("bad request")
