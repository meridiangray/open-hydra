"""history/branches.py — branches and tags, and writing a snapshot's files back: `switch`,
`create_branch`, `delete_branch`, `tag`, `restore`.
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive.history import store


# --------------------------------------------------------------- write files

def _write_files(root, files: dict[str, str], only: list[str] | None = None) -> list[str]:
    """Make the working files equal `files` (or just the paths in `only`). -> paths changed."""
    root = Path(root)
    now = store.tracked(root)
    targets = set(files) | set(now) if only is None else set(only)
    changed = []
    for rel in sorted(targets):
        if not store._safe(rel):
            raise store.HistoryError(f"refusing path {rel!r}")
        dest = root / rel
        if rel in files:
            data = store.get(root, files[rel])
            if not dest.is_file() or dest.read_bytes() != data:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                changed.append(rel)
        elif dest.is_file() and rel in now:
            dest.unlink()
            changed.append(rel)
    return changed


@store._locked
def switch(root, branch: str, create: bool = False) -> list[str]:
    """Make `branch` current and the working files its snapshot. Refuses unsnapshotted changes."""
    root = Path(root)
    if not store.REF.match(branch):
        raise store.HistoryError(f"'{branch}' cannot name a branch")
    cur_branch, cur = store.head(root)
    if store.dirty(root):
        raise store.HistoryError("there are changes since the last snapshot; `history snapshot` them first "
                           "(or `history restore` to drop them)")
    exists = branch in store.branches(root)
    if create:
        if exists:
            raise store.HistoryError(f"branch {branch} exists")
        if not cur:
            raise store.HistoryError("no snapshot yet to branch from; `history snapshot` first")
        store._set_ref(root, f"heads/{branch}", cur)
        store._set_head(root, branch)
        return []
    if not exists:
        raise store.HistoryError(f"no branch {branch} (create it with `history branch {branch}`)")
    target = store.branches(root)[branch]
    changed = _write_files(root, store.snap(root, target)["files"])
    store._set_head(root, branch)
    return changed


def create_branch(root, name: str, at: str | None = None) -> str:
    if not store.REF.match(name):
        raise store.HistoryError(f"'{name}' cannot name a branch")
    if name in store.branches(root):
        raise store.HistoryError(f"branch {name} exists")
    sid = store.resolve(root, at)
    store._set_ref(root, f"heads/{name}", sid)
    return sid


def delete_branch(root, name: str) -> None:
    if name not in store.branches(root):
        raise store.HistoryError(f"no branch {name}")
    if store.head(root)[0] == name:
        raise store.HistoryError(f"{name} is the current branch")
    (store._h(root) / "refs" / "heads" / name).unlink()


def tag(root, name: str, at: str | None = None) -> str:
    if not store.REF.match(name):
        raise store.HistoryError(f"'{name}' cannot name a tag")
    if name in store.tags(root):
        raise store.HistoryError(f"tag {name} exists")
    sid = store.resolve(root, at)
    store._set_ref(root, f"tags/{name}", sid)
    return sid


def delete_tag(root, name: str) -> str:
    """Remove a tag (the snapshot it named stays). -> the snapshot id it named."""
    sid = store.tags(root).get(name)
    if sid is None:
        raise store.HistoryError(f"no tag {name}")
    top = store._h(root) / "refs" / "tags"
    p = top / name
    p.unlink()
    for d in p.parents:                      # `run/x/start` leaves `run/x` empty: tidy up to the tags folder
        if d == top or any(d.iterdir()):
            break
        d.rmdir()
    return sid


@store._locked
def restore(root, ref: str, paths: list[str] | None = None, message: str = "",
            who: str | None = None) -> tuple[list[str], str | None]:
    """Working files (or `paths`, files or folders) back to `ref`, then a snapshot of the result."""
    sid = store.resolve(root, ref)
    files = store.snap(root, sid)["files"]
    only = None
    if paths:
        now = store.tracked(root)
        wanted = [p.strip("/").replace("\\", "/") for p in paths]
        only = [r for r in set(files) | set(now) if any(r == w or r.startswith(w + "/") for w in wanted)]
        if not only:
            raise store.HistoryError(f"no file under {', '.join(wanted)} in {sid} or the archive")
    changed = _write_files(root, files, only)
    new = store.snapshot(root, message or f"restore {', '.join(paths) if paths else 'all files'} from {sid[:12]}",
                   who=who) if changed else None
    return changed, new
