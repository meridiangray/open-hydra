"""sources/found.py — what a kept source gave the archive: the Documents Trace's "Found" list (hydra-docs
plans/trace.md §10), computed on read from the records, the citation rows and git; nothing is stored in the
archive's own files.

    found(root, source)     -> {"source", "url", "chars", "rows": [...], "by_time": [record ids], "counts": {...}}

A record belongs to the source when its `sources` names the source (`by: "id"`) or, failing that, its `sourceUrl` is
the source's URL (`by: "url"`). A row, in the document's order:

    record  the record's id               schema  its type            cat    its category (categories.py)
    field   where the words came from: "citation" (a citation row's quote) or "notes"
    quote   the words, as the kept text has them (word for word, spacing and curly quotes not counted); None when the
            record's own words are not in the text, which stay in `claimed`
    at      [start, end] of the quote in the kept text, or None
    page    the PDF page of the quote or the page the record cites, or None
    placed  "quote" (found in the text), "page" (the record cites a page), "name" (an entity's first mention by name,
            a fallback and not proof) or None (not placed: last in the list, never dropped)
    more    the record's further quotes found in the text: [{at, quote}]
    saved   when git first holds the record (ISO time), or None
    date    the record's own date as recorded (an event's `date`, else a tie's `startDate` / `endDate`), or None
    by      "id" or "url"

Entities sit at their earliest quote, links and events at their first quote. `by_time` is the record ids, newest saved
first (the Time order). The answer is cached in `.hydra/cache/found/<source>.json`, keyed by the text's hash and the
state of the records, citations, source entries and history, so a changed record or text is read again."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from hydra.api import sources as kept
from hydra.sources import citations
from hydra.schema import loader as schema
from hydra.archive import layout, resources, vcsread
from hydra.sources import categories

VERSION = 2
_RANK = {"ent": 0, "hold": 1, "event": 3}               # in one sentence: the entity first, then holdings, links, events


def _values(rec: dict, prop: str) -> list[str]:
    return [str(v) for v in (rec.get("properties") or {}).get(prop) or [] if isinstance(v, (str, int, float))]


def _local(rid) -> str:
    return str(rid).split(":", 1)[-1]


def _state(root: Path, text_sha: str) -> str:
    """What a found list depends on: the text, the size and time of every file it reads, and the repository's head."""
    cols, ents = resources.record_files(root)
    stats = []
    for f in [*cols, *ents, root / citations.PATH]:
        try:
            st = f.stat()
            stats.append([f.name, st.st_size, st.st_mtime_ns])
        except OSError:
            stats.append([f.name])
    return hashlib.sha1(json.dumps([VERSION, text_sha, stats, vcsread.head(root)]).encode()).hexdigest()


def _times(root: Path, wanted: dict[str, set[str]]) -> dict[str, str]:
    """{record id: the time of the first snapshot that holds it}; `wanted` is {collection file: record ids}."""
    if not wanted or not vcsread.is_repo(root):
        return {}
    first: dict[str, str] = {}
    for rel, ids in wanted.items():
        todo = set(ids)
        if not vcsread.first_added(root, rel):                    # the file was never committed
            continue
        try:
            commits = vcsread.log(root, "HEAD", 1 << 30, paths=[rel])[::-1]      # oldest first
            for c in commits:
                recs = vcsread.records(vcsread.blobs(root, c["sha"], [rel]).get(rel) or b"") or {}
                for rid in [r for r in todo if r in recs]:
                    first.setdefault(rid, c["time"])
                    todo.discard(rid)
                if not todo:
                    break
        except (OSError, ValueError, vcsread.VcsError):
            continue
    return first


def _page_start(ranges: list[dict], page) -> int | None:
    for r in ranges:
        if str(r["page"]) == str(page):
            return r["start"]
    return None


def _compute(root: Path, entry: dict, idx) -> dict:
    sid = _local(entry["id"])
    url = ((entry.get("properties") or {}).get("sourceUrl") or [None])[0]
    cites = {_local(r): d for (r, s), d in citations.load(root).items() if _local(s) == sid}
    ranges = idx.ranges if idx else []
    recs = []
    for f in resources.record_files(root)[0]:
        rel = f"{layout.COLLECTIONS_DIR}/{f.name}"
        recs += [(rel, r) for r in kept.load_records(f) if isinstance(r, dict) and r.get("id")]
    schema.ensure_for(root)
    kinds = {}
    for _, r in recs:
        kinds[r["id"]] = r.get("schema") or ""
        for n in _values(r, "name")[:1]:
            kinds.setdefault(n, r.get("schema") or "")
    rows, wanted, counts = [], {}, {"quote": 0, "page": 0, "name": 0, "unplaced": 0}
    for rel, r in recs:
        kind = r.get("schema") or ""
        if schema.is_a(kind, "Document"):
            continue
        by = "id" if sid in map(_local, _values(r, "sources")) else "url" if url and url in _values(r, "sourceUrl") else None
        if by is None:
            continue
        cat = categories.category(kind, kinds.get((_values(r, "asset") or [""])[0]))
        cite = cites.get(r["id"]) or {}
        cands = [("citation", q) for q in [citations.shown_quote(cite.get("quote"))] if q]
        cands += [("notes", q) for q in map(citations.shown_quote, _values(r, "notes")) if q]
        hits = []
        for field, q in cands:
            if idx and kept.full_clause(q) and (hit := idx.locate(q)):
                hits.append({"field": field, "quote": q, "at": [hit["start"], hit["end"]]})
        row = {"record": r["id"], "schema": kind, "cat": cat, "field": None, "quote": None, "at": None,
               "page": None, "placed": None, "more": [], "saved": None, "date": next(iter(_values(r, "date") + _values(r, "startDate") + _values(r, "endDate")), None), "by": by}
        interval = schema.is_a(kind, "Interval")
        if hits:
            pick = hits[0] if interval else min(hits, key=lambda h: h["at"][0])
            row.update(field=pick["field"], quote=pick["quote"], at=pick["at"], placed="quote")
            row["more"] = [{"at": h["at"], "quote": h["quote"]} for h in hits if h["at"] != pick["at"]]
        else:
            if cands:
                row["claimed"] = cands[0][1]
            page = cite.get("pdfPages") or cite.get("pages")
            if page:
                start = _page_start(ranges, page)
                row.update(page=page, placed="page", at=None if start is None else [start, start])
            elif idx and not interval:
                for n in (_values(r, "name") + _values(r, "alias"))[:3]:
                    if len(n) >= 4 and (hit := idx.locate(n, whole=True)):
                        row.update(at=[hit["start"], hit["end"]], placed="name")
                        break
        if row["at"] and ranges and not row["page"]:
            row["page"] = str(idx.page_of(row["at"][0]))
        counts[row["placed"] or "unplaced"] += 1
        wanted.setdefault(rel, set()).add(r["id"])
        rows.append(row)
    times = _times(root, wanted)
    for row in rows:
        row["saved"] = times.get(row["record"])

    def key(row):
        at = row["at"]
        if at:
            return (0, at[0], _RANK.get(row["cat"], 2), 0)
        if row["placed"] == "page":
            n = re.match(r"\d+", str(row["page"]))
            return (1, int(n.group()) if n else 1 << 30, 0, 0)
        return (2, 0, 0, 0)
    rows.sort(key=key)
    by_time = [r["record"] for r in sorted(rows, key=lambda r: r["saved"] or "", reverse=True)]
    return {"source": sid, "url": url, "chars": len(idx.text) if idx else 0, "rows": rows, "by_time": by_time, "counts": counts}


def found(root, source: str) -> dict:
    """What the kept source `source` (its id, with or without the prefix) gave the archive: see the module text.
    Raises IngestError when the archive keeps no such source."""
    root = Path(root)
    entry = kept.existing_source(root, source)
    idx = kept.index(root, entry["id"])
    state = _state(root, idx.text_sha1 if idx else hashlib.sha1(b"").hexdigest())
    cache = root / layout.CACHE_DIR / "found" / f"{_local(entry['id'])}.json"
    try:
        got = json.loads(cache.read_text(encoding="utf-8"))
        if got.get("state") == state:
            return got["found"]
    except (OSError, ValueError):
        pass
    out = _compute(root, entry, idx)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"state": state, "found": out}), encoding="utf-8")
    except OSError:
        pass
    return out
