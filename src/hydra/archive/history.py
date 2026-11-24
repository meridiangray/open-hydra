"""history.py — snapshots and branches of an archive's authored files.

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
import shutil
import subprocess
import tempfile
import zlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import yaml

from hydra.machine import userdirs
from hydra.build import run as build
from hydra.schema import loader as hschema
from hydra.archive import layout, secretfiles, yamlcache, collections_io, writelock
from hydra.cli import style
from hydra.universe import hid, table
from hydra.review.verdicts import PIN_PREFIXES
from hydra.review import ids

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


def tracked(root) -> dict[str, Path]:
    """-> {archive-relative posix path: file}: what a snapshot records."""
    root = Path(root)
    out = {}
    for top in TRACKED_TOP:
        p = root / top
        items = [p] if p.is_file() else sorted(p.rglob("*")) if p.is_dir() else []
        for f in items:
            rel = f.relative_to(root).as_posix()
            if any(x in _SKIP_PARTS for x in f.parts) or rel.startswith(UNTRACKED) or f.is_symlink():
                continue
            if f.is_file() and not _SKIP_FILES.search(f.name):
                out[rel] = f
    return out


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

def current_files(root) -> dict[str, str]:
    """-> {path: sha} of the working files, storing any content not stored yet."""
    return {rel: put(root, f.read_bytes()) for rel, f in tracked(root).items()}


def refuse_secrets(root) -> None:
    """A snapshot never takes a file that looks like a secret (secretfiles.py): exit naming it, before anything is stored."""
    secretfiles.refuse(tracked(root), "history")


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
    refuse_secrets(root)
    files = current_files(root)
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


# ---------------------------------------------------------------------- saves
# A save is a snapshot with `kind: "save"`; the steps (auto snapshots) since the previous one fold under it.

def is_save(s: dict) -> bool:
    return s.get("kind") == "save"


def last_save(root) -> str | None:
    """The newest save on the current line (first parents from HEAD), or None."""
    sid = head(root)[1]
    while sid:
        s = snap(root, sid)
        if is_save(s):
            return sid
        sid = s["parents"][0] if s["parents"] else None
    return None


def steps_since(root, since: str | None, top: str | None = None) -> list[dict]:
    """The snapshots from `top` (default HEAD) back to, not including, `since` or the next save down:
    newest first, first parents. A save at `top` itself is not a step."""
    sid, out = top or head(root)[1], []
    while sid and sid != since:
        s = snap(root, sid)
        if is_save(s):
            break
        out.append(s)
        sid = s["parents"][0] if s["parents"] else None
    return out


def _name_of(rec: dict | None, rid: str) -> str:
    p = (rec or {}).get("properties") or {}
    n = p.get("name") or p.get("title") or []
    return str(n[0]) if n and n[0] else rid


def since_last_save(root) -> dict:
    """What a save made now would cover: {dirty, since, steps: [{id, time, author, message}], entities:
    [{collection, path, id, name, change}], sources: [id], summary}. The entities are the records added,
    changed or removed per collection, read the way `describe` reads a snapshot."""
    since = last_save(root)
    top = head(root)[1]
    steps = steps_since(root, since)
    out = {"dirty": False, "since": since, "steps": [{k: s.get(k, "") for k in ("id", "time", "author", "message")}
                                                   for s in steps], "entities": [], "sources": [], "summary": ""}
    if not top:
        return out
    fa = snap(root, since)["files"] if since else {}
    fb = current_files(root)
    out["dirty"] = bool(steps) or fa != fb
    tally = {"added": 0, "changed": 0, "removed": 0}
    for c in _diff_files(root, fa, fb):
        r = c.get("records")
        if not r:
            continue
        if c["path"].startswith(layout.SOURCE_ENTRIES + "/"):
            out["sources"] += r["added"]
            continue
        now = _records(get(root, fb[c["path"]])) if c["path"] in fb else {}
        before = _records(get(root, fa[c["path"]])) if c["path"] in fa else {}
        for change in ("added", "changed", "removed"):
            src = (before if change == "removed" else now) or {}
            for rid in r[change]:
                out["entities"].append({"collection": _collection_name(c["path"]), "path": c["path"], "id": rid,
                                        "name": _name_of(src.get(rid), rid), "change": change})
                tally[change] += 1
    bits = [f"{n:,} {'entity' if n == 1 else 'entities'} {k}" for k, n in tally.items() if n]
    if out["sources"]:
        bits.append(f"{len(out['sources']):,} source{'' if len(out['sources']) == 1 else 's'} added")
    out["summary"] = ", ".join(bits)
    return out


def canonical(body: dict) -> bytes:
    """The bytes a save is signed over: its JSON without `signature` (and `id`), keys sorted, no spaces."""
    b = {k: v for k, v in body.items() if k not in ("signature", "id")}
    return json.dumps(b, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def signing_config(settings=None) -> dict | None:
    """This machine's `signing: {method: gpg, key: ID}` or `{method: ssh, key: PATH}` from desktop.json
    (the machine settings), only when the named tool is installed; else None."""
    path = Path(settings) if settings else userdirs.config_dir() / "desktop.json"
    try:
        cfg = (json.loads(path.read_text(encoding="utf-8")) or {}).get("signing")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(cfg, dict) or cfg.get("method") not in ("gpg", "ssh"):
        return None
    if cfg["method"] == "ssh" and not cfg.get("key"):
        return None
    return cfg if shutil.which("gpg" if cfg["method"] == "gpg" else "ssh-keygen") else None


def sign_bytes(data: bytes, cfg: dict) -> dict:
    """-> {method, key, sig}: a detached, armoured signature of `data`."""
    if cfg["method"] == "gpg":
        cmd = ["gpg", "--batch", "--yes", "--detach-sign", "--armor"] + (["--local-user", str(cfg["key"])] if cfg.get("key") else [])
    else:
        cmd = ["ssh-keygen", "-Y", "sign", "-n", "hydra", "-f", str(cfg["key"])]
    try:
        r = subprocess.run(cmd, input=data, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as ex:
        raise HistoryError(f"could not sign: {ex}")
    if r.returncode or not r.stdout.strip():
        raise HistoryError("signing failed: " + (r.stderr.decode("utf-8", "replace").strip() or f"exit {r.returncode}"))
    return {"method": cfg["method"], "key": str(cfg.get("key") or ""), "sig": r.stdout.decode("utf-8")}


def verify(body: dict) -> str:
    """'verified' | 'bad' | 'unsigned' | 'no verifier' for a snapshot as `snap` returns it."""
    sig = body.get("signature")
    if not sig:
        return "unsigned"
    method = sig.get("method") if isinstance(sig, dict) else None
    tool = {"gpg": "gpg", "ssh": "ssh-keygen"}.get(method)
    if not tool or not shutil.which(tool):
        return "no verifier"
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "sig"
        f.write_text(sig.get("sig", ""), encoding="utf-8")
        cmd = ["gpg", "--batch", "--verify", str(f), "-"] if method == "gpg" else \
            ["ssh-keygen", "-Y", "check-novalidate", "-n", "hydra", "-s", str(f)]
        try:
            r = subprocess.run(cmd, input=canonical(body), capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return "no verifier"
    return "verified" if r.returncode == 0 else "bad"


def save(root, message: str, description: str = "", entities: list | None = None, sign: dict | bool | None = None,
         *, sources: list | None = None, packages: list | None = None, who: str | None = None,
         hold: dict | None = None) -> str:
    """Make a save: the current files, a message, and what it covers. `entities` / `sources` default to
    everything since the last save (`since_last_save`); `sign` is a signing config (or True: this machine's).
    `hold` {records: [(path, id)], files: [path]} leaves those changes out: the save keeps the last save's version
    of each, the working files keep theirs (they are still to save; `fields.held` says what was left).
    The files may equal the previous snapshot's: a save is allowed to say nothing new. -> the snapshot id."""
    message = (message or "").strip()
    if not message:
        raise HistoryError("a save needs a message")
    root = Path(root)
    pending = since_last_save(root)
    cfg = signing_config() if sign is True else sign or None
    if sign and not cfg:
        raise HistoryError("signing is not set up on this machine (desktop.json `signing:`, and gpg or ssh-keygen installed)")
    branch, sid = head(root)
    refuse_secrets(root)
    files = current_files(root)
    held = _held(hold)
    if held["records"] or held["files"]:
        files = _compose_held(root, snap(root, pending["since"])["files"] if pending["since"] else {}, files, held)
        keep = {tuple(k) for k in held["records"]}
        pending["entities"] = [e for e in pending["entities"] if (e["path"], e["id"]) not in keep
                               and e["path"] not in held["files"]]
        pending["sources"] = [s for s in pending["sources"] if not any(k[1] == s for k in keep)]
    ents = pending["entities"] if entities is None else entities
    name = who or author(root)
    body = {"parents": [sid] if sid else [], "files": dict(sorted(files.items())), "message": message,
            "author": name, "auto": False, "kind": "save",
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fields": {"message": message, "description": (description or "").strip(), "entities": ents,
                       "sources": pending["sources"] if sources is None else sources, "packages": packages or [],
                       "author": name, **({"held": held} if held["records"] or held["files"] else {})}}
    if cfg:
        body["signature"] = sign_bytes(canonical(body), cfg)
    new = _write_snap(root, body)
    if branch:
        _set_ref(root, f"heads/{branch}", new)
        _set_head(root, branch)
    else:
        _set_head(root, None, new)
    return new


def saves(root, limit: int = 60) -> list[dict]:
    """The saves, newest first, each with its `steps` (the snapshots folded under it) and `verified`.
    The steps not yet in a save come first as {"unsaved": True, "steps": [...]} when there are any."""
    out, sid = [], head(root)[1]
    unsaved = steps_since(root, None, sid) if sid else []
    if unsaved:
        out.append({"unsaved": True, "steps": unsaved})
    if unsaved:
        sid = unsaved[-1]["parents"][0] if unsaved[-1]["parents"] else None
    n = 0
    while sid and n < limit:
        s = snap(root, sid)
        nxt = s["parents"][0] if s["parents"] else None
        if is_save(s):
            out.append({**s, "steps": steps_since(root, None, nxt) if nxt else [], "verified": verify(s)})
            n += 1
        sid = nxt
    return out


# ----------------------------------------------------------- the Save dialog
# `plan` is what the desktop's Save dialog shows; `record_diff`, `discard`, `restore_preview`, `restore_to`, `amend`
# and `recent` are what it can do beside saving. Each write is a step (discard, restore) or a rewrite asked for by
# name (amend: the newest save's words only).

FOLDERS = {"articles": "Articles", "resources": "Media", "tasks": "Tasks", "enrich": "Enrichments",
           "packages": "Packages", "workflows": "Workflows", "ui": "Reader"}


def _held(hold) -> dict:
    """`hold` as save takes it, checked: {records: [[path, id]], files: [path]} of tracked paths."""
    hold = hold if isinstance(hold, dict) else {}
    recs = [[str(k[0]), str(k[1])] for k in hold.get("records") or () if isinstance(k, (list, tuple)) and len(k) == 2]
    files = sorted({str(p) for p in hold.get("files") or () if isinstance(p, str)})
    for rel in [r[0] for r in recs] + files:
        if not _safe(rel):
            raise HistoryError(f"refusing path {rel!r}")
    return {"records": recs, "files": files}


def _lines(data: bytes) -> bool:
    """Whether a collection file is one record per line (as `import` writes it) rather than a JSON array."""
    try:
        json.loads(data.decode("utf-8") or "[]")
        return False
    except ValueError:
        return True


def _records_bytes(recs: list, lines: bool) -> bytes:
    """Records as `collections_io.write` puts them."""
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs) if lines else \
        json.dumps(recs, indent=1, ensure_ascii=False) + "\n"
    return text.encode("utf-8")


def _compose_held(root, base: dict, files: dict, held: dict) -> dict:
    """The files a save records when `held` changes are left out: a held file as the last save had it (or absent),
    a collection with held records as now but for those, which are as the last save had them."""
    out = dict(files)
    for rel in held["files"]:
        if rel in base:
            out[rel] = base[rel]
        else:
            out.pop(rel, None)
    by: dict = {}
    for rel, rid in held["records"]:
        if rel not in held["files"]:
            by.setdefault(rel, set()).add(rid)
    for rel, keep in by.items():
        now_b = get(root, files[rel]) if rel in files else None
        was = _records(get(root, base[rel])) if rel in base else {}
        now = _records(now_b) if now_b is not None else {}
        if now is None or was is None:
            raise HistoryError(f"{rel} is not a list of records; leave the whole file out instead")
        recs = [(was[r] if r in keep else rec) for r, rec in now.items() if r not in keep or r in was]
        recs += [was[r] for r in was if r in keep and r not in now]
        if not recs and (rel not in base or rel not in files):
            out.pop(rel, None)
        else:
            out[rel] = put(root, _records_bytes(recs, _lines(now_b) if now_b is not None else False))
    return out


def _group(rel: str) -> str:
    if rel.startswith(layout.COLLECTIONS_DIR + "/"):
        return "collections"
    if rel.startswith(layout.SOURCES_DIR + "/"):
        return "sources"
    if DECISION_FILES.search(rel) or rel == layout.CANON:
        return "review"
    if rel.startswith((layout.RULES_DIR + "/", layout.SCHEMA_DIR + "/")) or rel in (
            layout.MANIFEST, "wiki.yaml", layout.UNIVERSE_WIKI, layout.UNIVERSE_MANIFEST):
        return "rules"
    return "files"


def _rule_label(rel: str) -> str:
    if rel.startswith(layout.SCHEMA_DIR + "/"):
        return "Schema"
    if rel.startswith(layout.RULES_DIR + "/defaults/"):
        return "Defaults"
    if rel.startswith(layout.UNIVERSE_DIR + "/"):
        return "universe/" + PurePosixPath(rel).name
    return PurePosixPath(rel).name


def _file_label(rel: str) -> str:
    parts = PurePosixPath(rel).parts
    if parts[0] == layout.INTERNAL and len(parts) > 2:
        return FOLDERS.get(parts[1], parts[1].capitalize())
    return PurePosixPath(rel).name


def _name_index(root, files: dict) -> dict:
    """id -> the name a reader knows a record by, over every collection in `files`."""
    out = {}
    for rel, sha in files.items():
        if _kind(rel) == "collection":
            for rid, rec in (_records(get(root, sha)) or {}).items():
                out[rid] = _name_of(rec, rid)
    return out


def _schema():
    hschema.ensure()
    return hschema


def _edge(schema: str) -> dict | None:
    return (_schema().SCHEMA.get(schema) or {}).get("edge")


def _type_label(schema: str) -> str:
    return (_schema().SCHEMA.get(schema) or {}).get("label") or schema


def _ends(rec: dict, edge: dict) -> list[str]:
    p = rec.get("properties") or {}
    return [str(v) for k in (edge.get("source"), edge.get("target")) for v in (p.get(k) or [])]


def _named(names: dict, v) -> str:
    """A value's name when it is a record's id, kept (`org-1`) or as the build prefixes it (`saud:org-1`)."""
    v = str(v)
    return names.get(v) or names.get(v.split(":", 1)[-1]) or v


def _item(rec: dict, rid: str, change: str, names: dict) -> dict:
    schema = str(rec.get("schema") or "")
    edge = _edge(schema)
    props = rec.get("properties") or {}
    out = {"id": rid, "change": change, "type": _type_label(schema), "sourced": bool(props.get("sources"))}
    if edge:
        p = props
        src = [_named(names, v) for v in p.get(edge.get("source")) or []]
        tgt = [_named(names, v) for v in p.get(edge.get("target")) or []]
        named = _name_of(rec, "")
        out.update(edge=True, ends=_ends(rec, edge),
                   name=named or f"{', '.join(src) or '?'} → {', '.join(tgt) or '?'}")
    else:
        out["name"] = _name_of(rec, rid)
    return out


def plan(root) -> dict:
    """What a save made now would hold, grouped as the Save dialog shows it: {dirty, since, steps (count), last
    (the newest save), collections: [{name, path, new, gone, entities, relations, sources, sourced, counted,
    added, changed, removed, items: [{id, name, type, change, sourced, edge?, ends?}]}], sources, review, rules,
    files: [{label, n, files: [path], records?: [[path, id]], change?}]}. Each row's `files` / `records` are what
    `save(hold=)` takes to leave it out."""
    root = Path(root)
    since = last_save(root)
    top = head(root)[1]
    steps = steps_since(root, since)
    out = {"dirty": False, "since": since, "steps": len(steps), "last": None,
           "collections": [], "sources": [], "review": [], "rules": [], "files": []}
    if since:
        s = snap(root, since)
        f = s.get("fields") or {}
        out["last"] = {"id": since, "message": s.get("message", ""), "description": f.get("description", ""),
                       "time": s.get("time", ""), "author": s.get("author", ""), "signed": bool(s.get("signature"))}
    if not top:
        return out
    fa = snap(root, since)["files"] if since else {}
    fb = current_files(root)
    out["dirty"] = bool(steps) or fa != fb
    changes = _diff_files(root, fa, fb)
    if not changes:
        return out
    names = _name_index(root, fa)
    names.update(_name_index(root, fb))
    rows: dict = {"review": {}, "rules": {}, "files": {}, "sources": {}}

    def row(group, label, rel, n=1, change=None):
        r = rows[group].setdefault(label, {"label": label, "n": 0, "files": []})
        r["n"] += n
        r["files"].append(rel)
        if change:
            r["change"] = change if len(r["files"]) == 1 else "modified"

    for c in changes:
        rel, group = c["path"], _group(c["path"])
        r = c.get("records")
        if PurePosixPath(rel).name == ".gitkeep":             # an empty folder's marker: saved, never worth a row
            continue
        if group == "collections" and r:
            now = _records(get(root, fb[rel])) if rel in fb else {}
            was = _records(get(root, fa[rel])) if rel in fa else {}
            items, srcs = [], set()
            for change in ("added", "changed", "removed"):
                for rid in r[change]:
                    rec = (was if change == "removed" else now).get(rid) or {}
                    items.append(_item(rec, rid, change, names))
                    if change != "removed":
                        srcs.update(str(x) for x in (rec.get("properties") or {}).get("sources") or [])
            counted = [i for i in items if i["change"] != "removed"]
            out["collections"].append({
                "name": _collection_name(rel), "path": rel, "new": rel not in fa, "gone": rel not in fb,
                "entities": sum(1 for i in items if not i.get("edge")), "relations": sum(1 for i in items if i.get("edge")),
                "sources": len(srcs), "counted": len(counted), "sourced": sum(1 for i in counted if i["sourced"]),
                **{k: len(r[k]) for k in ("added", "changed", "removed")}, "items": items})
        elif group == "sources" and r:
            now = _records(get(root, fb[rel])) if rel in fb else {}
            was = _records(get(root, fa[rel])) if rel in fa else {}
            for change in ("added", "changed", "removed"):
                for rid in r[change]:
                    rec = (was if change == "removed" else now).get(rid)
                    out["sources"].append({"label": _name_of(rec, rid), "change": change, "files": [],
                                           "records": [[rel, rid]], "n": 1})
        elif group == "sources":
            row("sources", "Documents", rel)
        elif group == "review":
            d = c.get("decisions") or c.get("hs") or {}
            n = sum(len(v) for v in d.values())
            row("review", "Ids" if "hs" in c else "Answers", rel, n)
        elif rel.startswith(layout.REVIEW_DIR + "/"):           # the Review page's other files: dismissed suggestions
            row("review", "Dismissals" if "dismiss" in rel else PurePosixPath(rel).name, rel)
        elif group == "rules":
            row("rules", _rule_label(rel), rel, change=c["change"])
        else:
            row("files", _file_label(rel), rel)
    out["collections"].sort(key=lambda x: (not x["new"], -len(x["items"]), x["name"]))
    for g in ("review", "rules", "files"):
        out[g] = sorted(rows[g].values(), key=lambda x: (x["label"] != "Answers", x["label"].casefold()))
    out["sources"] += list(rows["sources"].values())
    return out


def held_open(root) -> bool:
    """True when the newest snapshot is a save that left changes out: they are still to save."""
    top = head(root)[1]
    if not top:
        return False
    s = snap(root, top)
    return is_save(s) and bool((s.get("fields") or {}).get("held"))


def record_diff(root, rel: str, rid: str) -> dict:
    """One record as the last save had it and as it is now: {id, path, type, change, fields: [{field, label,
    before, after}], names: {id: name}} with only the fields that differ; `names` names the ids the values hold."""
    root = Path(root)
    if not _safe(rel) or _kind(rel) != "collection":
        raise HistoryError(f"{rel!r} is not a collection")
    before = records_at(root, last_save(root), rel).get(rid)
    f = root / rel
    after = (_records(f.read_bytes()) or {}).get(rid) if f.is_file() else None
    if before is None and after is None:
        raise HistoryError(f"no record {rid} in {rel}")
    pb, pa = (before or {}).get("properties") or {}, (after or {}).get("properties") or {}
    schema = str((after or before).get("schema") or "")
    props = _schema().resolve(schema)["props"] if schema in _schema().SCHEMA else {}
    fields = []
    if before and after and before.get("schema") != after.get("schema"):
        fields.append({"field": "schema", "label": "Type", "before": [_type_label(before.get("schema", ""))],
                       "after": [_type_label(after.get("schema", ""))]})
    order = list(pa) + [k for k in pb if k not in pa]
    for k in order:
        b, a = [str(v) for v in pb.get(k) or []], [str(v) for v in pa.get(k) or []]
        if b != a:
            fields.append({"field": k, "label": (props.get(k) or {}).get("label") or k, "before": b, "after": a})
    idx = _name_index(root, {**{rel: s for rel, s in (snap(root, last_save(root))["files"].items()
                                                         if last_save(root) else ())},
                             **{p: put(root, x.read_bytes()) for p, x in tracked(root).items() if _kind(p) == "collection"}})
    vals = {v for x in fields for v in x["before"] + x["after"]}
    return {"id": rid, "path": rel, "type": _type_label(schema),
            "change": "added" if before is None else "removed" if after is None else "changed",
            "fields": fields, "names": {v: _named(idx, v) for v in vals if _named(idx, v) != v}}


@_locked
def discard(root, rel: str | None = None, rid: str | None = None, files: list | None = None,
            who: str | None = None) -> dict:
    """Put one record (`rel` + `rid`) or whole files back as the last save had them, then take a step: the
    discarded version stays in the steps. -> {changed: [path], step}."""
    root = Path(root)
    since = last_save(root)
    base = snap(root, since)["files"] if since else {}
    if rid is not None:
        if not rel or not _safe(rel) or _kind(rel) != "collection":
            raise HistoryError(f"{rel!r} is not a collection")
        f = root / rel
        recs, lines = collections_io.read(f)
        recs = list(recs or [])
        was = records_at(root, since, rel).get(rid)
        at = next((i for i, r in enumerate(recs) if isinstance(r, dict) and str(r.get("id")) == rid), None)
        if at is None and was is None:
            raise HistoryError(f"no change to {rid} in {rel}")
        if at is not None and was == recs[at]:
            raise HistoryError(f"{rid} is as the last save had it")
        if at is None:
            recs.append(was)
        elif was is None:
            del recs[at]
        else:
            recs[at] = was
        if not recs and rel not in base:
            f.unlink()
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(_records_bytes(recs, lines))
        changed = [rel]
        what = _name_of(was or (recs[at] if at is not None and at < len(recs) else None), rid)
    else:
        wanted = [str(p) for p in files or () if isinstance(p, str)]
        for p in wanted:
            if not _safe(p):
                raise HistoryError(f"refusing path {p!r}")
        if not wanted:
            raise HistoryError("nothing to discard")
        changed = _write_files(root, base, wanted)
        what = ", ".join(PurePosixPath(p).name for p in wanted[:3]) + (" …" if len(wanted) > 3 else "")
    step = snapshot(root, f"discard {what}", who=who, auto=True) if changed else None
    return {"changed": changed, "step": step}


def _counts(root, fa: dict, fb: dict) -> dict:
    cols, other = [], 0
    for c in _diff_files(root, fa, fb):
        r = c.get("records")
        if r and _group(c["path"]) == "collections":
            cols.append({"name": _collection_name(c["path"]), **{k: len(r[k]) for k in ("added", "changed", "removed")}})
        else:
            other += 1
    return {"collections": cols, "files": other}


def restore_preview(root, ref: str) -> dict:
    """What restoring the working files to `ref` would change, per collection: {id, message, collections:
    [{name, added, changed, removed}], files (other files changed)}."""
    sid = resolve(root, ref)
    s = snap(root, sid)
    return {"id": sid, "message": s.get("message", ""), **_counts(root, current_files(root), s["files"])}


@_locked
def restore_to(root, ref: str, who: str | None = None) -> dict:
    """The working files back to save `ref`, as a new snapshot on top; the state before is a step first, so
    nothing is lost. -> {changed, snapshot}."""
    sid = resolve(root, ref)
    snapshot(root, "before restore", who=who, auto=True)
    msg = snap(root, sid).get("message", "") or sid[:12]
    changed, new = restore(root, sid, message=f"Restored to “{msg}”", who=who)
    return {"changed": changed, "snapshot": new}


@_locked
def amend(root, message: str, description: str | None = None, *, sign: dict | None = None,
          who: str | None = None) -> dict:
    """Rewrite the newest save's message (and description): the one rewrite the Save dialog offers. The steps
    after it are written again on top, unchanged but for their ids. A signed save is signed again with `sign`
    (refused without it). Refused when a tag or another branch holds it. -> {id, old}."""
    root = Path(root)
    message = (message or "").strip()
    if not message:
        raise HistoryError("a save needs a message")
    target = last_save(root)
    if not target:
        raise HistoryError("there is no save yet")
    branch, top = head(root)
    if not branch:
        raise HistoryError("this works on a branch; switch to one first")
    rest, cur = [], top
    while cur != target:
        s = snap(root, cur)
        if len(s["parents"]) > 1:
            raise HistoryError(f"{cur[:12]} is a merge; history with merges is not rewritten")
        rest.append(cur)
        cur = s["parents"][0]
    rest.reverse()
    _guard(root, branch, {target, *rest})
    body = {k: v for k, v in snap(root, target).items() if k not in ("id", "signature")}
    fields = dict(body.get("fields") or {})
    fields["message"] = message
    if description is not None:
        fields["description"] = description.strip()
    body.update(message=message, fields=fields)
    if who:
        body["author"] = fields["author"] = who
    if snap(root, target).get("signature"):
        if not sign:
            raise HistoryError("this save is signed and signing is not set up on this machine")
        body["signature"] = sign_bytes(canonical(body), sign)
    new = _write_snap(root, body)
    _finish(root, branch, [new] + _replay(root, new, rest), [target, *rest])
    return {"id": new, "old": target}


def recent(root, limit: int = 12) -> list[dict]:
    """The newest saves for the Save dialog's History: {id, message, description, time, author, verified,
    tags, steps (count), newest}."""
    held: dict = {}
    for t, sid in tags(root).items():
        held.setdefault(sid, []).append(t)
    rows = [s for s in saves(root, limit) if not s.get("unsaved")]
    return [{"id": s["id"], "message": s.get("message", ""), "description": (s.get("fields") or {}).get("description", ""),
             "time": s.get("time", ""), "author": s.get("author", ""), "verified": s.get("verified", "unsigned"),
             "tags": held.get(s["id"], []), "steps": len(s["steps"]), "newest": i == 0} for i, s in enumerate(rows)]


def export_git(root, dest) -> int:
    """Write the saves as git commits in `dest` (made if missing) with `git fast-import`: each commit is
    a save's files under the same paths, oldest first. -> the number of commits."""
    git = shutil.which("git")
    if not git:
        raise HistoryError("git is not installed")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        subprocess.run([git, "init", "-q", str(dest)], check=True, capture_output=True)
    chain = [s for s in reversed(saves(root, 10 ** 6)) if not s.get("unsaved")]
    out = bytearray()
    for i, s in enumerate(chain):
        who = re.sub(r"[<>\n]", "", s.get("author") or "hydra").strip() or "hydra"
        when = int(datetime.fromisoformat(s["time"]).timestamp())
        desc = (s.get("fields") or {}).get("description")
        mb = (s["message"] + (("\n\n" + desc) if desc else "")).encode("utf-8")
        out += b"commit refs/heads/hydra\nmark :%d\n" % (i + 1)
        out += f"committer {who} <{who.replace(' ', '.')}@hydra> {when} +0000\n".encode("utf-8")
        out += b"data %d\n" % len(mb) + mb + b"\n"
        if i:
            out += b"from :%d\n" % i
        out += b"deleteall\n"
        for rel, sha in sorted(s["files"].items()):
            data = get(root, sha)
            out += f"M 100644 inline {rel}\ndata {len(data)}\n".encode("utf-8") + data + b"\n"
    if chain:
        r = subprocess.run([git, "-C", str(dest), "fast-import", "--quiet", "--force"], input=bytes(out), capture_output=True)
        if r.returncode:
            raise HistoryError("git fast-import failed: " + r.stderr.decode("utf-8", "replace").strip())
    return len(chain)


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


# --------------------------------------------------------------- write files

def _write_files(root, files: dict[str, str], only: list[str] | None = None) -> list[str]:
    """Make the working files equal `files` (or just the paths in `only`). -> paths changed."""
    root = Path(root)
    now = tracked(root)
    targets = set(files) | set(now) if only is None else set(only)
    changed = []
    for rel in sorted(targets):
        if not _safe(rel):
            raise HistoryError(f"refusing path {rel!r}")
        dest = root / rel
        if rel in files:
            data = get(root, files[rel])
            if not dest.is_file() or dest.read_bytes() != data:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                changed.append(rel)
        elif dest.is_file() and rel in now:
            dest.unlink()
            changed.append(rel)
    return changed


def _safe(rel: str) -> bool:
    p = PurePosixPath(rel)
    return not p.is_absolute() and ".." not in p.parts and rel.split("/", 1)[0] in TRACKED_TOP


@_locked
def switch(root, branch: str, create: bool = False) -> list[str]:
    """Make `branch` current and the working files its snapshot. Refuses unsnapshotted changes."""
    root = Path(root)
    if not REF.match(branch):
        raise HistoryError(f"'{branch}' cannot name a branch")
    cur_branch, cur = head(root)
    if dirty(root):
        raise HistoryError("there are changes since the last snapshot; `history snapshot` them first "
                           "(or `history restore` to drop them)")
    exists = branch in branches(root)
    if create:
        if exists:
            raise HistoryError(f"branch {branch} exists")
        if not cur:
            raise HistoryError("no snapshot yet to branch from; `history snapshot` first")
        _set_ref(root, f"heads/{branch}", cur)
        _set_head(root, branch)
        return []
    if not exists:
        raise HistoryError(f"no branch {branch} (create it with `history branch {branch}`)")
    target = branches(root)[branch]
    changed = _write_files(root, snap(root, target)["files"])
    _set_head(root, branch)
    return changed


def create_branch(root, name: str, at: str | None = None) -> str:
    if not REF.match(name):
        raise HistoryError(f"'{name}' cannot name a branch")
    if name in branches(root):
        raise HistoryError(f"branch {name} exists")
    sid = resolve(root, at)
    _set_ref(root, f"heads/{name}", sid)
    return sid


def delete_branch(root, name: str) -> None:
    if name not in branches(root):
        raise HistoryError(f"no branch {name}")
    if head(root)[0] == name:
        raise HistoryError(f"{name} is the current branch")
    (_h(root) / "refs" / "heads" / name).unlink()


def tag(root, name: str, at: str | None = None) -> str:
    if not REF.match(name):
        raise HistoryError(f"'{name}' cannot name a tag")
    if name in tags(root):
        raise HistoryError(f"tag {name} exists")
    sid = resolve(root, at)
    _set_ref(root, f"tags/{name}", sid)
    return sid


@_locked
def restore(root, ref: str, paths: list[str] | None = None, message: str = "",
            who: str | None = None) -> tuple[list[str], str | None]:
    """Working files (or `paths`, files or folders) back to `ref`, then a snapshot of the result."""
    sid = resolve(root, ref)
    files = snap(root, sid)["files"]
    only = None
    if paths:
        now = tracked(root)
        wanted = [p.strip("/").replace("\\", "/") for p in paths]
        only = [r for r in set(files) | set(now) if any(r == w or r.startswith(w + "/") for w in wanted)]
        if not only:
            raise HistoryError(f"no file under {', '.join(wanted)} in {sid} or the archive")
    changed = _write_files(root, files, only)
    new = snapshot(root, message or f"restore {', '.join(paths) if paths else 'all files'} from {sid[:12]}",
                   who=who) if changed else None
    return changed, new


# ------------------------------------------------------------------ reading

def _records(data: bytes) -> dict[str, dict] | None:
    """A collection's records by id: a JSON array (as `save` writes) or one record per line (as `import`)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    try:
        doc = json.loads(text) if text.strip() else []
    except ValueError:
        try:
            doc = [json.loads(l) for l in text.splitlines() if l.strip()]
        except ValueError:
            return None
    if isinstance(doc, list) and all(isinstance(r, dict) and r.get("id") for r in doc):
        return {str(r["id"]): r for r in doc}
    return None


def _decisions(data: bytes) -> dict | None:
    try:
        doc = yamlcache.parse_kept(data.decode("utf-8"))            # libyaml; one decisions file recurs across many snapshots
    except (yaml.YAMLError, UnicodeDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def _canon_rows(data: bytes) -> dict[str, dict] | None:
    try:
        rows = [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
    except (ValueError, UnicodeDecodeError):
        return None
    return {r["h"].rsplit("-", 1)[-1]: r for r in rows if isinstance(r, dict) and r.get("h")}


def _kind(rel: str) -> str:
    if rel.startswith(layout.COLLECTIONS_DIR + "/") and rel.endswith(".json"):
        return "collection"
    if rel.startswith(layout.SOURCE_ENTRIES + "/") and rel.endswith(".json"):
        return "collection"
    if DECISION_FILES.search(rel):
        return "decisions"
    if rel == layout.CANON:
        return "canon"
    return "file"


def _summary(kind: str, a: bytes | None, b: bytes | None) -> dict:
    """What changed inside one file, in its own terms."""
    if kind == "collection":
        ra, rb = _records(a or b"[]"), _records(b or b"[]")
        if ra is not None and rb is not None:
            return {"records": {"added": sorted(set(rb) - set(ra)), "removed": sorted(set(ra) - set(rb)),
                                "changed": sorted(k for k in rb if k in ra and rb[k] != ra[k])}}
    if kind == "decisions":
        da, db = _decisions(a or b"{}") or {}, _decisions(b or b"{}") or {}
        return {"decisions": {"added": sorted(set(db) - set(da)), "removed": sorted(set(da) - set(db)),
                              "changed": sorted(k for k in db if k in da and db[k] != da[k])}}
    if kind == "canon":
        ca, cb = _canon_rows(a or b"") or {}, _canon_rows(b or b"") or {}
        return {"hs": {"added": sorted(set(cb) - set(ca)), "removed": sorted(set(ca) - set(cb)),
                       "changed": sorted(k for k in cb if k in ca and cb[k] != ca[k])}}
    return {}


def diff(root, a: str | None, b: str | None = None) -> list[dict]:
    """Files that differ between snapshot `a` and `b` (default: the working files)."""
    fa = snap(root, resolve(root, a))["files"]
    fb = snap(root, resolve(root, b))["files"] if b else current_files(root)
    return _diff_files(root, fa, fb)


def _diff_files(root, fa: dict, fb: dict) -> list[dict]:
    out = []
    for rel in sorted(set(fa) | set(fb)):
        if fa.get(rel) == fb.get(rel):
            continue
        change = "added" if rel not in fa else "removed" if rel not in fb else "modified"
        da = get(root, fa[rel]) if rel in fa else None
        db = get(root, fb[rel]) if rel in fb else None
        out.append({"path": rel, "change": change, **_summary(_kind(rel), da, db)})
    return out


def _collection_name(rel: str) -> str:
    """A collection's file as a reader names it: collections/assets-bloodstock-estates.json -> "assets-bloodstock-estates"."""
    return PurePosixPath(rel).stem


def records_at(root, sid: str | None, rel: str) -> dict[str, dict]:
    """A collection's records by id as snapshot `sid` holds them ({} when it holds no such file)."""
    if not sid:
        return {}
    sha = snap(root, sid)["files"].get(rel)
    return (_records(get(root, sha)) or {}) if sha else {}


_DESCRIBED: dict = {}                 # (snapshot file) -> describe(): a snapshot and the objects it names never change


def describe(root, sid: str) -> dict:
    """What one snapshot did, in a reader's terms: {sid, time, author, message, headline, parts,
    collections: [{name, added, changed, removed}] (record ids), published, decisions, settings}."""
    import copy
    k = str(_snap_path(root, sid))
    if k not in _DESCRIBED or not Path(k).is_file():
        got = _describe(root, sid)
        while len(_DESCRIBED) >= 1024:
            _DESCRIBED.pop(next(iter(_DESCRIBED)), None)
        _DESCRIBED[k] = got
    return copy.deepcopy(_DESCRIBED[k])


def _describe(root, sid: str) -> dict:
    s = snap(root, sid)
    fa = snap(root, s["parents"][0])["files"] if s["parents"] else {}
    changes = _diff_files(root, fa, s["files"])
    cols, published, decided, settings, sources = [], [], [], [], 0
    for c in changes:
        rel = c["path"]
        if "records" in c and rel.startswith(layout.SOURCE_ENTRIES + "/"):
            sources += len(c["records"]["added"])
        elif "records" in c:
            r = c["records"]
            if r["added"] or r["changed"] or r["removed"]:
                cols.append({"name": _collection_name(rel), "path": rel, **r})
        elif "hs" in c:
            published += c["hs"]["added"] + c["hs"]["changed"]
        elif "decisions" in c:
            d = c["decisions"]
            decided += d["added"] + d["changed"] + d["removed"]
        elif rel.startswith(layout.RULES_DIR + "/") or rel in (layout.MANIFEST, "wiki.yaml"):
            settings.append(PurePosixPath(rel).name)
    plural = lambda n, w: f"{n:,} {w}{'' if n == 1 else 's'}"
    parts = []

    def counts(a, c, r) -> str:
        return ", ".join(b for b in (f"added {plural(a, 'record')}" if a else "",
                                     f"corrected {plural(c, 'record')}" if c else "",
                                     f"removed {plural(r, 'record')}" if r else "") if b)
    if len(cols) > 3:                              # many collections: one line of totals, the detail on the change's page
        parts.append(counts(*(sum(len(c[k]) for c in cols) for k in ("added", "changed", "removed")))
                     + f" across {len(cols)} collections")
    for c in cols if len(cols) <= 3 else ():
        parts.append(f"{counts(len(c['added']), len(c['changed']), len(c['removed']))} in {c['name']}")
    if published:
        parts.append(f"made {plural(len(published), 'id')} permanent")
    if decided:
        parts.append(f"recorded {plural(len(decided), 'review decision')}")
    if sources:
        parts.append(f"kept {plural(sources, 'source')}")
    if settings:
        parts.append(f"changed {', '.join(sorted(set(settings)))}")
    head_ = (parts[0][0].upper() + parts[0][1:] + (f"; {'; '.join(parts[1:])}" if len(parts) > 1 else "")) if parts \
        else "No change to the records"
    msg = "" if s.get("auto") else s.get("message", "")
    return {"sid": sid, "time": s["time"], "author": s.get("author", ""), "message": msg, "headline": head_,
            "parts": parts, "collections": cols, "published": published, "decisions": decided,
            "settings": sorted(set(settings)), "squashed": s.get("squashed", 0), "kind": s.get("kind", ""),
            "signed": bool(s.get("signature")), "description": (s.get("fields") or {}).get("description", "")}


_PATH = re.compile(r"""(?:[A-Za-z]:[\\/]|\\\\|/(?:home|Users|tmp|var|mnt)/)[^\s'"]*""")


def plain_command(text: str) -> str:
    """A command line as a snapshot message keeps it: absolute paths (which carry user names) cut to their
    file name: `hydra-ctl import C:/Users/x/.../batch.jsonl` -> `hydra-ctl import batch.jsonl`."""
    return _PATH.sub(lambda m: PurePosixPath(m.group(0).replace("\\", "/")).name or "…", text)


def _line(root) -> tuple[str, list[str]]:
    """The current branch and its snapshots, oldest first; refused on a merge (only a straight line is rewritten)."""
    branch, top = head(root)
    if not branch or not top:
        raise HistoryError("this works on a branch with snapshots; switch to one first")
    if dirty(root):
        raise HistoryError("some changes are not in a snapshot yet: take one (`history snapshot`) first")
    chain, cur = [], top
    while cur:
        s = snap(root, cur)
        if len(s["parents"]) > 1:
            raise HistoryError(f"{cur[:12]} is a merge; history with merges is not rewritten")
        chain.append(cur)
        cur = s["parents"][0] if s["parents"] else None
    return branch, chain[::-1]


def _guard(root, branch: str, old: set[str]) -> None:
    users = [f"branch {b}" for b, s in branches(root).items() if b != branch and ancestors(root, s) & old]
    users += [f"tag {t}" for t, s in tags(root).items() if s in old]
    if users:
        raise HistoryError(f"{', '.join(users)} depend on snapshots this would rewrite")


def _write_snap(root, body: dict) -> str:
    text = json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False)
    new = _sha(text.encode("utf-8"))[:16]
    p = _snap_path(root, new)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + "\n", encoding="utf-8")
    return new


def _replay(root, parent: str | None, rest: list[str], change=lambda s: s) -> list[str]:
    """Write `rest` (oldest first) again on top of `parent`, each through `change`; -> the new ids.
    The files of each are unchanged; only parents (and what `change` alters) differ, so ids do (a
    snapshot nothing changes keeps its id)."""
    out = []
    for sid in rest:
        s = {k: v for k, v in snap(root, sid).items() if k != "id"}
        parent = _write_snap(root, change({**s, "parents": [parent] if parent else []}))
        out.append(parent)
    return out


def _finish(root, branch: str, new: list[str], old: list[str]) -> dict:
    """Point the branch at the last of `new`; delete the `old` snapshots the new line no longer holds."""
    _set_ref(root, f"heads/{branch}", new[-1])
    _set_head(root, branch)
    keep = set(new)
    for x in old:
        if x not in keep:
            _snap_path(root, x).unlink(missing_ok=True)
    return gc(root)


@_locked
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
    base = resolve(root, since) if since else None
    end = resolve(root, until) if until else line[-1]
    if (base and base not in line) or end not in line:
        raise HistoryError("`since` and `until` must be snapshots of this branch")
    i0, i1 = (line.index(base) + 1 if base else 0), line.index(end)
    group, rest = line[i0:i1 + 1], line[i1 + 1:]
    if not group:
        raise HistoryError("nothing to squash between `since` and `until`")
    _guard(root, branch, set(group) | set(rest))
    snaps = [snap(root, x) for x in group]
    preview = {"snapshots": len(group), "from": group[0][:12], "to": group[-1][:12],
               "first": snaps[0]["time"], "last": snaps[-1]["time"], "rewritten_after": len(rest),
               "authors": sorted({x.get("author", "") for x in snaps}), "message": message.strip(),
               "author": who or author(root), "changes": describe_range(root, base, end)}
    if not confirm:
        return {**preview, "next": "call again with confirm to replace these snapshots with one"}
    new = _write_snap(root, {"parents": [base] if base else [], "files": snaps[-1]["files"],
                             "message": message.strip(), "author": who or author(root), "auto": False,
                             "time": snaps[-1]["time"], "squashed": len(group)})
    line_new = [new] + _replay(root, new, rest)
    freed = _finish(root, branch, line_new, group + rest)
    return {**preview, "squashed_into": new, "tip": line_new[-1], "freed": freed}


@_locked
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
        return {**s, "message": plain_command(s.get("message", ""))} if s.get("auto") else s
    authors = sorted({snap(root, x).get("author", "") for x in line})
    touched = [x for x in line if change(snap(root, x)) != snap(root, x)]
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
    fa = snap(root, a)["files"] if a else {}
    out = {"collections": [], "published": 0}
    for c in _diff_files(root, fa, snap(root, b)["files"]):
        if "records" in c and not c["path"].startswith(layout.SOURCE_ENTRIES + "/"):
            r = c["records"]
            out["collections"].append({"name": _collection_name(c["path"]), "added": len(r["added"]),
                                       "changed": len(r["changed"]), "removed": len(r["removed"])})
        elif "hs" in c:
            out["published"] += len(c["hs"]["added"]) + len(c["hs"]["changed"])
    return out


# -------------------------------------------------------------------- merge

def _merge_records(base, ours, theirs) -> tuple[bytes | None, list[str]]:
    rb, ro, rt = (_records(x) if x is not None else {} for x in (base, ours, theirs))
    if None in (rb, ro, rt):
        return None, ["not a list of records"]
    out, conflicts = {}, []
    for k in sorted(set(rb) | set(ro) | set(rt), key=lambda k: (k not in ro, k)):
        b, o, t = rb.get(k), ro.get(k), rt.get(k)
        if o == t:
            got = o
        elif o == b:
            got = t
        elif t == b:
            got = o
        else:
            conflicts.append(k)
            got = o
        if got is not None:
            out[k] = got
    order = [k for k in ro if k in out] + [k for k in rt if k in out and k not in ro]
    return (json.dumps([out[k] for k in order], indent=1, ensure_ascii=False) + "\n").encode("utf-8"), conflicts


def _merge_decisions(base, ours, theirs) -> tuple[bytes, list[str]]:
    """Three-way by key; both sides changed one key differently: the safe answer, as `verdicts.load`
    does for two files (a merge pair becomes rejected, a pin is dropped)."""
    db, do, dt = (_decisions(x or b"{}") or {} for x in (base, ours, theirs))
    out, conflicts = {}, []
    for k in sorted(set(db) | set(do) | set(dt), key=str):
        b, o, t = db.get(k), do.get(k), dt.get(k)
        if o == t:
            got = o
        elif o == b:
            got = t
        elif t == b:
            got = o
        else:
            conflicts.append(str(k))
            got = None if str(k).startswith(PIN_PREFIXES) else "rejected"
        if got is not None:
            out[k] = got
    return yaml.safe_dump(out, sort_keys=True, allow_unicode=True).encode("utf-8"), conflicts


def _merge_canon(base, ours, theirs) -> tuple[bytes, list[str]]:
    """H-table rows: a state only moves forward, `not` lists join, members of the more decided
    row win; two different redirects of one H are a conflict (ours is kept)."""
    cb, co, ct = (_canon_rows(x or b"") or {} for x in (base, ours, theirs))
    out, conflicts = {}, []
    for k in sorted(set(cb) | set(co) | set(ct)):
        o, t = co.get(k), ct.get(k)
        if o is None or t is None:
            got = o or t
            if cb.get(k) is not None and (o is None) != (t is None) and (o or t) == cb.get(k):
                got = None                          # removed on one side, untouched on the other
        else:
            so, st = (hid.parse(o["h"])[0] or "p"), (hid.parse(t["h"])[0] or "p")
            got = dict(o if table.RANK[so] >= table.RANK[st] else t)
            got["not"] = sorted(set(o.get("not") or []) | set(t.get("not") or [])) or None
            if o.get("redirect") and t.get("redirect") and o["redirect"] != t["redirect"]:
                conflicts.append(k)
                got["redirect"] = o["redirect"]
            else:
                got["redirect"] = o.get("redirect") or t.get("redirect")
            got = {x: v for x, v in got.items() if v is not None}
        if got is not None:
            out[k] = got
    rows = sorted(out.values(), key=lambda r: (r.get("seq", 0), r["h"]))
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"), conflicts


def _merge_file(root, rel: str, b, o, t, prefer: str | None) -> tuple[str | None, list[str]]:
    """One file changed on both sides -> (sha of the result or None for deleted, what clashed).
    Each merger keeps its first side on a clash, so `prefer=theirs` runs it with the sides swapped."""
    data = lambda s: get(root, s) if s else None
    kind = _kind(rel)
    first, second = (t, o) if prefer == "theirs" else (o, t)
    if kind == "collection" and o and t:
        merged, clash = _merge_records(data(b), data(first), data(second))
    elif kind == "decisions":
        merged, clash = _merge_decisions(data(b), data(o), data(t))
        return put(root, merged), clash       # settled by the safe-answer rule: reported, never a stop
    elif kind == "canon":
        merged, clash = _merge_canon(data(b), data(first), data(second))
    else:
        return first, ["changed on both sides"]
    if merged is None:
        return first, clash
    return put(root, merged), clash


@_locked
def merge(root, other: str, *, prefer: str | None = None, message: str = "") -> dict:
    """Merge snapshot/branch `other` into the current branch. Files changed on one side
    only are taken from that side; a collection merges record by record, decision files
    and the H-table by their own rules. A record (or file) changed differently on both
    sides is a conflict: nothing is written unless `prefer` ("ours" | "theirs") settles it."""
    root = Path(root)
    branch, cur = head(root)
    if not cur:
        raise HistoryError("no snapshot yet to merge into")
    if dirty(root):
        raise HistoryError("there are changes since the last snapshot; `history snapshot` them first")
    them = resolve(root, other)
    if them in ancestors(root, cur):
        return {"merged": False, "reason": "already contained", "changed": []}
    base = merge_base(root, cur, them)
    fb = snap(root, base)["files"] if base else {}
    fo, ft = snap(root, cur)["files"], snap(root, them)["files"]
    result, conflicts, notes = {}, {}, {}
    for rel in sorted(set(fb) | set(fo) | set(ft)):
        b, o, t = fb.get(rel), fo.get(rel), ft.get(rel)
        if o == t:
            got = o
        elif o == b:
            got = t
        elif t == b:
            got = o
        else:
            got, clash = _merge_file(root, rel, b, o, t, prefer)
            if clash and not prefer and _kind(rel) != "decisions":
                conflicts[rel] = clash
                continue
            if clash:
                notes[rel] = clash
        if got:
            result[rel] = got
    if conflicts:
        return {"merged": False, "conflicts": conflicts, "base": base,
                "reason": "conflicts: settle them with --ours or --theirs, or edit and merge again"}
    changed = _write_files(root, result)
    sid = snapshot(root, message or f"merge {other} into {branch or cur[:12]}", parents=[cur, them], force=True)
    return {"merged": True, "snapshot": sid, "changed": changed, "settled": notes, "base": base}


# ------------------------------------------------------------- compare, gc

def checkout_to(root, ref: str, dest) -> Path:
    """Write snapshot `ref` as a plain archive folder at `dest` (for building it aside)."""
    files = snap(root, resolve(root, ref))["files"]
    dest = Path(dest)
    for rel, sha in files.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(get(root, sha))
    return dest


def compare(root, a: str, b: str | None = None) -> dict:
    """Build both sides in memory and compare what they produce: entities, merges, open questions."""
    def compiled(ref):
        with tempfile.TemporaryDirectory(prefix="hydra-compare-") as tmp:
            where = Path(root) if ref is None else checkout_to(root, ref, Path(tmp) / "a")
            cap: dict = {}
            build.build_archive(where, write=False, capture=cap)
            r = cap["resolved"]
            groups = {}
            for rec in r.records:
                groups.setdefault(ids.survivor(r.survivors, rec["id"]), set()).add(rec["id"])
            ents = {s: r.cap.get(s, s) for s in r.ents}
            merged = {frozenset(g) for g in groups.values() if len(g) > 1}
            open_ = sum(1 for row in cap["ledger"] if row.get("status") in ("proposed", "unresolved", "conflict"))
            return ents, merged, open_

    ea, ma, qa = compiled(a)
    eb, mb, qb = compiled(b)
    return {"entities": {"before": len(ea), "after": len(eb),
                         "added": sorted(eb[k] for k in set(eb) - set(ea)),
                         "removed": sorted(ea[k] for k in set(ea) - set(eb)),
                         "renamed": sorted((ea[k], eb[k]) for k in set(ea) & set(eb) if ea[k] != eb[k])},
            "merges": {"new": sorted(sorted(g) for g in mb - ma), "undone": sorted(sorted(g) for g in ma - mb)},
            "open_questions": {"before": qa, "after": qb}}


def gc(root) -> dict:
    """Delete stored files no snapshot refers to."""
    keep = set()
    for sid in _all_snaps(root):
        keep.update(snap(root, sid)["files"].values())
    removed = 0
    d = _h(root) / "objects"
    for p in d.rglob("*") if d.is_dir() else []:
        if p.is_file() and p.name not in keep:
            p.unlink()
            removed += 1
    return {"kept": len(keep), "removed": removed}


def init_from(root, src: Path) -> None:
    """Copy another archive's history (`init FILE.hydra` keeps the pack's history)."""
    s = Path(src) / layout.HISTORY_DIR
    if s.is_dir():
        shutil.copytree(s, _h(root), dirs_exist_ok=True)
