"""Split a Markdown page into heading segments, and rewrite one segment without touching the rest.

A segment runs from a heading line to just before the next heading of any level (text before the
first heading is the page's "(intro)"). Headings inside code fences are not headings. Segments are
named `<page>#<slug>`; a repeated slug gets -2, -3...
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
SNIPPET = re.compile(r"--8<--\s+\"([^\"]+)\"")


@dataclass
class Segment:
    id: str
    page: str
    title: str
    level: int
    start: int          # first line (0-based, inclusive)
    end: int            # last line (exclusive)
    text: str
    hash: str

    @property
    def snippets(self) -> list[str]:
        return SNIPPET.findall(self.text)


def digest(text: str) -> str:
    return hashlib.sha1(text.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()[:12]


def slug(title: str) -> str:
    s = re.sub(r"[`*_]", "", title).lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    return re.sub(r"[\s_]+", "-", s).strip("-") or "section"


def read_lines(path: Path) -> list[str]:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read().splitlines(keepends=True)


def split(page: str, lines: list[str]) -> list[Segment]:
    marks, fence = [], None            # (line index, level, title)
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        m = FENCE.match(body)
        if m:
            if fence is None:
                fence = m.group(1)
            elif body.strip().startswith(fence[0] * len(fence)) and not body.strip().strip(fence[0]):
                fence = None
            continue
        if fence is None and (h := HEADING.match(body)):
            marks.append((i, len(h.group(1)), h.group(2)))
    out, seen = [], {}
    bounds = [(0, 0, "(intro)")] if not marks or marks[0][0] > 0 else []
    bounds += marks
    for n, (start, level, title) in enumerate(bounds):
        end = bounds[n + 1][0] if n + 1 < len(bounds) else len(lines)
        base = "intro" if title == "(intro)" and level == 0 else slug(title)
        seen[base] = seen.get(base, 0) + 1
        sid = f"{page}#{base}" + (f"-{seen[base]}" if seen[base] > 1 else "")
        text = "".join(lines[start:end])
        if level == 0 and not text.strip():
            continue
        out.append(Segment(sid, page, title, level, start, end, text, digest(text)))
    return out


def replace(path: Path, page: str, seg_id: str, expect_hash: str, new_text: str) -> list[Segment]:
    """Rewrite one segment (only if it still has `expect_hash`), keeping the file's line endings."""
    lines = read_lines(path)
    segs = split(page, lines)
    seg = next((s for s in segs if s.id == seg_id), None)
    if seg is None:
        raise KeyError("That section no longer exists; reload the page.")
    if seg.hash != expect_hash:
        raise ValueError("This section changed on disk since you opened it; reload to see the new text.")
    crlf = any(l.endswith("\r\n") for l in lines)
    text = new_text.replace("\r\n", "\n").rstrip("\n") + "\n"
    if seg.end < len(lines):
        text += "\n"                      # the blank line before the next heading
    if crlf:
        text = text.replace("\n", "\r\n")
    new = lines[: seg.start] + [text] + lines[seg.end:]
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write("".join(new))
    tmp.replace(path)
    return split(page, read_lines(path))
