"""history/merge.py — merge a snapshot or branch into the current branch, or revert ranges of steps, on one three-way:
a collection record by record, the decision files, the H-table, the questions, the citation log, hydra.yaml and the
H change log by their own rules; a clash stops it unless `prefer` settles it.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from hydra.archive import io, layout
from hydra.review import questions
from hydra.universe import hid, table
from hydra.review.verdicts import PIN_PREFIXES
from hydra.archive.history import store, read, branches


# -------------------------------------------------------------------- merge

def _merge_records(base, ours, theirs) -> tuple[bytes | None, list[str]]:
    rb, ro, rt = (read._records(x) if x is not None else {} for x in (base, ours, theirs))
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


def _merge_decisions(base, ours, theirs, safe: bool = True) -> tuple[bytes, list[str]]:
    """Three-way by key; both sides changed one key differently: the safe answer, as `verdicts.load`
    does for two files (a merge pair becomes rejected, a pin is dropped)."""
    db, do, dt = (read._decisions(x or b"{}") or {} for x in (base, ours, theirs))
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
            got = (None if str(k).startswith(PIN_PREFIXES) else "rejected") if safe else o
        if got is not None:
            out[k] = got
    return yaml.safe_dump(out, sort_keys=True, allow_unicode=True).encode("utf-8"), conflicts


def _merge_canon(base, ours, theirs) -> tuple[bytes, list[str]]:
    """H-table rows: a state only moves forward, `not` lists join, members of the more decided
    row win; two different redirects of one H are a conflict (ours is kept)."""
    cb, co, ct = (read._canon_rows(x or b"") or {} for x in (base, ours, theirs))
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


def _three_way(b, o, t):
    """-> (value, clashed): one key's value on each side against the base."""
    if o == t:
        return o, False
    if o == b:
        return t, False
    if t == b:
        return o, False
    return o, True


def _merge_questions(base, ours, theirs) -> tuple[bytes | None, list[str]]:
    """The question file by question id: a question either side added joins; one answered, dismissed or reopened
    on one side only takes that side; one changed differently on both is a clash (ours is kept)."""
    qb, qo, qt = (read._questions(x) if x is not None else {} for x in (base, ours, theirs))
    if None in (qb, qo, qt):
        return None, ["not a list of questions"]
    out, conflicts = {}, []
    for k in [*qo, *(k for k in qt if k not in qo), *(k for k in qb if k not in qo and k not in qt)]:
        got, clash = _three_way(qb.get(k), qo.get(k), qt.get(k))
        if clash:
            conflicts.append(k)
        if got is not None:
            out[k] = got
    order = [k for k in qo if k in out] + [k for k in qt if k in out and k not in qo]
    return (questions.HEADER + io.dumps_yaml({"questions": [out[k] for k in order]})).encode("utf-8"), conflicts


def _merge_citations(base, ours, theirs) -> tuple[bytes | None, list[str]]:
    """The citation log by row: rows either side added join (ours first, then theirs'); a record and source whose
    latest row differs on both sides is a clash, and the kept side's row is put last so it is the one that reads."""
    rb, ro, rt = (read._citation_rows(x) if x is not None else [] for x in (base, ours, theirs))
    if None in (rb, ro, rt):
        return None, ["not a list of rows"]
    key = lambda r: (r.get("record"), r.get("source")) if r.get("record") and r.get("source") else json.dumps(r, sort_keys=True)
    latest = lambda rows: {key(r): r for r in rows}
    lb, lo, lt = latest(rb), latest(ro), latest(rt)
    out = list(ro) + [r for r in rt if r not in ro]
    conflicts = []
    for k in {*lo, *lt}:
        want, clash = _three_way(lb.get(k), lo.get(k), lt.get(k))
        if clash:
            conflicts.append("/".join(map(str, k)) if isinstance(k, tuple) else k)
        if want is not None and latest(out).get(k) != want:
            out.append(want)
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out).encode("utf-8"), sorted(conflicts)


def _merge_manifest(base, ours, theirs) -> tuple[bytes | None, list[str]]:
    """hydra.yaml by top key; `collections` and `collection_groups` by name inside. A key or name changed differently
    on both sides is a clash (ours is kept)."""
    db, do, dt = (read._decisions(x) if x is not None else {} for x in (base, ours, theirs))
    if None in (db, do, dt):
        return None, ["not a mapping"]
    out, conflicts = {}, []
    for k in [*do, *(k for k in dt if k not in do), *(k for k in db if k not in do and k not in dt)]:
        b, o, t = db.get(k), do.get(k), dt.get(k)
        if k in _BY_NAME and all(isinstance(x, dict) or x is None for x in (b, o, t)):
            b, o, t = b or {}, o or {}, t or {}
            got = {}
            for n in [*o, *(n for n in t if n not in o), *(n for n in b if n not in o and n not in t)]:
                v, clash = _three_way(b.get(n), o.get(n), t.get(n))
                if clash:
                    conflicts.append(f"{k}.{n}")
                if v is not None:
                    got[n] = v
            if got or k in do:
                out[k] = got
            continue
        v, clash = _three_way(b, o, t)
        if clash:
            conflicts.append(str(k))
        if v is not None:
            out[k] = v
    return io.dumps_yaml(out).encode("utf-8"), conflicts


_BY_NAME = ("collections", "collection_groups")


def _merge_changes(base, ours, theirs) -> tuple[bytes, list[str]]:
    """The H change log: every row either side has, once, in time order (a tie keeps ours first). Never a clash:
    the log only grows."""
    lines, seen = [], set()
    for x in (base, ours, theirs):
        for line in (x or b"").decode("utf-8", "replace").splitlines():
            if line.strip() and line not in seen:
                seen.add(line)
                lines.append(line)

    def at(line):
        try:
            return str(json.loads(line).get("at") or "")
        except (ValueError, AttributeError):
            return ""
    lines.sort(key=at)
    return "".join(l + "\n" for l in lines).encode("utf-8"), []


_EMPTY = {"collection": lambda m: read._records(m) == {}, "questions": lambda m: read._questions(m) == {},
          "citations": lambda m: not m.strip()}


def _merge_file(root, rel: str, b, o, t, prefer: str | None, report_decisions: bool = False) -> tuple[str | None, list[str]]:
    """One file changed on both sides -> (sha of the result or None for deleted, what clashed).
    Each merger keeps its first side on a clash, so `prefer=theirs` runs it with the sides swapped."""
    data = lambda s: store.get(root, s) if s else None
    kind = read._kind(rel)
    first, second = (t, o) if prefer == "theirs" else (o, t)
    if kind == "collection":
        merged, clash = _merge_records(data(b), data(first), data(second))
    elif kind == "decisions" and report_decisions:
        merged, clash = _merge_decisions(data(b), data(first), data(second), safe=False)
    elif kind == "decisions":
        merged, clash = _merge_decisions(data(b), data(o), data(t))
        return store.put(root, merged), clash       # settled by the safe-answer rule: reported, never a stop
    elif kind == "canon":
        merged, clash = _merge_canon(data(b), data(first), data(second))
    elif kind == "changes":
        merged, clash = _merge_changes(data(b), data(first), data(second))
    elif kind in ("questions", "citations", "manifest"):
        merger = {"questions": _merge_questions, "citations": _merge_citations, "manifest": _merge_manifest}[kind]
        merged, clash = merger(data(b), data(first), data(second))
    else:
        return first, ["changed on both sides"]
    if merged is None:
        return first, clash
    if kind in _EMPTY and _EMPTY[kind](merged) and (o is None or t is None):
        return None, clash                           # a file the range created, with nothing left in it: gone
    same = {"collection": read._records, "decisions": read._decisions, "manifest": read._decisions, "questions": read._questions}.get(kind)
    if same and o and same(merged) is not None and same(merged) == same(data(o)):
        return o, clash                              # the same content as ours: keep ours' bytes, not a re-dump
    return store.put(root, merged), clash


def _combine(root, fb: dict, fo: dict, ft: dict, prefer: str | None, *, report_decisions: bool = False,
             keep=lambda rel: False) -> tuple[dict, dict, dict]:
    """The three-way over whole file maps, `merge` and `revert` alike: base `fb`, our side `fo`, their side `ft`.
    -> (the result's file map, {path: clashes} not settled, {path: clashes} settled by `prefer` or the safe answer).
    A clash that is not settled leaves our side's answer in the map; the caller decides whether to stop.
    `keep(rel)` marks a path that stays as our side has it."""
    result, conflicts, notes = {}, {}, {}
    for rel in sorted(set(fb) | set(fo) | set(ft)):
        b, o, t = fb.get(rel), fo.get(rel), ft.get(rel)
        if keep(rel) or o == t:
            got = o
        elif o == b:
            got = t
        elif t == b:
            got = o
        else:
            got, clash = _merge_file(root, rel, b, o, t, prefer, report_decisions)
            if clash and not prefer and (report_decisions or read._kind(rel) != "decisions"):
                conflicts[rel] = clash
            elif clash:
                notes[rel] = clash
        if got:
            result[rel] = got
    return result, conflicts, notes


@store._locked
def merge(root, other: str, *, prefer: str | None = None, message: str = "") -> dict:
    """Merge snapshot/branch `other` into the current branch. Files changed on one side
    only are taken from that side; a collection merges record by record, decision files
    and the H-table by their own rules. A record (or file) changed differently on both
    sides is a conflict: nothing is written unless `prefer` ("ours" | "theirs") settles it."""
    root = Path(root)
    branch, cur = store.head(root)
    if not cur:
        raise store.HistoryError("no snapshot yet to merge into")
    if store.dirty(root):
        raise store.HistoryError("there are changes since the last snapshot; `history snapshot` them first")
    them = store.resolve(root, other)
    if them in store.ancestors(root, cur):
        return {"merged": False, "reason": "already contained", "changed": []}
    base = store.merge_base(root, cur, them)
    fb = store.snap(root, base)["files"] if base else {}
    fo, ft = store.snap(root, cur)["files"], store.snap(root, them)["files"]
    result, conflicts, notes = _combine(root, fb, fo, ft, prefer)
    if conflicts:
        return {"merged": False, "conflicts": conflicts, "base": base,
                "reason": "conflicts: settle them with --ours or --theirs, or edit and merge again"}
    changed = branches._write_files(root, result)
    sid = store.snapshot(root, message or f"merge {other} into {branch or cur[:12]}", parents=[cur, them], force=True)
    return {"merged": True, "snapshot": sid, "changed": changed, "settled": notes, "base": base}


# ------------------------------------------------------------------- revert

UNTOUCHED = (layout.CANON, layout.CHANGES)      # the H-table and its log: an id made permanent stays (D7)


def _under(rel: str, paths) -> bool:
    return any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in paths)


def _preview(root, fo: dict, result: dict) -> dict:
    """What `result` changes against our side `fo`, by kind: collections, questions, citations, decisions, other files."""
    cols, files = [], []
    out = {"collections": cols, "questions": {}, "citations": {}, "decisions": {}, "other_files": files}
    for rel in sorted(set(fo) | set(result)):
        if fo.get(rel) == result.get(rel):
            continue
        kind = read._kind(rel)
        da = store.get(root, fo[rel]) if rel in fo else None
        db = store.get(root, result[rel]) if rel in result else None
        if kind == "collection":
            r = read._summary(kind, da, db).get("records")
            if r:
                cols.append({"path": rel, "name": read._collection_name(rel), **r})
                continue
        elif kind == "decisions":
            out["decisions"][rel] = read._summary(kind, da, db)["decisions"]
            continue
        elif kind == "questions":
            qa, qb = read._questions(da or b"") or {}, read._questions(db or b"") or {}
            out["questions"] = {"added": sorted(set(qb) - set(qa)), "removed": sorted(set(qa) - set(qb)),
                                "changed": sorted(k for k in qb if k in qa and qb[k] != qa[k])}
            continue
        elif kind == "citations":
            ra, rb = read._citation_rows(da or b"") or [], read._citation_rows(db or b"") or []
            out["citations"] = {"added": [r for r in rb if r not in ra], "removed": [r for r in ra if r not in rb]}
            continue
        files.append({"path": rel, "change": "added" if rel not in fo else "removed" if rel not in result else "changed"})
    return out


@store._locked
def revert(root, ranges, *, skip=(), prefer: str | None = None, confirm: bool = False,
           message: str = "", who: str | None = None) -> dict:
    """Take back what the steps in each range `(a, b)` did, on the current branch: per file, the three-way of `merge`
    with base `b` (the end), our side the branch now, their side `a` (the start). A record the range added and nobody
    changed since goes; one it corrected goes back; one changed later is a conflict (`prefer="ours"` keeps it as it is
    now, `"theirs"` takes it back too). Decisions that clash are reported, never settled by the safe answer.
    `universe/canon.jsonl` and `universe/changes.jsonl` are never touched, and a path in `skip` (or under it) stays.
    Without `confirm`: nothing is written, the preview. With it: the files and one snapshot, refused while a conflict
    is open or the working files have unsnapshotted changes."""
    root = Path(root)
    branch, cur = store.head(root)
    if not cur:
        raise store.HistoryError("no snapshot yet to revert")
    skip = tuple(p.strip("/").replace("\\", "/") for p in skip)
    keep = lambda rel: rel in UNTOUCHED or _under(rel, skip)
    fo = store.snap(root, cur)["files"]
    now, conflicts, spans = dict(fo), {}, []
    for a, b in ranges:
        sa, sb = store.resolve(root, a), store.resolve(root, b)
        spans.append((sa, sb))
        now, clash, _ = _combine(root, store.snap(root, sb)["files"], now, store.snap(root, sa)["files"], prefer,
                                 report_decisions=True, keep=keep)
        for rel, what in clash.items():
            conflicts[rel] = sorted({*conflicts.get(rel, ()), *map(str, what)})
    out = {"ranges": [list(s) for s in spans], "conflicts": conflicts, "file_map": now,
           "changed": sorted(rel for rel in set(fo) | set(now) if fo.get(rel) != now.get(rel)),
           **_preview(root, fo, now)}
    if not confirm:
        return {"reverted": False, "preview": True, **out}
    if conflicts and not prefer:
        return {"reverted": False, "preview": False, "reason": "conflicts: settle them with prefer=ours or theirs", **out}
    if store.dirty(root):
        raise store.HistoryError("there are changes since the last snapshot; `history snapshot` them first")
    wrote = branches._write_files(root, now)
    text = message or "revert " + ", ".join(f"{a[:8]}..{b[:8]}" for a, b in spans)
    sid = store.snapshot(root, text, who=who) if wrote else None
    return {"reverted": bool(sid), "preview": False, "snapshot": sid, "written": wrote, **out}
