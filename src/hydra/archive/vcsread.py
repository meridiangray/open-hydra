"""vcsread.py — reading an archive's git repo in hydra's terms: `log` (commits with their trailers), `blobs` (a commit's
files as bytes), `describe` (what a commit did: headline, parts, collections, ...) and `first_added`. Read-only: it
never writes to the repo.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path, PurePosixPath

import yaml

from hydra.archive import layout, yamlcache
from hydra.review import questions
from hydra.sources import citations

_DECISION_FILES = re.compile(r"(^|/)(verdicts\.yaml)$")

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_FS, _RS = "\x1f", "\x1e"
_FORMAT = _FS.join(["%H", "%P", "%an", "%aI", "%s", "%b", "%(trailers:only,unfold)"]) + _RS


class VcsError(RuntimeError):
    pass


def _git(root, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(root), *args], input=stdin,
                           capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise VcsError(f"git failed: {e}") from e
    if p.returncode:
        raise VcsError(p.stderr.decode("utf-8", "replace").strip() or f"git {args[0]} failed")
    return p.stdout


def _trailers(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, val = line.partition(":")
        if sep and key.strip():
            out[key.strip()] = val.strip()
    return out


def _entries(raw: bytes) -> list[dict]:
    out = []
    for rec in raw.decode("utf-8", "replace").split(_RS):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, parents, author, time, subject, body, trailers = (rec.split(_FS) + [""] * 7)[:7]
        tr = _trailers(trailers)
        body = body.strip()
        if trailers.strip() and body.endswith(trailers.strip()):      # the body without its trailer block
            body = body[:-len(trailers.strip())].strip()
        out.append({"sha": sha, "parents": parents.split(), "author": author, "time": time, "subject": subject,
                    "body": body, "trailers": tr})
    return out


def is_repo(root) -> bool:
    """Is the archive folder a git repository (its own `.git` at the root)?"""
    return (Path(root) / ".git").exists()


def head(root) -> str | None:
    """The sha HEAD is at, or None (no repository, or no commit yet)."""
    try:
        return _git(root, "rev-parse", "--verify", "-q", "HEAD").decode().strip() or None
    except VcsError:
        return None


def branch(root) -> str | None:
    """The branch checked out, or None (no repository, or a detached HEAD)."""
    try:
        return _git(root, "symbolic-ref", "--short", "-q", "HEAD").decode().strip() or None
    except VcsError:
        return None


def dirty(root) -> list[str]:
    """The tracked-set paths that differ from HEAD (changed, added or removed), sorted; [] with no repository."""
    try:
        raw = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    except VcsError:
        return []
    return sorted({rec[3:].decode("utf-8") for rec in raw.split(b"\0") if len(rec) > 3})


def log(root, ref: str = "HEAD", n: int = 50, *, grep: str | None = None, paths=()) -> list[dict]:
    """The newest `n` commits reachable from `ref`, newest first: {sha, parents, author, time, subject, body, trailers}.
    `trailers` is {Key: value} (a repeated key keeps the last). `paths` keeps only commits that touched one of them.
    An unknown ref, or a repo with no commit, gives []."""
    args = (["log", f"--format={_FORMAT}", f"-n{int(n)}"] + ([f"--grep={grep}"] if grep else [])
            + [ref, "--", *(str(p).replace("\\", "/") for p in paths)])
    try:
        return _entries(_git(root, *args))
    except VcsError:
        return []


def blobs(root, commit: str, paths) -> dict[str, bytes | None]:
    """The bytes of each path in `commit` (None when the commit holds no such file), from one `git cat-file --batch`."""
    paths = list(paths)
    if not paths:
        return {}
    specs = [f"{commit}:{p}" for p in paths]
    raw = _git(root, "cat-file", "--batch", stdin=("\n".join(specs) + "\n").encode("utf-8"))
    out, pos = {}, 0
    for p in paths:
        end = raw.index(b"\n", pos)
        head = raw[pos:end].split()
        pos = end + 1
        if head[-1] == b"missing" or head[1] != b"blob":
            out[p] = None
            continue
        size = int(head[2])
        out[p] = raw[pos:pos + size]
        pos += size + 1
    return out


def tree(root, commit: str) -> dict[str, str]:
    """{path: blob sha} of every file in `commit`'s tree."""
    out = {}
    for rec in _git(root, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if rec:
            meta, _, path = rec.partition(b"\t")
            out[path.decode("utf-8")] = meta.split()[2].decode()
    return out


def _changed(root, a: str, b: str) -> tuple[dict, dict]:
    """The {path: blob sha} of what differs between commits `a` and `b`, one map per side."""
    fa, fb = {}, {}
    parts = _git(root, "diff-tree", "-r", "-z", "--no-renames", a, b).split(b"\0")
    for i in range(0, len(parts) - 1, 2):
        meta, path = parts[i].decode().lstrip(":").split(), parts[i + 1].decode("utf-8")
        sha_a, sha_b = meta[2], meta[3]
        if set(sha_a) != {"0"}:
            fa[path] = sha_a
        if set(sha_b) != {"0"}:
            fb[path] = sha_b
    return fa, fb


# ------------------------------------------------------------------ what a file's change did

def records(data: bytes) -> dict[str, dict] | None:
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


def decisions(data: bytes) -> dict | None:
    try:
        doc = yamlcache.parse_kept(data.decode("utf-8"))            # libyaml; one decisions file recurs across many commits
    except (yaml.YAMLError, UnicodeDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def canon_rows(data: bytes) -> dict[str, dict] | None:
    try:
        rows = [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
    except (ValueError, UnicodeDecodeError):
        return None
    return {r["h"].rsplit("-", 1)[-1]: r for r in rows if isinstance(r, dict) and r.get("h")}


def question_rows(data: bytes) -> dict[str, dict] | None:
    """The question file's questions by id."""
    doc = decisions(data)
    rows = (doc or {}).get("questions") or []
    if doc is None or not isinstance(rows, list) or not all(isinstance(q, dict) and q.get("id") for q in rows):
        return None
    return {str(q["id"]): q for q in rows}


def citation_rows(data: bytes) -> list[dict] | None:
    """The citation log's rows, in order (the latest row of a record and source wins, as `citations.load` reads it)."""
    try:
        rows = [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
    except (ValueError, UnicodeDecodeError):
        return None
    return rows if all(isinstance(r, dict) for r in rows) else None


def file_kind(rel: str) -> str:
    if rel.startswith(layout.COLLECTIONS_DIR + "/") and rel.endswith(".json"):
        return "collection"
    if rel.startswith(layout.SOURCE_ENTRIES + "/") and rel.endswith(".json"):
        return "collection"
    if _DECISION_FILES.search(rel):
        return "decisions"
    if rel == layout.CANON:
        return "canon"
    if rel == questions.FILE:
        return "questions"
    if rel == citations.PATH:
        return "citations"
    if rel == layout.MANIFEST:
        return "manifest"
    if rel == layout.CHANGES:
        return "changes"
    return "file"


def _summary(kind: str, a: bytes | None, b: bytes | None) -> dict:
    """What changed inside one file, in its own terms."""
    if kind == "collection":
        ra, rb = records(a or b"[]"), records(b or b"[]")
        if ra is not None and rb is not None:
            return {"records": {"added": sorted(set(rb) - set(ra)), "removed": sorted(set(ra) - set(rb)),
                                "changed": sorted(k for k in rb if k in ra and rb[k] != ra[k])}}
    if kind == "decisions":
        da, db = decisions(a or b"{}") or {}, decisions(b or b"{}") or {}
        return {"decisions": {"added": sorted(set(db) - set(da)), "removed": sorted(set(da) - set(db)),
                              "changed": sorted(k for k in db if k in da and db[k] != da[k])}}
    if kind == "canon":
        ca, cb = canon_rows(a or b"") or {}, canon_rows(b or b"") or {}
        return {"hs": {"added": sorted(set(cb) - set(ca)), "removed": sorted(set(ca) - set(cb)),
                       "changed": sorted(k for k in cb if k in ca and cb[k] != ca[k])}}
    return {}


def _diff_files(fa: dict, fb: dict, get) -> list[dict]:
    """Files that differ between two {path: blob sha} maps. `get(sha)` reads one file's bytes."""
    out = []
    for rel in sorted(set(fa) | set(fb)):
        if fa.get(rel) == fb.get(rel):
            continue
        change = "added" if rel not in fa else "removed" if rel not in fb else "modified"
        da = get(fa[rel]) if rel in fa else None
        db = get(fb[rel]) if rel in fb else None
        out.append({"path": rel, "change": change, **_summary(file_kind(rel), da, db)})
    return out


def _collection_name(rel: str) -> str:
    """A collection's file as a reader names it: collections/assets-bloodstock-estates.json -> "assets-bloodstock-estates"."""
    return PurePosixPath(rel).stem


def describe_changes(changes: list[dict]) -> dict:
    """What a list of file changes (`_diff_files`) did, in a reader's terms: {headline, parts, collections:
    [{name, path, added, changed, removed}] (record ids), published, decisions, settings}."""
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
    return {"headline": head_, "parts": parts, "collections": cols, "published": published, "decisions": decided,
            "settings": sorted(set(settings))}




def describe(root, a: str | None, b: str) -> dict:
    """What commit `b` did against `a` (None: against nothing, as for a lane's root commit), as
    {sid, time, author, message, headline, parts, collections, published, decisions,
    settings, ...}. `sid` is the commit's sha."""
    fa, fb = _changed(root, a or EMPTY_TREE, b)
    shas = sorted({*fa.values(), *fb.values()})
    cache: dict[str, bytes] = {}
    if shas:
        raw = _git(root, "cat-file", "--batch", stdin=("\n".join(shas) + "\n").encode())
        pos = 0
        for sha in shas:
            end = raw.index(b"\n", pos)
            size = int(raw[pos:end].split()[2])
            cache[sha] = raw[end + 1:end + 1 + size]
            pos = end + 1 + size + 1
    got = log(root, b, 1)
    head = got[0] if got else {"time": "", "author": "", "subject": ""}
    return {"sid": b, "time": head["time"], "author": head["author"], "message": head["subject"],
            **describe_changes(_diff_files(fa, fb, cache.__getitem__)),
            "squashed": 0, "kind": head.get("trailers", {}).get("Kind", ""), "signed": False, "description": ""}


def first_added(root, rel: str, ref: str = "HEAD") -> dict | None:
    """The commit on `ref` that first added the file `rel` (a `log` entry), or None when none did."""
    rel = rel.replace("\\", "/")
    try:
        raw = _git(root, "log", f"--format={_FORMAT}", "--diff-filter=A", ref, "--", rel)
    except VcsError:
        return None
    got = _entries(raw)
    return got[-1] if got else None
