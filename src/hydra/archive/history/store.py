"""history/store.py (imported as `history`) — snapshots and branches of an archive's authored files.

A snapshot records every file a person or an agent authored, by SHA-256, in
the shape of a pack index; what a build recomputes is never kept, since a
build of the same files gives the same result. Everything lives in
`.hydra/history/`, so it travels inside a `.hydra` file:

    objects/ab/abcdef...     the files, zlib-compressed, stored once per content
    snapshots/<id>.json      {parents, files: {path: sha}, message, author, time, auto}
    refs/heads/<branch>      the snapshot a branch is at
    refs/tags/<tag>          a named snapshot
    HEAD                     "ref: heads/main", or a snapshot id

History is not rewritten behind anyone's back: `restore` and `merge` add snapshots on top. The one
exception is asked for by name: `squash` replaces a branch's latest snapshots with one change (its
message, its author), for a run of working steps that should read as a single change.
`describe` says what a snapshot did in a reader's terms (records added, corrected, removed per
collection; ids made permanent; decisions; settings); the wiki's recent changes and change pages use it.
The unit is the file. `diff` reads inside collections (records by id) and
decision files (decisions by key) only to say what changed; `merge` merges a
collection record by record and the decision files by their own rules.

Two kinds of snapshot: a *step* (`auto`: every writing command takes one, an undo journal) and a *save*
(`kind: save`: a change a person or an agent names, with a message, a description, the entities, sources and
packages it covers, and optionally a detached signature over its canonical JSON). The steps since the previous
save fold under it; nothing is squashed or rewritten.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import yaml

from hydra.archive import layout, secretfiles, yamlcache, writelock
from hydra.cli import style

TRACKED_TOP = (layout.MANIFEST, "wiki.yaml", layout.COLLECTIONS_DIR, layout.INTERNAL, layout.UNIVERSE_DIR)
UNTRACKED = (layout.PARSED_DIR + "/", layout.CACHE_DIR + "/", layout.HISTORY_DIR + "/",
             layout.UNIVERSE_PARSED,      # no slash: also the `.parsed.new-<pid>` / `.parsed.old-<pid>` a killed swap leaves
             layout.UI_DIR + "/",      # a reader's own choices: not authored facts
             layout.FTM_DIR + "/")     # the vendored FtM schema: not authored, pinned by its hash in hydra.yaml
_SKIP_PARTS = {"__pycache__"}
_SKIP_FILES = re.compile(r"(\.bak$|\.part$|^write\.lock$|^\.hydra-activate$|^\.DS_Store$|\.calls\.jsonl$)")   # a task's call log is evidence of the run: an undo must never rewind it
REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
DECISION_FILES = re.compile(r"(^|/)(verdicts\.yaml)$")


class HistoryError(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"hydra: {msg}")


def _locked(fn):
    """Run `fn(root, ...)` under the archive's write lock, so a restore, discard, switch or rewrite cannot run
    between another writer's file write and its step. Re-entrant (a caller that holds the lock is fine); another
    writer's hold gives `writelock.Busy` after `writelock.WAIT` seconds, the same refusal the API's writes give."""
    @functools.wraps(fn)
    def run(root, *a, **kw):
        with writelock.hold(root):
            return fn(root, *a, **kw)
    return run


def _h(root) -> Path:
    return Path(root) / layout.HISTORY_DIR


def enabled(root) -> bool:
    m = Path(root) / layout.MANIFEST
    doc = (yamlcache.parse_kept(m.read_text(encoding="utf-8")) or {}) if m.is_file() else {}
    return doc.get("history", True) not in (False, "off")


def _prefixed(rel: str) -> bool:
    return rel.startswith(UNTRACKED) or (rel + "/").startswith(UNTRACKED)


def _walk(root: Path) -> dict[str, tuple[Path, os.stat_result | None]]:
    """-> {rel: (file, its stat)} for what a snapshot records: one `scandir` walk, sorted. A DirEntry says file or
    symlink without another `stat` (on a slow drive each is a round trip)."""
    out: dict = {}
    result: dict = {}

    def walk(d: str, rel: str) -> None:
        try:
            with os.scandir(d) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            r = f"{rel}/{e.name}"
            if e.name in _SKIP_PARTS or _prefixed(r) or e.is_symlink():
                continue
            if e.is_dir(follow_symlinks=False):
                walk(e.path, r)
            elif e.is_file(follow_symlinks=False) and not _SKIP_FILES.search(e.name):
                out[r] = (Path(e.path), e)

    for top in TRACKED_TOP:
        p = root / top
        if p.is_symlink() or _prefixed(top):
            continue
        if p.is_file():
            if top not in _SKIP_PARTS and not _SKIP_FILES.search(p.name):
                out[top] = (p, None)
        elif p.is_dir():
            walk(str(p), top)
        result.update(sorted(out.items()))
        out.clear()
    return result


def tracked(root) -> dict[str, Path]:
    """-> {archive-relative posix path: file}: what a snapshot records."""
    return {rel: f for rel, (f, _) in _walk(Path(root)).items()}


class Scan:
    """One walk of the archive, with the stat index applied: `entries` is {rel: (file, size, mtime_ns)}, `stale` the
    paths whose content must be read (no index entry, a different size or mtime, or modified within `RECENT_NS`
    of the walk), `indexed` whether an index was there to apply."""
    def __init__(self, root):
        self.root = Path(root)
        self.start_ns = time.time_ns()
        self.entries: dict[str, tuple[Path, int, int]] = {}
        for rel, (f, e) in _walk(self.root).items():
            try:
                st = e.stat(follow_symlinks=False) if e is not None else f.stat()
            except OSError:
                continue
            self.entries[rel] = (f, st.st_size, st.st_mtime_ns)
        self.index = _load_index(self.root)
        self.indexed = self.index is not None
        idx = self.index or {}
        self.stale = {rel for rel, (_, size, mt) in self.entries.items()
                      if _recent(mt, self.start_ns) or idx.get(rel, (None, None))[:2] != (size, mt)}

    def to_check(self):
        """The paths the secrets check looks at: the new and changed ones, or all of them when there is no index."""
        return self.entries if not self.indexed else self.stale


RECENT_NS = 2_000_000_000
INDEX_FILE = "index.json"


def _recent(mtime_ns: int, now_ns: int) -> bool:
    return now_ns - mtime_ns < RECENT_NS



def _index_path(root) -> Path:
    return _h(root) / INDEX_FILE


def _load_index(root) -> dict | None:
    """The stat index {path: (size, mtime_ns, sha)}, or None when there is none or it cannot be trusted. It is a cache
    only: a snapshot without it reads every file."""
    try:
        raw = json.loads(_index_path(root).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        return {k: (v[0], v[1], v[2]) for k, v in raw.items()
                if isinstance(v, list) and len(v) == 3 and isinstance(v[0], int) and isinstance(v[1], int) and isinstance(v[2], str)}
    except (OSError, ValueError, TypeError, IndexError):
        return None


def _save_index(root, index: dict) -> None:
    p = _index_path(root)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{os.getpid()}.part")
        tmp.write_text(json.dumps({k: list(v) for k, v in sorted(index.items())}, separators=(",", ":")), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def drop_index(root) -> None:
    """Forget the stat index (when stored objects are removed, an indexed sha may no longer be stored)."""
    try:
        _index_path(root).unlink()
    except OSError:
        pass


# -------------------------------------------------------------------- storage

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _obj(root, sha: str) -> Path:
    return _h(root) / "objects" / sha[:2] / sha


def put(root, data: bytes) -> str:
    sha = _sha(data)
    p = _obj(root, sha)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".part")
        tmp.write_bytes(zlib.compress(data, 6))
        tmp.replace(p)
    return sha


def get(root, sha: str) -> bytes:
    p = _obj(root, sha)
    if not p.is_file():
        raise HistoryError(f"history object {sha[:12]} is missing")
    data = zlib.decompress(p.read_bytes())
    if _sha(data) != sha:
        raise HistoryError(f"history object {sha[:12]} is damaged")
    return data


def _snap_path(root, sid: str) -> Path:
    return _h(root) / "snapshots" / f"{sid}.json"


_SNAPS: dict = {}                     # snapshot file -> its parsed body: a snapshot's id is the hash of its text, so it never changes


def snap(root, sid: str) -> dict:
    """The snapshot `sid`; its nested parts (files, parents) are shared between callers: read them, never change them."""
    p = _snap_path(root, sid)
    if not p.is_file():
        raise HistoryError(f"no snapshot {sid}")
    k = str(p)
    got = _SNAPS.get(k)
    if got is None:
        got = json.loads(p.read_text(encoding="utf-8"))
        while len(_SNAPS) >= 1024:
            _SNAPS.pop(next(iter(_SNAPS)), None)
        _SNAPS[k] = got
    return {"id": sid, **got}


def _all_snaps(root) -> list[str]:
    d = _h(root) / "snapshots"
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


# ----------------------------------------------------------------------- refs

def head(root) -> tuple[str | None, str | None]:
    """-> (branch or None when detached, snapshot id or None before the first snapshot)."""
    p = _h(root) / "HEAD"
    text = p.read_text(encoding="utf-8").strip() if p.is_file() else "ref: heads/main"
    if text.startswith("ref: heads/"):
        branch = text[len("ref: heads/"):]
        return branch, ref_value(root, f"heads/{branch}")
    return None, text or None


def ref_value(root, ref: str) -> str | None:
    p = _h(root) / "refs" / ref
    return p.read_text(encoding="utf-8").strip() if p.is_file() else None


def _set_ref(root, ref: str, sid: str) -> None:
    p = _h(root) / "refs" / ref
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(sid + "\n", encoding="utf-8")


def _set_head(root, branch: str | None, sid: str | None = None) -> None:
    p = _h(root) / "HEAD"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"ref: heads/{branch}\n" if branch else f"{sid}\n", encoding="utf-8")


def branches(root) -> dict[str, str]:
    d = _h(root) / "refs" / "heads"
    return {p.relative_to(d).as_posix(): p.read_text(encoding="utf-8").strip()
            for p in sorted(d.rglob("*")) if p.is_file()} if d.is_dir() else {}


def tags(root) -> dict[str, str]:
    d = _h(root) / "refs" / "tags"
    return {p.relative_to(d).as_posix(): p.read_text(encoding="utf-8").strip()
            for p in sorted(d.rglob("*")) if p.is_file()} if d.is_dir() else {}


def resolve(root, ref: str | None) -> str:
    """A branch, tag, snapshot id (or its first characters), `HEAD`, `HEAD~N` -> snapshot id."""
    ref = (ref or "HEAD").strip()
    back = 0
    m = re.match(r"^(.*?)~(\d+)$", ref)
    if m:
        ref, back = m.group(1), int(m.group(2))
    if ref == "HEAD":
        sid = head(root)[1]
    else:
        sid = ref_value(root, f"heads/{ref}") or ref_value(root, f"tags/{ref}")
        if not sid:
            hits = [s for s in _all_snaps(root) if s.startswith(ref)] if len(ref) >= 4 else []
            if len(hits) > 1:
                raise HistoryError(f"'{ref}' names {len(hits)} snapshots; give more characters")
            sid = hits[0] if hits else None
    if not sid:
        raise HistoryError(f"no snapshot, branch or tag '{ref}'" if ref != "HEAD" else "no snapshot yet")
    for _ in range(back):
        parents = snap(root, sid)["parents"]
        if not parents:
            raise HistoryError(f"{ref}~{back} goes past the first snapshot")
        sid = parents[0]
    return sid


# ------------------------------------------------------------------ snapshots

def current_files(root, scan: "Scan | None" = None, keep_index: bool = True) -> dict[str, str]:
    """-> {path: sha} of the working files, storing any content not stored yet. A file whose size and mtime match the
    stat index keeps its sha without a read. `keep_index=False` (a preview) leaves the index file as it is."""
    scan = scan or Scan(root)
    idx = scan.index or {}
    out, fresh = {}, {}
    for rel, (f, size, mt) in scan.entries.items():
        if rel in scan.stale:
            sha = put(root, f.read_bytes())
        else:
            sha = idx[rel][2]
        out[rel] = sha
        if not secretfiles.is_secret(rel) and not _recent(mt, scan.start_ns):
            fresh[rel] = (size, mt, sha)
    if keep_index and fresh != idx:
        _save_index(root, fresh)
    return out


def refuse_secrets(root, scan: "Scan | None" = None) -> None:
    """A snapshot never takes a file that looks like a secret (secretfiles.py): exit naming it, before anything is stored."""
    secretfiles.refuse(scan.to_check() if scan else tracked(root), "history")


def _hash_files(root) -> dict[str, str]:
    return {rel: _sha(f.read_bytes()) for rel, f in tracked(root).items()}


def status(root) -> dict:
    """What changed since HEAD: {added, removed, modified, head, branch}."""
    branch, sid = head(root)
    before = snap(root, sid)["files"] if sid else {}
    now = _hash_files(root)
    return {"branch": branch, "head": sid,
            "added": sorted(set(now) - set(before)), "removed": sorted(set(before) - set(now)),
            "modified": sorted(p for p in now if p in before and now[p] != before[p])}


def dirty(root) -> bool:
    s = status(root)
    return bool(s["added"] or s["removed"] or s["modified"])


def configured_author(root=None) -> str:
    """The author the owner set ($HYDRA_AUTHOR, else hydra.yaml `author:`), or "" when none is set."""
    if os.environ.get("HYDRA_AUTHOR"):
        return os.environ["HYDRA_AUTHOR"]
    if root is not None:
        m = Path(root) / layout.MANIFEST
        try:
            doc = (yaml.safe_load(m.read_text(encoding="utf-8")) or {}) if m.is_file() else {}
        except (OSError, yaml.YAMLError):
            doc = {}
        if isinstance(doc, dict) and str(doc.get("author") or "").strip():
            return str(doc["author"]).strip()
    return ""


def author(root=None) -> str:
    """Who a snapshot says made it: $HYDRA_AUTHOR, else hydra.yaml `author:` (a name, a team, "editors"),
    else "unknown". Never the system's user name: an archive travels, and a personal name in its history
    would go with it (the owner's rule). Set `author:` to name the steps."""
    return configured_author(root) or "unknown"


def snapshot(root, message: str, *, who: str | None = None, auto: bool = False,
             parents: list[str] | None = None, now: str | None = None, force: bool = False) -> str | None:
    """Record the authored files. -> the new snapshot id, or None when nothing changed
    (and `force` is off). `parents` defaults to HEAD; a merge passes two."""
    root = Path(root)
    branch, sid = head(root)
    scan = Scan(root)
    refuse_secrets(root, scan)
    files = current_files(root, scan)
    parents = [p for p in (parents if parents is not None else [sid]) if p]
    if not force and parents and snap(root, parents[0])["files"] == files:
        return None
    body = {"parents": parents, "files": dict(sorted(files.items())), "message": message.strip(),
            "author": who or author(root), "auto": auto,
            "time": now or datetime.now(timezone.utc).isoformat(timespec="seconds")}
    text = json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False)
    new = _sha(text.encode("utf-8"))[:16]
    p = _snap_path(root, new)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + "\n", encoding="utf-8")
    if branch:
        _set_ref(root, f"heads/{branch}", new)
        _set_head(root, branch)
    else:
        _set_head(root, None, new)
    return new


_HELD: list = []


class hold:
    """`with hold(root, message, who) as h:` several writes, one snapshot: `auto` inside takes none; leaving takes one
    (`h.snapshot`). Only the Atlas-free callers that need a single step use it."""
    def __init__(self, root, message: str, who: str | None = None):
        self.root, self.message, self.who, self.snapshot = root, message, who, None

    def __enter__(self):
        _HELD.append(self)
        return self

    def __exit__(self, *exc):
        _HELD.remove(self)
        if exc[0] is None and not _HELD:
            self.snapshot = auto(self.root, self.message, who=self.who)
        return False


def held() -> bool:
    """A caller's `hold` is open: its step covers the writes made inside it (the API pipeline takes none of its own)."""
    return bool(_HELD)


def auto(root, message: str, who: str | None = None) -> str | None:
    """The snapshot a command takes after it writes: never fails the command."""
    if _HELD:
        return None
    try:
        if not enabled(root):
            return None
        return snapshot(root, message, who=who, auto=True)
    except Exception as e:                 # a full disk or a damaged history must not lose the change itself
        style.warn(f"history: no snapshot taken ({e})")
        return None


def log(root, ref: str | None = None, limit: int = 50) -> list[dict]:
    """Snapshots from `ref` back, newest first (first parents, then the rest by time)."""
    try:
        start = resolve(root, ref)
    except HistoryError:
        if ref:
            raise
        return []
    seen, out, todo = set(), [], [start]
    while todo and len(out) < limit:
        todo.sort(key=lambda s: snap(root, s)["time"], reverse=True)
        sid = todo.pop(0)
        if sid in seen:
            continue
        seen.add(sid)
        s = snap(root, sid)
        out.append(s)
        todo += [p for p in s["parents"] if p not in seen]
    return out


def ancestors(root, sid: str) -> set[str]:
    seen, todo = set(), [sid]
    while todo:
        s = todo.pop()
        if s not in seen:
            seen.add(s)
            todo += snap(root, s)["parents"]
    return seen


def merge_base(root, a: str, b: str) -> str | None:
    common = ancestors(root, a) & ancestors(root, b)
    if not common:
        return None
    # the common ancestor no other common ancestor descends from
    return max(common, key=lambda s: (len(ancestors(root, s)), snap(root, s)["time"]))


def _safe(rel: str) -> bool:
    p = PurePosixPath(rel)
    return not p.is_absolute() and ".." not in p.parts and rel.split("/", 1)[0] in TRACKED_TOP


def _write_snap(root, body: dict) -> str:
    text = json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False)
    new = _sha(text.encode("utf-8"))[:16]
    p = _snap_path(root, new)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + "\n", encoding="utf-8")
    return new
