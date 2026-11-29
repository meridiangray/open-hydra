"""history/fetch.py — bring a branch home from another archive that shares this one's history: the snapshots and
stored files `root` lacks are copied over, then `refs/heads/<branch>` is set. Snapshots and objects are
content-addressed, so the copy is a union with no clash; only the ref can disagree, and an existing branch that is
not an ancestor of the incoming one is never overwritten.
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive.history import store


@store._locked
def fetch(root, other_root, branch: str) -> dict:
    """Copy `branch` of the archive at `other_root` into `root` -> {branch, head, snapshots, objects, moved}
    (`snapshots` and `objects` count what was copied; `moved` whether the ref changed). Fetching again copies
    nothing. Refuses when `root` already has the branch at a snapshot that is not an ancestor of the incoming one."""
    root, other_root = Path(root), Path(other_root)
    if not store.REF.match(branch):
        raise store.HistoryError(f"'{branch}' cannot name a branch")
    incoming = store.branches(other_root).get(branch)
    if not incoming:
        raise store.HistoryError(f"no branch {branch} in {other_root}")
    have = store.branches(root).get(branch)
    incoming_line = store.ancestors(other_root, incoming)
    if have and have != incoming and have not in incoming_line:
        raise store.HistoryError(f"branch {branch} exists here at {have[:12]}, which is not part of the "
                                 f"incoming {incoming[:12]}; not overwritten")
    snaps = objects = 0
    for sid in sorted(incoming_line):
        for sha in sorted(set(store.snap(other_root, sid)["files"].values())):
            if not store._obj(root, sha).is_file():
                store.put(root, store.get(other_root, sha))
                objects += 1
        dest = store._snap_path(root, sid)
        if not dest.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(store._snap_path(other_root, sid).read_bytes())
            snaps += 1
    moved = have != incoming
    if moved:
        store._set_ref(root, f"heads/{branch}", incoming)
    return {"branch": branch, "head": incoming, "snapshots": snaps, "objects": objects, "moved": moved}
