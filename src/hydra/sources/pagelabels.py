"""pagelabels.py — the page number printed on a PDF's pages, and the PDF page it is on.

A citation can hold both (citations.py): `pages`, the number printed on the document ("1", "I-16"), and `pdfPages`,
the page of the file ("20", "126"). Scanned reports restart their numbering after the front matter and again at
every tab, so one is not the other plus a constant. This reads the running page number off the foot of each page's
text and trusts it only when a neighbouring page continues the sequence (OCR garbles single numbers; a run of
consecutive ones is not an accident). A page whose number is not confirmed has no label: nothing is guessed.

    labels(text, ranges)         -> {pdf page: printed label}, confirmed labels only
    printed_for(pdf, labels)     -> printed pages for a `pdfPages` value, or None
    pdf_for(printed, labels)     -> PDF pages for a `pages` value, or None (None too when the label is on several pages)
"""
from __future__ import annotations

import re

FOOT_LINES = 5                                   # the last non-empty lines of a page, where a page number stands
_PLAIN = re.compile(r"^\(?\s*(\d{1,4})\s*\)?$")
_PREFIXED = re.compile(r"^([IVX]{1,4}|[A-Z])\s*[-–—]\s*(\d{1,3})$")


def _candidates(page_text: str) -> set[tuple[str, int]]:
    lines = [l.strip() for l in page_text.splitlines() if l.strip()][-FOOT_LINES:]
    out = set()
    for l in lines:
        m = _PLAIN.match(l)
        if m:
            out.add(("", int(m.group(1))))
            continue
        m = _PREFIXED.match(l)
        if m:
            out.add((m.group(1), int(m.group(2))))
    return out


def label_text(prefix: str, n: int) -> str:
    return f"{prefix}-{n}" if prefix else str(n)


def labels(text: str, ranges) -> dict[int, str]:
    """{PDF page: printed label} for the pages whose printed number is confirmed by a neighbour within two pages."""
    return labels_of_pages({r["page"]: text[r["start"]:r["end"]] for r in ranges or ()})


def labels_of_pages(pages: dict[int, str]) -> dict[int, str]:
    """`labels` from {PDF page: its text}."""
    cands = {p: _candidates(t) for p, t in pages.items()}
    got: dict[int, str] = {}
    for p, cs in cands.items():
        ok = [(pre, n) for pre, n in cs
              if any((pre, n + (q - p)) in cands.get(q, ()) for q in (p - 2, p - 1, p + 1, p + 2) if q != p and n + (q - p) > 0)]
        if len(ok) == 1:
            got[p] = label_text(*ok[0])
    return _between(got, sorted(cands))


def _split(label: str) -> tuple[str, int]:
    pre, _, n = label.rpartition("-")
    return pre, int(n)


def _between(got: dict[int, str], pages: list[int]) -> dict[int, str]:
    """A page whose own number is unreadable, between two confirmed pages that count the same way (same prefix, same
    distance from the PDF page), has the number in between. Where the two disagree nothing is filled."""
    out = dict(got)
    known = sorted(got)
    for p in pages:
        if p in got:
            continue
        before = [q for q in known if q < p]
        after = [q for q in known if q > p]
        if not before or not after:
            continue
        (pa, na), (pb, nb) = _split(got[before[-1]]), _split(got[after[0]])
        if pa == pb and before[-1] - na == after[0] - nb and p - (before[-1] - na) > 0:
            out[p] = label_text(pa, p - (before[-1] - na))
    return out


def _ints(spec: str) -> list[int] | None:
    m = re.fullmatch(r"\s*(\d+)\s*(?:[-–]\s*(\d+))?\s*", spec or "")
    return [int(x) for x in m.groups() if x] if m else None


def printed_for(pdf: str, lab: dict[int, str]) -> str | None:
    """The printed pages of a `pdfPages` value ("20", "20-22"); None unless every page has a confirmed label."""
    ps = _ints(pdf)
    if not ps:
        return None
    first, last = ps[0], ps[-1]
    if first not in lab or last not in lab:
        return None
    a, b = lab[first], lab[last]
    if a == b:
        return a
    if a.isdigit() and b.isdigit():
        return f"{a}-{b}"
    return f"{a}, {b}"                           # prefixed labels contain a hyphen already: a comma list


def pdf_for(printed: str, lab: dict[int, str]) -> str | None:
    """The PDF pages of a `pages` value ("1", "I-16", "4-5"); None unless each label is on exactly one page."""
    by: dict[str, list[int]] = {}
    for p, l in lab.items():
        by.setdefault(l, []).append(p)

    def one(l: str) -> int | None:
        hit = by.get(l.strip().replace(" ", ""))
        return hit[0] if hit and len(hit) == 1 else None

    printed = (printed or "").strip()
    whole = one(printed)
    if whole is not None:
        return str(whole)
    parts = [x for x in re.split(r"\s*(?:,|(?<=\d)\s*[-–]\s*(?=\d))\s*", printed) if x] if printed else []
    if len(parts) == 2:
        a, b = one(parts[0]), one(parts[1])
        if a is not None and b is not None:
            return str(a) if a == b else f"{a}-{b}"
    return None
