"""archive/recordmerge.py — merge two versions of one archive file against their common ancestor, by the file's own rules:
a collection record by record, the decision files, the H-table, the questions, the citation log, hydra.yaml and the
H change log. `hydra-ctl merge-file` runs it as git's merge driver; `PATTERNS` says which paths it has a rule for
(stated once, in `layout.MERGE_PATTERNS`; `vcs.attributes_text` writes them into `.gitattributes`).
"""
from __future__ import annotations

import json
import re

import yaml

from hydra.archive import io, layout, vcsread
from hydra.review import questions
from hydra.review.verdicts import PIN_PREFIXES
from hydra.universe import hid, table

PATTERNS = layout.MERGE_PATTERNS               # gitattributes pattern -> the rule's name
SETTLED = ("decisions",)                       # rules that settle a clash themselves (the safe answer): never a stop
_BY_NAME = ("collections", "collection_groups")


def _match(pattern: str, rel: str) -> bool:
    if "/" not in pattern:
        return rel.rsplit("/", 1)[-1] == pattern
    return re.fullmatch(re.escape(pattern).replace(r"\*", "[^/]*"), rel) is not None


def kind(rel: str) -> str:
    """The rule for the archive path `rel` (posix, from the archive root): a name from `PATTERNS`, or "file" for none."""
    return next((k for p, k in PATTERNS.items() if _match(p, rel)), "file")


# ------------------------------------------------------------------ reading

# -------------------------------------------------------------------- rules

def _merge_records(base, ours, theirs) -> tuple[bytes | None, list[str]]:
    rb, ro, rt = (vcsread.records(x) if x is not None else {} for x in (base, ours, theirs))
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
    db, do, dt = (vcsread.decisions(x or b"{}") or {} for x in (base, ours, theirs))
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
    cb, co, ct = (vcsread.canon_rows(x or b"") or {} for x in (base, ours, theirs))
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
    qb, qo, qt = (vcsread.question_rows(x) if x is not None else {} for x in (base, ours, theirs))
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
    rb, ro, rt = (vcsread.citation_rows(x) if x is not None else [] for x in (base, ours, theirs))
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
    db, do, dt = (vcsread.decisions(x) if x is not None else {} for x in (base, ours, theirs))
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


_MERGERS = {"collection": _merge_records, "decisions": _merge_decisions, "canon": _merge_canon,
            "questions": _merge_questions, "citations": _merge_citations, "manifest": _merge_manifest,
            "changes": _merge_changes}
_SAME = {"collection": vcsread.records, "decisions": vcsread.decisions, "manifest": vcsread.decisions, "questions": vcsread.question_rows}


def merge_bytes(rel: str, base: bytes | None, ours: bytes | None, theirs: bytes | None) -> tuple[bytes | None, list[str]]:
    """One file changed on both sides (bytes, None when absent) -> (the merged bytes, None when nothing is left; what
    clashed). Every rule keeps ours on a clash, except decisions, which settle by the safe answer. A path with no rule
    clashes whenever both sides differ."""
    k = kind(rel)
    if k not in _MERGERS:
        return ours, ["changed on both sides"]
    merged, clash = _MERGERS[k](base, ours, theirs)
    if merged is None:
        return ours, clash
    if k == "collection" and vcsread.records(merged) == {} and (ours is None or theirs is None):
        return None, clash                           # a file one side created, with nothing left in it: gone
    if k == "questions" and vcsread.question_rows(merged) == {} and (ours is None or theirs is None):
        return None, clash
    if k == "citations" and not merged.strip() and (ours is None or theirs is None):
        return None, clash
    same = _SAME.get(k)
    if same and ours is not None and same(merged) is not None and same(merged) == same(ours):
        return ours, clash                           # the same content as ours: keep ours' bytes, not a re-dump
    return merged, clash
