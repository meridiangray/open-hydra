"""favorites.py — the entities a reader keeps close, in the order they put them: the Favorites tab of the views' side
column. A reader preference, not a fact: one ordered list of entity ids (the pages' `body`, the id `#sel=` carries) in
`.hydra/ui/favorites.json`, per archive, so it outlives a rebuild and the desktop app's changing port. No history step,
no record, nothing the build reads. An id no page resolves any more is dropped when listing."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from hydra.archive import layout

_LOCK = threading.Lock()
MAX = 500


def _file(root) -> Path:
    return Path(root) / layout.UI_DIR / "favorites.json"


def _read(root) -> list[str]:
    try:
        got = json.loads(_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    ids = got.get("ids") if isinstance(got, dict) else None
    out: list[str] = []
    for x in ids if isinstance(ids, list) else ():
        if isinstance(x, str) and x and x not in out:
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
