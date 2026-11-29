"""sources/structure.py — the structure of a kept source's text, as spans (plans/doc-structure.md).

A span is `{kind, start, end, attrs}`: a kind from VOCABULARY and a half-open range of characters of the kept text.
The kept text is never rewritten (quotes must match it); a renderer lays the spans over it. Spans are stored in a
`structure.json` sidecar beside the kept source's file: `{version, adapter, built, spans}`.

    sidecar_path(file)            the sidecar beside a kept file: `<file name>.structure.json`
    make(adapter, spans, text)    the document to write (spans sorted, checked against `text`)
    write(path, doc) / read(path) the sidecar's file; read gives None when it is missing or broken
    problems(spans, text_len)     what is wrong with the spans: unknown kind, out of range, not nested
    fits(doc, text)               is the stored document still good for this text
    without(spans, kinds)         the spans minus some kinds (a renderer's "hide links" is `without(spans, {"link"})`)
    of_kind(spans, kind)          the spans of one kind, in text order

Spans nest like brackets: two spans are apart, or one holds the other (equal ranges count as held). Kinds, with the
attrs each takes (all optional unless noted):

    heading {level 1-6}   paragraph   list {ordered}   item   table   row   cell {header}
    kv   key   value      (an infobox field, a memo header; a value may hold several items)
    qualifier             (a Wikidata statement's qualifier)   quote
    figure {src, alt}   caption   credit
    note {id}   ref {target}        (a footnote, and the mark that points to it)
    furniture             (a running header or footer, a page number, a classification banner)
    redacted   unclear    (hydra's marks: [REDACTED], ~)
    page {page}           (a PDF page)
    link {href}           (a hyperlink, href absolute where the page's address is known)

A heading's span holds its words, not the `#` marks the kept text may have before them.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

VERSION = 1
SUFFIX = ".structure.json"
VOCABULARY = ("page", "table", "list", "quote", "kv", "figure", "row", "heading", "paragraph", "item", "cell", "key",
              "value", "qualifier", "caption", "credit", "note", "ref", "furniture", "redacted", "unclear", "link")
_ORDER = {k: i for i, k in enumerate(VOCABULARY)}       # outer kinds first when two spans cover the same range


def span(kind: str, start: int, end: int, **attrs) -> dict:
    return {"kind": kind, "start": start, "end": end, "attrs": {k: v for k, v in attrs.items() if v is not None}}


def order(spans: list[dict]) -> list[dict]:
    """The spans in text order, an outer span before what it holds."""
    return sorted(spans, key=lambda s: (s["start"], -s["end"], _ORDER.get(s["kind"], 99)))


def problems(spans: list, text_len: int) -> list[str]:
    """What is wrong with `spans` for a text of `text_len` characters; [] when they are good."""
    bad, ok = [], []
    for i, s in enumerate(spans):
        if not isinstance(s, dict) or not {"kind", "start", "end"} <= set(s):
            bad.append(f"span {i}: needs kind, start and end")
            continue
        if s["kind"] not in _ORDER:
            bad.append(f"span {i}: unknown kind '{s['kind']}'")
        elif not (isinstance(s["start"], int) and isinstance(s["end"], int)) or isinstance(s["start"], bool):
            bad.append(f"span {i} ({s['kind']}): start and end are whole numbers")
        elif not 0 <= s["start"] < s["end"] <= text_len:
            bad.append(f"span {i} ({s['kind']} {s['start']}-{s['end']}): outside the text (0-{text_len}) or empty")
        elif not isinstance(s.get("attrs", {}), dict):
            bad.append(f"span {i} ({s['kind']}): attrs is not an object")
        else:
            ok.append(s)
    open_ends: list[int] = []                           # the ends of the spans still open
    for s in order(ok):
        while open_ends and s["start"] >= open_ends[-1]:
            open_ends.pop()
        if open_ends and s["end"] > open_ends[-1]:
            bad.append(f"{s['kind']} {s['start']}-{s['end']} runs out of the span it starts in (ends at {open_ends[-1]})")
        else:
            open_ends.append(s["end"])
    return bad


def make(adapter: str, spans: list[dict], text: str) -> dict:
    """The sidecar document for `spans` of `text`; ValueError when they are not good for it."""
    bad = problems(spans, len(text))
    if bad:
        raise ValueError("; ".join(bad[:5]))
    return {"version": VERSION, "adapter": adapter, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "spans": [{"kind": s["kind"], "start": s["start"], "end": s["end"], "attrs": s.get("attrs") or {}}
                      for s in order(spans)]}


def sidecar_path(file: Path) -> Path:
    return file.with_name(file.name + SUFFIX)


def write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def read(path: Path) -> dict | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("spans"), list) and "adapter" in doc else None


def fits(doc: dict | None, text: str) -> bool:
    """The stored document is for this version of the format and its spans are good for `text`."""
    return bool(doc) and doc.get("version") == VERSION and not problems(doc["spans"], len(text))


def without(spans: list[dict], kinds) -> list[dict]:
    kinds = {kinds} if isinstance(kinds, str) else set(kinds)
    return [s for s in spans if s["kind"] not in kinds]


def of_kind(spans: list[dict], kind: str) -> list[dict]:
    return [s for s in order(spans) if s["kind"] == kind]


def counts(spans: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in spans:
        out[s["kind"]] = out.get(s["kind"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: _ORDER.get(kv[0], 99)))


def nest(spans: list[dict], text_len: int) -> list[dict]:
    """`spans` minus the ones that would break `problems`: unknown, out of range, or crossing an outer span. An adapter
    that cannot be sure of its own nesting (a page's markup is not) passes its spans through this."""
    kept, open_ends = [], []
    for s in order([s for s in spans if not problems([s], text_len)]):
        while open_ends and s["start"] >= open_ends[-1]:
            open_ends.pop()
        if open_ends and s["end"] > open_ends[-1]:
            continue
        open_ends.append(s["end"])
        kept.append(s)
    return kept
