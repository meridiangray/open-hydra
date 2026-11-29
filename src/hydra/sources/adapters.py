"""sources/adapters.py — spans for a kept text, by rules (no model), from the text alone.

    plain(text)       paragraphs and `#` headings
    wikitext(text)    what hydra keeps of a Wikipedia article: its infobox lines as `kv`, then `plain`, and `* ` lists
    pdf(text, ranges, lines=None)
                      pages, running headers and footers as `furniture`, `redacted` marks, paragraphs, and (when
                      `lines` gives the layer's line sizes) headings by line height

The HTML adapter lives with the page reader (`hydra.api.webtext.html_structure`): it reads the markup, which the kept
text no longer has. Each function returns spans over `text` that pass `structure.problems`.
"""
from __future__ import annotations

import re
from collections import Counter

from hydra.sources.structure import nest, span

VERSION = {"plain": 1, "wikitext": 1, "pdf": 1, "html": 1}
_LINE = re.compile(r"[^\n]*")
_HEADING = re.compile(r"(#{1,6}) +(\S.*?)\s*$")
_FIELD = re.compile(r"([^:\n]{1,60}?): (\S.*)$")
_REDACTED = re.compile(r"\[REDACTED\]", re.I)


def _lines(text: str, start: int = 0, end: int | None = None):
    """(line start, line end) of each line of text[start:end], trailing spaces left out."""
    end = len(text) if end is None else end
    i = start
    while i <= end:
        j = text.find("\n", i, end)
        j = end if j < 0 else j
        yield i, i + len(text[i:j].rstrip())
        i = j + 1


def _paragraphs(text: str, lo: int, hi: int, skip=(), split=None) -> list[dict]:
    """Paragraph and heading spans for text[lo:hi]: runs of lines between blank lines, a `#` line a heading of its
    own. `skip`: ranges to leave out (page furniture); `split(prev, line)`: True where a new paragraph starts."""
    out, run = [], None

    def close():
        nonlocal run
        if run:
            out.append(span("paragraph", run[0], run[1]))
        run = None

    for a, b in _lines(text, lo, hi):
        if a == b or any(s <= a and b <= e for s, e in skip):
            close()
            continue
        m = _HEADING.match(text, a, b)
        if m:
            close()
            out.append(span("heading", m.start(2), m.end(2), level=len(m.group(1))))
        elif run and split and split(text[run[2]:run[1]], text[a:b]):
            close()
            run = [a, b, a]
        elif run:
            run[1], run[2] = b, a
        else:
            run = [a, b, a]
    close()
    return out


def plain(text: str) -> list[dict]:
    """Paragraphs and simple headings (`# Title` lines) only."""
    return nest(_paragraphs(text, 0, len(text)), len(text))


def wikitext(text: str) -> list[dict]:
    """A kept Wikipedia article: the infobox block at the top (an `Infobox` line, then consecutive `Label: value` lines) as `kv`, `key` and
    `value` spans, then headings and paragraphs, and runs of `* ` lines as a list of items."""
    spans, at = [], 0
    head = text.split("\n", 1)[0]
    block, top = [], len(head) + 1 if head == "Infobox" else 0        # the block's own first line names it
    for a, b in _lines(text, top, len(text)):
        m = _FIELD.match(text, a, b)
        if not m or a == b:
            break
        block.append((a, b, m))
        at = b + 1
    if len(block) >= 2:
        for a, b, m in block:
            spans += [span("kv", a, b), span("key", m.start(1), m.end(1)), span("value", m.start(2), m.end(2))]
    else:
        at = top
    spans += [s for s in _paragraphs(text, at, len(text)) if not _bullet(text, s)]
    run = []
    for a, b in _lines(text, at, len(text)):
        if text.startswith("* ", a) and b > a + 2:
            run.append((a, b))
        elif run:
            spans += _list(run)
            run = []
    if run:
        spans += _list(run)
    return nest(spans, len(text))


def _bullet(text: str, s: dict) -> bool:
    return s["kind"] == "paragraph" and text.startswith("* ", s["start"])


def _list(run: list[tuple[int, int]]) -> list[dict]:
    return [span("list", run[0][0], run[-1][1], ordered=False)] + [span("item", a + 2, b) for a, b in run]


# ---- PDF -----------------------------------------------------------------------------------------------------------

_DIGITS = re.compile(r"\d+")


def _key(line: str) -> str:
    """A line's likeness key: letters and a mark for digits, so spacing noise (OCR) and page numbers do not matter."""
    return re.sub(r"[^a-z#]", "", _DIGITS.sub("#", line.lower()))


def _page_ranges(text: str, ranges: list[dict] | None) -> list[dict]:
    if ranges:
        return ranges
    out, pos = [], 0                                    # a text with form feeds between its pages (pdftotext)
    for n, chunk in enumerate(text.split("\f"), 1):
        if chunk.strip():
            out.append({"page": n, "start": pos, "end": pos + len(chunk)})
        pos += len(chunk) + 1
    return out if len(out) > 1 or "\f" in text else []


def furniture(text: str, ranges: list[dict], edge: int = 3) -> list[tuple[int, int]]:
    """Ranges of the lines that repeat at the same place on many pages: among the first or last `edge` lines of a
    page, the same text (digits aside) on at least three pages and a third of them."""
    seen: dict[tuple, list[tuple[int, int]]] = {}
    for r in ranges:
        lines = [(a, b) for a, b in _lines(text, r["start"], r["end"]) if b > a]
        for i, (a, b) in enumerate(lines[:edge]):
            seen.setdefault(("top", i, _key(text[a:b])), []).append((a, b))
        for i, (a, b) in enumerate(reversed(lines[edge:])):
            if i < edge:
                seen.setdefault(("bottom", i, _key(text[a:b])), []).append((a, b))
    need = max(3, len(ranges) // 3)
    out = []
    for (_, _, key), hits in seen.items():
        if len(hits) >= need and key and key != "redacted":
            out += hits
    return sorted(set(out))


def _short_end(prev: str, line: str) -> bool:
    """A paragraph break in running PDF text: the line before ended a sentence short of the margin."""
    return bool(re.search(r"[.!?:][\"')\]]*$", prev)) and len(prev) < 45 and line[:1].isupper()


def pdf(text: str, ranges: list[dict] | None = None, lines: list[dict] | None = None) -> list[dict]:
    """Spans for a PDF's kept text: `page` per page range, `furniture` (see `furniture`), `redacted` for each
    `[REDACTED]`, paragraphs between them, and headings from `lines` ([{start, end}, size]: the layer's lines, found
    in the text, with their font size) whose size is well over the page's body size."""
    ranges = _page_ranges(text, ranges)
    spans = [span("page", r["start"], r["end"], page=r["page"]) for r in ranges if r["end"] > r["start"]]
    foot = furniture(text, ranges) if len(ranges) >= 3 else []
    spans += [span("furniture", a, b) for a, b in foot]
    spans += [span("redacted", m.start(), m.end()) for m in _REDACTED.finditer(text)]
    head = _headings(text, lines or [])
    spans += [span("heading", a, b, level=lv) for a, b, lv in head]
    skip = list(foot) + [(a, b) for a, b, _ in head]
    for r in ranges or [{"start": 0, "end": len(text)}]:
        spans += _paragraphs(text, r["start"], r["end"], skip, _short_end)
    return nest(spans, len(text))


def _headings(text: str, lines: list[dict]) -> list[tuple[int, int, int]]:
    """[(start, end, level)]: lines whose size is at least 15 % over the body size (the commonest, by characters);
    the sizes found, largest first, are levels 1, 2, ..."""
    if not lines:
        return []
    weight = Counter()
    for x in lines:
        weight[round(x["size"], 1)] += x["end"] - x["start"]
    body = weight.most_common(1)[0][0]
    words = [x for x in lines if body * 1.15 <= x["size"] <= body * 2.5 and _wordy(text[x["start"]:x["end"]])]
    big = sorted({round(x["size"], 1) for x in words}, reverse=True)
    return [(x["start"], x["end"], min(big.index(round(x["size"], 1)) + 1, 6)) for x in words]


def _wordy(line: str) -> bool:
    """Fit to be a heading: short, starts with a letter or digit, mostly letters (a scan's noise is not)."""
    line = line.strip()
    letters = sum(ch.isalpha() for ch in line)
    return 4 <= len(line) <= 120 and (line[:1].isupper() or line[:1].isdigit()) and line[-1] not in ".,;" and letters >= 0.7 * len(line.replace(" ", "")) and letters >= 4
