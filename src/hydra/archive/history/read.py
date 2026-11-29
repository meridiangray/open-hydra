"""history/read.py — reading snapshots: `diff`, `records_at`, `describe` (what a snapshot did, in a reader's
terms), `plain_command`; and `checkout_to`, `compare` (builds both sides), `gc`, `init_from`.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path, PurePosixPath

import yaml

from hydra.build import run as build
from hydra.archive import layout, yamlcache
from hydra.review import ids, questions
from hydra.sources import citations
from hydra.archive.history import store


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


def _questions(data: bytes) -> dict[str, dict] | None:
    """The question file's questions by id."""
    doc = _decisions(data)
    rows = (doc or {}).get("questions") or []
    if doc is None or not isinstance(rows, list) or not all(isinstance(q, dict) and q.get("id") for q in rows):
        return None
    return {str(q["id"]): q for q in rows}


def _citation_rows(data: bytes) -> list[dict] | None:
    """The citation log's rows, in order (the latest row of a record and source wins, as `citations.load` reads it)."""
    try:
        rows = [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
    except (ValueError, UnicodeDecodeError):
        return None
    return rows if all(isinstance(r, dict) for r in rows) else None


def _kind(rel: str) -> str:
    if rel.startswith(layout.COLLECTIONS_DIR + "/") and rel.endswith(".json"):
        return "collection"
    if rel.startswith(layout.SOURCE_ENTRIES + "/") and rel.endswith(".json"):
        return "collection"
    if store.DECISION_FILES.search(rel):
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
    fa = store.snap(root, store.resolve(root, a))["files"]
    fb = store.snap(root, store.resolve(root, b))["files"] if b else store.current_files(root, keep_index=False)
    return _diff_files(root, fa, fb)


def _diff_files(root, fa: dict, fb: dict) -> list[dict]:
    out = []
    for rel in sorted(set(fa) | set(fb)):
        if fa.get(rel) == fb.get(rel):
            continue
        change = "added" if rel not in fa else "removed" if rel not in fb else "modified"
        da = store.get(root, fa[rel]) if rel in fa else None
        db = store.get(root, fb[rel]) if rel in fb else None
        out.append({"path": rel, "change": change, **_summary(_kind(rel), da, db)})
    return out


def _collection_name(rel: str) -> str:
    """A collection's file as a reader names it: collections/assets-bloodstock-estates.json -> "assets-bloodstock-estates"."""
    return PurePosixPath(rel).stem


def records_at(root, sid: str | None, rel: str) -> dict[str, dict]:
    """A collection's records by id as snapshot `sid` holds them ({} when it holds no such file)."""
    if not sid:
        return {}
    sha = store.snap(root, sid)["files"].get(rel)
    return (_records(store.get(root, sha)) or {}) if sha else {}


_DESCRIBED: dict = {}                 # (snapshot file) -> describe(): a snapshot and the objects it names never change


def describe(root, sid: str) -> dict:
    """What one snapshot did, in a reader's terms: {sid, time, author, message, headline, parts,
    collections: [{name, added, changed, removed}] (record ids), published, decisions, settings}."""
    import copy
    k = str(store._snap_path(root, sid))
    if k not in _DESCRIBED or not Path(k).is_file():
        got = _describe(root, sid)
        while len(_DESCRIBED) >= 1024:
            _DESCRIBED.pop(next(iter(_DESCRIBED)), None)
        _DESCRIBED[k] = got
    return copy.deepcopy(_DESCRIBED[k])


def _describe(root, sid: str) -> dict:
    s = store.snap(root, sid)
    fa = store.snap(root, s["parents"][0])["files"] if s["parents"] else {}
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


# ------------------------------------------------------------- compare, gc

def checkout_to(root, ref: str, dest) -> Path:
    """Write snapshot `ref` as a plain archive folder at `dest` (for building it aside)."""
    files = store.snap(root, store.resolve(root, ref))["files"]
    dest = Path(dest)
    for rel, sha in files.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(store.get(root, sha))
    return dest


def compare(root, a, b=None) -> dict:
    """Build both sides in memory and compare what they produce: entities, merges, open questions.
    A side is a ref, None (the working files), or a file map {path: sha} (a `revert` preview's result)."""
    def compiled(ref):
        with tempfile.TemporaryDirectory(prefix="hydra-compare-") as tmp:
            if isinstance(ref, dict):
                where = Path(tmp) / "a"
                for rel, sha in ref.items():
                    p = where / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(store.get(root, sha))
            else:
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
    for sid in store._all_snaps(root):
        keep.update(store.snap(root, sid)["files"].values())
    removed = 0
    store.drop_index(root)
    d = store._h(root) / "objects"
    for p in d.rglob("*") if d.is_dir() else []:
        if p.is_file() and p.name not in keep:
            p.unlink()
            removed += 1
    return {"kept": len(keep), "removed": removed}


def init_from(root, src: Path) -> None:
    """Copy another archive's history (`init FILE.hydra` keeps the pack's history)."""
    s = Path(src) / layout.HISTORY_DIR
    if s.is_dir():
        shutil.copytree(s, store._h(root), dirs_exist_ok=True, ignore=shutil.ignore_patterns(store.INDEX_FILE))
