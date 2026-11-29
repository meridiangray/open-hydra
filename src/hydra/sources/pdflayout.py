"""sources/pdflayout.py — a PDF's text layer with its line sizes, for the PDF adapter's headings.

    line_sizes(path)             [{page, text, size}] the lines of each page as the layer draws them, with the font size
    locate(text, ranges, lines)  [{start, end, size}] those lines found in the kept text (hydra.api.files' text of the
                                 same file), in order, within each page's range; a line not found is left out
"""
from __future__ import annotations

import math
from pathlib import Path

_GAP = 2.0                                   # chunks whose baselines are this close (points) are one line


def line_sizes(path: Path) -> list[dict]:
    from pypdf import PdfReader
    out = []
    for n, page in enumerate(PdfReader(str(path)).pages, 1):
        chunks: list[tuple[float, float, str]] = []

        def visit(text, cm, tm, font_dict, font_size):
            if not text or not text.strip():
                return
            size = abs(font_size * math.hypot(tm[2], tm[3]) * math.hypot(cm[2], cm[3]))
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            for k, part in enumerate(text.split("\n")):
                if part.strip():
                    chunks.append((y - k * 1000.0, size, part))

        try:
            page.extract_text(visitor_text=visit)
        except Exception:                                  # a page the layer cannot draw has no sizes
            continue
        line: list[tuple[float, float, str]] = []
        for c in chunks:
            if line and abs(c[0] - line[-1][0]) > _GAP:
                out.append(_line(n, line))
                line = []
            line.append(c)
        if line:
            out.append(_line(n, line))
    return out


def _line(page: int, chunks: list[tuple[float, float, str]]) -> dict:
    text = "".join(c[2] for c in chunks)
    weight: dict[float, int] = {}
    for _, size, part in chunks:                           # the line's size: the one most of its characters have
        weight[round(size, 1)] = weight.get(round(size, 1), 0) + len(part)
    return {"page": page, "text": text, "size": max(weight, key=weight.get)}


def _squeeze(s: str) -> tuple[str, list[int]]:
    """`s` without white space, and the index in `s` of each remaining character."""
    keep = [i for i, ch in enumerate(s) if not ch.isspace()]
    return "".join(s[i] for i in keep), keep


def locate(text: str, ranges: list[dict], lines: list[dict]) -> list[dict]:
    by_page = {r["page"]: r for r in ranges}
    out = []
    for page, r in by_page.items():
        flat, where = _squeeze(text[r["start"]:r["end"]])
        at = 0
        for x in lines:
            if x["page"] != page:
                continue
            want, _ = _squeeze(x["text"])
            if not want:
                continue
            i = flat.find(want, at)
            if i < 0:
                continue
            at = i + len(want)
            out.append({"start": r["start"] + where[i], "end": r["start"] + where[at - 1] + 1, "size": x["size"]})
    return out
