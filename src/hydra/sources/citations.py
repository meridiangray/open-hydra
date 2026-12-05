"""citations.py — where in a source each record's facts are: the pages, a locator (a call number, a folio, a
box, a paragraph, a timestamp) and the words quoted. Any record can cite a source this way, relationships
too: FtM's `sources` (`proof`) is on Thing only, and a record's own fields say nothing of pages.

Kept beside the sources, one row per record and source, the latest row for a pair winning:

    .hydra/sources/citations.jsonl
    {"record": "<prefix>:<id>", "source": "<prefix>:<id>", "pages": "14-15", "pdfPages": "20-21",
     "locator": "...", "quote": "..."}

`pages` is the page number printed on the document ("14", "I-16"); `pdfPages` the page of the document as a file,
counting from its first page ("20"). A PDF's printed numbers start late and restart (page 20 prints "1"), so they are
two facts and a row may hold either or both (hydra/pagelabels.py maps one to the other where the numbers can be read).
`record` is a record of the last build; `source` a source document (a record in a `sources/` collection,
or any Document the build holds). A row with every detail blank removes the pair's row. A call number
that belongs to the whole document is its own field, `accessNumber`, on the source's record.

The page build (universe/pages.py) reads these with the record's `sources`: a cited source the record
does not list is added to its footnote, and each source shows its pages and locator.

    load(root)                  -> {(record, source): {pages, pdfPages, locator, quote}}
    check(root, rows)           -> (rows as they would be written, errors): ids resolved, nothing written
    add(root, rows)             -> the rows written (raises ValueError on any error, writing nothing)
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from hydra.schema import loader as schema
from hydra.archive import layout, recordindex, resources

PATH = f"{layout.SOURCES_DIR}/citations.jsonl"
DETAILS = ("pages", "pdfPages", "locator", "quote")
LIMIT = {"pages": 80, "pdfPages": 80, "locator": 200, "quote": 2000}
# the note hydra writes when it extracts a file's text: a checksum, not words anyone said
EXTRACT_NOTE = re.compile(r"^\s*sha1 of the text extracted from this file\b.*$", re.I | re.M)


def shown_quote(text) -> str:
    """A citation's quote as a reader sees it: without the extraction checksum note."""
    return "\n".join(l for l in str(text or "").splitlines() if not EXTRACT_NOTE.match(l)).strip()


def load(root) -> dict[tuple[str, str], dict]:
    """Every citation kept for the archive at `root`, by (record, source); the latest row for a pair wins."""
    out: dict[tuple[str, str], dict] = {}
    for r in resources.read_jsonl_kept(Path(root) / PATH):
        key = (r.get("record"), r.get("source"))
        if not all(isinstance(x, str) and x for x in key):
            continue
        detail = {k: str(r.get(k) or "").strip() for k in DETAILS}
        if any(detail.values()):
            out[key] = detail
        else:
            out.pop(key, None)
    return out


def where(detail: dict) -> str:
    """A citation's place in its source, as a footnote reads it: "p. 14", "pp. 14–15" (as printed), then "PDF p. 20"
    when the file's own page is known (in brackets after the printed one), then the locator."""
    def show(v: str, lead: str = "") -> str:
        v = (v or "").strip()
        if v and v[0].isdigit():
            many = any(c in v for c in ",-–")
            return lead + ("pp. " if many else "p. ") + v.replace("-", "–")
        return v
    printed, pdf = show(detail.get("pages")), show(detail.get("pdfPages"))
    if pdf:
        pdf = "PDF " + pdf
    pages = f"{printed} ({pdf})" if printed and pdf else printed or pdf
    return " · ".join(x for x in (pages, (detail.get("locator") or "").strip()) if x)


def _known(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """The archive's records {id: schema} (the record index), and its source documents {id or local id: id}."""
    if not (root / layout.CLAIMS_JSONL).is_file():
        raise ValueError(f"{root} has no build; build the archive first")
    schema.ensure_for(root)                              # is_a reads this archive's types
    records = {r["id"]: r["schema"] for r in recordindex.index(root).rows}
    docs: dict[str, str] = {}
    for rid, s in records.items():
        if s and schema.is_a(s, "Document"):
            docs[rid] = rid
            docs.setdefault(rid.split(":", 1)[-1], rid)           # the id records write in `sources`
    return records, docs


def check(root, rows) -> tuple[list[dict], list[str]]:
    """The rows as `add` would write them, each id resolved against the last build, and every problem found."""
    root = Path(root)
    if not isinstance(rows, list) or not rows:
        return [], ["give a list of citations: {record, source, pages?, pdfPages?, locator?, quote?}"]
    records, docs = _known(root)
    local = {}
    for rid in records:
        local.setdefault(rid.split(":", 1)[-1], []).append(rid)
    out, errors = [], []
    for i, r in enumerate(rows):
        at = f"citation {i + 1}"
        if not isinstance(r, dict):
            errors.append(f"{at}: not an object")
            continue
        rec, src = str(r.get("record") or ""), str(r.get("source") or "")
        if rec not in records:                            # a record's own id, without its prefix, if only one has it
            hits = local.get(rec, [])
            rec = hits[0] if len(hits) == 1 else rec
        if rec not in records:
            errors.append(f"{at}: no record '{r.get('record')}' in the last build" if not local.get(str(r.get("record")))
                          else f"{at}: '{r.get('record')}' names several records; give the prefixed id")
            continue
        if src not in docs:
            errors.append(f"{at}: no source document '{src}' (a record in a sources/ collection, or any Document)")
            continue
        unknown = set(r) - {"record", "source", *DETAILS}
        if unknown:
            errors.append(f"{at}: unknown field{'s' if len(unknown) > 1 else ''} {', '.join(sorted(unknown))}")
            continue
        row = {"record": rec, "source": docs[src]}
        for k in DETAILS:
            v = str(r.get(k) or "").strip()
            if len(v) > LIMIT[k]:
                errors.append(f"{at}: {k} is longer than {LIMIT[k]} characters")
            if v:
                row[k] = v
        out.append(row)
    return out, errors


def add(root, rows) -> list[dict]:
    """Write citations (see the module docstring); nothing is written when any row has an error."""
    root = Path(root)
    out, errors = check(root, rows)
    if errors:
        raise ValueError("; ".join(errors))
    p = root / PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        for row in out:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    cited(root, out)
    return out


def cited(root: Path, rows) -> None:
    """Citations were just written: the record index gives the notes of the cited records their pages."""
    ix = recordindex.index(root)
    for name in dict.fromkeys(ix.home(r["record"]) for r in rows):
        if name:
            recordindex.update(root, name)
