"""history/rewrite.py — the rewrites asked for by name: `squash` (a run of snapshots as one change) and
`relabel` (a branch's authors under one name); `describe_range` says what changed between two snapshots.
"""
from __future__ import annotations

from pathlib import Path

from hydra.archive import layout
from hydra.archive.history import store, read


def _line(root) -> tuple[str, list[str]]:
    """The current branch and its snapshots, oldest first; refused on a merge (only a straight line is rewritten)."""
    branch, top = store.head(root)
    if not branch or not top:
        raise store.HistoryError("this works on a branch with snapshots; switch to one first")
    if store.dirty(root):
        raise store.HistoryError("some changes are not in a snapshot yet: take one (`history snapshot`) first")
    chain, cur = [], top
    while cur:
        s = store.snap(root, cur)
        if len(s["parents"]) > 1:
            raise store.HistoryError(f"{cur[:12]} is a merge; history with merges is not rewritten")
        chain.append(cur)
        cur = s["parents"][0] if s["parents"] else None
    return branch, chain[::-1]


def _guard(root, branch: str, old: set[str]) -> None:
    users = [f"branch {b}" for b, s in store.branches(root).items() if b != branch and store.ancestors(root, s) & old]
    users += [f"tag {t}" for t, s in store.tags(root).items() if s in old]
    if users:
        raise store.HistoryError(f"{', '.join(users)} depend on snapshots this would rewrite")


def _replay(root, parent: str | None, rest: list[str], change=lambda s: s) -> list[str]:
    """Write `rest` (oldest first) again on top of `parent`, each through `change`; -> the new ids.
    The files of each are unchanged; only parents (and what `change` alters) differ, so ids do (a
    snapshot nothing changes keeps its id)."""
    out = []
    for sid in rest:
        s = {k: v for k, v in store.snap(root, sid).items() if k != "id"}
        parent = store._write_snap(root, change({**s, "parents": [parent] if parent else []}))
        out.append(parent)
    return out


def _finish(root, branch: str, new: list[str], old: list[str]) -> dict:
    """Point the branch at the last of `new`; delete the `old` snapshots the new line no longer holds."""
    store._set_ref(root, f"heads/{branch}", new[-1])
    store._set_head(root, branch)
    keep = set(new)
    for x in old:
        if x not in keep:
            store._snap_path(root, x).unlink(missing_ok=True)
    return read.gc(root)


@store._locked
def squash(root, since: str | None, message: str, who: str | None = None, *, until: str | None = None,
           confirm: bool = False) -> dict:
    """Make the snapshots after `since` up to `until` (default HEAD) one snapshot with `message` and `who`
    as its author: the change as a reader should see it. `since` None starts at the branch's first
    snapshot. Snapshots after `until` are written again on top, unchanged but for their ids. The working
    files are untouched; the old snapshots are deleted (with stored contents only they used), so their
    messages and authors leave the archive. Refused across a merge, or when another branch or a tag
    depends on a snapshot it rewrites. Without `confirm`: a preview."""
    root = Path(root)
    branch, line = _line(root)
    base = store.resolve(root, since) if since else None
    end = store.resolve(root, until) if until else line[-1]
    if (base and base not in line) or end not in line:
        raise store.HistoryError("`since` and `until` must be snapshots of this branch")
    i0, i1 = (line.index(base) + 1 if base else 0), line.index(end)
    group, rest = line[i0:i1 + 1], line[i1 + 1:]
    if not group:
        raise store.HistoryError("nothing to squash between `since` and `until`")
    _guard(root, branch, set(group) | set(rest))
    snaps = [store.snap(root, x) for x in group]
    preview = {"snapshots": len(group), "from": group[0][:12], "to": group[-1][:12],
               "first": snaps[0]["time"], "last": snaps[-1]["time"], "rewritten_after": len(rest),
               "authors": sorted({x.get("author", "") for x in snaps}), "message": message.strip(),
               "author": who or store.author(root), "changes": describe_range(root, base, end)}
    if not confirm:
        return {**preview, "next": "call again with confirm to replace these snapshots with one"}
    new = store._write_snap(root, {"parents": [base] if base else [], "files": snaps[-1]["files"],
                             "message": message.strip(), "author": who or store.author(root), "auto": False,
                             "time": snaps[-1]["time"], "squashed": len(group)})
    line_new = [new] + _replay(root, new, rest)
    freed = _finish(root, branch, line_new, group + rest)
    return {**preview, "squashed_into": new, "tip": line_new[-1], "freed": freed}


@store._locked
def relabel(root, name: str, replace: str | None = None, *, confirm: bool = False) -> dict:
    """Write every snapshot of the current branch again with `name` as its author, where its author is
    `replace` (default: every author that is a person: not an `agent:` one), and with the absolute paths
    in automatic messages cut to file names (they carry user names too). For an archive to be shared
    without the personal names its working snapshots carried. Without `confirm`: a preview."""
    root = Path(root)
    branch, line = _line(root)
    hit = lambda a: (a == replace) if replace else not str(a).startswith("agent:")

    def change(s):
        s = {**s, "author": name} if hit(s.get("author", "")) else s
        return {**s, "message": read.plain_command(s.get("message", ""))} if s.get("auto") else s
    authors = sorted({store.snap(root, x).get("author", "") for x in line})
    touched = [x for x in line if change(store.snap(root, x)) != store.snap(root, x)]
    preview = {"snapshots": len(line), "relabelled": len(touched), "authors_now": authors,
               "authors_after": sorted({name if hit(a) else a for a in authors})}
    if not confirm or not touched:
        return {**preview, **({"next": "call again with confirm to rewrite the authors"} if touched else {})}
    _guard(root, branch, set(line))
    new = _replay(root, None, line, change)
    freed = _finish(root, branch, new, line)
    return {**preview, "tip": new[-1], "freed": freed}


def describe_range(root, a: str | None, b: str) -> dict:
    """What changed between snapshot `a` (None: nothing) and `b`, as `describe` puts one snapshot."""
    fa = store.snap(root, a)["files"] if a else {}
    out = {"collections": [], "published": 0}
    for c in read._diff_files(root, fa, store.snap(root, b)["files"]):
        if "records" in c and not c["path"].startswith(layout.SOURCE_ENTRIES + "/"):
            r = c["records"]
            out["collections"].append({"name": read._collection_name(c["path"]), "added": len(r["added"]),
                                       "changed": len(r["changed"]), "removed": len(r["removed"])})
        elif "hs" in c:
            out["published"] += len(c["hs"]["added"]) + len(c["hs"]["changed"])
    return out
