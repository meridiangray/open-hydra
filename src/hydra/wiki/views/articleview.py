"""articleview.py — D11: an entry's article sections as the page shows them.

`markdown` turns the small safe subset (paragraphs, emphasis, links, lists, `[^source p.23]` notes, and Proofread Reformat's
headings, quotes, tables and `[^n]` footnotes) into HTML;
everything else is escaped, and no raw HTML passes. `render` gives the sections (between the lead and the data)
and the footnotes that go under References, numbered after the page's own citations."""
from __future__ import annotations

import re
import zlib
from html import escape as e

from hydra.records import articles
from hydra.wiki.pages import sourcebrowser as sb
from hydra.wiki.look import assets

NOTE = re.compile(r"\[\^([A-Za-z0-9_.:-]+)(?:[ \t]+([^\]\n]{1,60}))?\]")
LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
EM = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])|(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])")
LIST = re.compile(r"^(?:[-*]|\d+[.)])[ \t]+")
HEAD = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
TABLE_SEP = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
FNDEF = re.compile(r"^\[\^([^\]\s]+)\]:[ \t]*(.*)$")
SLUG = re.compile(r"[^a-z0-9]+")


class _Fns:
    """The block's own `[^n]` footnotes: the definitions (`[^n]: text`), and the numbers in the order the marks are read."""

    def __init__(self, text: str):
        self.defs: dict[str, str] = {}
        self.order: dict[str, int] = {}
        self.uid = f"{zlib.crc32(text.encode()):x}"

    def mark(self, key: str) -> str:
        first = key not in self.order
        n = self.order.setdefault(key, len(self.order) + 1)
        return f"<sup class=fn><a{f' id=fnr-{self.uid}-{n}' if first else ''} href='#fn-{self.uid}-{n}'>[{n}]</a></sup>"


def _inline(text: str, note, fns: _Fns | None = None) -> str:
    best = None
    for kind, rx in (("note", NOTE), ("link", LINK), ("bold", BOLD), ("em", EM)):
        m = rx.search(text)
        if m and (best is None or m.start() < best[1].start()):
            best = (kind, m)
    if not best:
        return e(text)
    kind, m = best
    pre = e(text[:m.start()])
    if kind == "note":                                   # numbered in reading order: before what follows is read
        key = m.group(1)
        mark = fns.mark(key) if fns and key in fns.defs and not m.group(2) else note(key, (m.group(2) or "").strip())
        return pre + mark + _inline(text[m.end():], note, fns)
    if kind == "link":
        return f"{pre}<a href='{e(m.group(2), quote=True)}' rel=noreferrer>{_inline(m.group(1), note, fns)}</a>" + _inline(text[m.end():], note, fns)
    tag = "strong" if kind == "bold" else "em"
    inner = _inline(m.group(1) if kind == "bold" else (m.group(1) or m.group(2)), note, fns)
    return f"{pre}<{tag}>{inner}</{tag}>" + _inline(text[m.end():], note, fns)


def inline(text: str) -> str:
    """One line of markdown as HTML (links, bold, italic), with no block around it."""
    return _inline(str(text or ""), lambda key, at: "")


def _cells(line: str) -> list[str]:
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def _starts_block(lines: list[str], i: int) -> bool:
    l = lines[i]
    return bool(HEAD.match(l) or l.startswith(">") or (i + 1 < len(lines) and "|" in l and TABLE_SEP.match(lines[i + 1])))


def _flow(text: str, note, fns: _Fns, base: int) -> str:
    """Blank-line separated text as HTML blocks."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [l.rstrip() for l in block.split("\n") if l.strip()]
        if lines:
            out.append(_blocks(lines, note, fns, base))
    return "".join(out)


def _blocks(lines: list[str], note, fns: _Fns, base: int) -> str:
    out, i, n = [], 0, len(lines)
    while i < n:
        l = lines[i]
        h = HEAD.match(l)
        if h:                                            # `#` sits under the page's own heading level, never above it
            lv = min(6, base + len(h.group(1)) - 1)
            out.append(f"<h{lv}>{_inline(h.group(2), note, fns)}</h{lv}>")
            i += 1
        elif l.startswith(">"):
            j = i
            while j < n and lines[j].startswith(">"):
                j += 1
            out.append("<blockquote>" + _flow("\n".join(re.sub(r"^>[ \t]?", "", x) for x in lines[i:j]), note, fns, base) + "</blockquote>")
            i = j
        elif i + 1 < n and "|" in l and TABLE_SEP.match(lines[i + 1]):
            j = i + 2
            while j < n and "|" in lines[j]:
                j += 1
            head = "".join(f"<th>{_inline(c, note, fns)}</th>" for c in _cells(l))
            rows = "".join("<tr>" + "".join(f"<td>{_inline(c, note, fns)}</td>" for c in _cells(r)) + "</tr>" for r in lines[i + 2:j])
            out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>")
            i = j
        elif LIST.match(l):
            j = i
            while j < n and LIST.match(lines[j]):
                j += 1
            tag = "ol" if re.match(r"\d", l) else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(LIST.sub('', x, 1), note, fns)}</li>" for x in lines[i:j]) + f"</{tag}>")
            i = j
        else:
            j = i + 1
            while j < n and not _starts_block(lines, j):
                j += 1
            out.append("<p>" + _inline(" ".join(x.strip() for x in lines[i:j]), note, fns) + "</p>")
            i = j
    return "".join(out)


def markdown(text: str, note=lambda sid, at: "", base: int = 3) -> str:
    """`note(source id, place)` -> the HTML mark for a source note. Reformat's structure: `#` headings (from level `base`),
    `>` quotes, `| a | b |` tables with a header row, `[^n]` footnote marks with their `[^n]: text` lines (listed at the end).
    Every inline feature works inside all of them."""
    text = str(text or "").replace("\r\n", "\n").strip()
    fns = _Fns(text)
    keep = []
    for l in text.split("\n"):
        d = FNDEF.match(l)
        if d:
            fns.defs[d.group(1)] = d.group(2).strip()
        else:
            keep.append(l)
    out = [_flow("\n".join(keep), note, fns, base)]
    keys = sorted(fns.order, key=fns.order.get) + [k for k in fns.defs if k not in fns.order]
    if keys:
        items = "".join(f"<li id='fn-{fns.uid}-{i}' value={i}>{_inline(fns.defs[k], note, fns)} <a class=fnback href='#fnr-{fns.uid}-{i}' aria-label='Back to the text'>&#8617;</a></li>"
                        for i, k in enumerate(keys, 1) if k in fns.defs)
        out.append(f"<ol class=md-notes>{items}</ol>")
    return "".join(out)


class Notes:
    """The page's article footnotes: one number per (source, place), after the page's own citations."""

    def __init__(self, wiki, L, p):
        self.wiki, self.L = wiki, L
        self.first = max([ci["n"] for ci in p.get("citations") or []] or [0]) + 1
        self.items: list[str] = []
        self.seen: dict[tuple, int] = {}

    def mark(self, sid: str, at: str) -> str:
        key = (sid, at)
        n = self.seen.get(key)
        if n is None:
            n = self.seen[key] = self.first + len(self.items)
            self.items.append(self._cite(sid, at))
        return f"<sup class=fn><a href='#cite-{n}'>[{n}]</a></sup>"

    def _cite(self, sid: str, at: str) -> str:
        sid = sid if sid in self.wiki.pages else (self.wiki.body_of_record(sid) or sid)     # a page body, or a record id (doc-...)
        page = self.wiki.pages.get(sid)
        if page and sb.is_source(page):
            return f"<span class=rc>{sb.cite_html(self.wiki, self.L, {**sb.fields(self.wiki, sid), 'body': sid}, at)}</span>"
        return f"<span class=rc><span class=rec>{e(sid)}{e(', ' + at if at else '')}</span></span>"

    def html(self, has_refs: bool) -> str:
        if not self.items:
            return ""
        lis = "".join(f"<li id='cite-{self.first + i}' value={self.first + i}>{h}</li>" for i, h in enumerate(self.items))
        return ("" if has_refs else "<h2 id=references>References</h2>") + f"<ol class='refs art-refs' start={self.first}>{lis}</ol>"


def _slug(text: str) -> str:
    return SLUG.sub("-", text.lower()).strip("-") or "section"


def licence_line(s: dict) -> str:
    if not s.get("from"):
        return ""
    src, lic = articles.source_of(s["from"]), s.get("licence") or articles.LICENCE
    if src:
        what = (f"<a href='{e(src['url'], quote=True)}' rel=noreferrer>Wikipedia, &ldquo;{e(src['title'])},&rdquo; "
                f"revision {e(src['rev'])}</a>")
    else:
        what = e(s["from"])
    verb = "Adapted from" if s.get("forked") else "From"
    return f"<p class=art-lic>{verb} {what}. Licence: {e(lic)}.</p>"


def render(wiki, L, p, notes: Notes) -> str:
    """The article sections, or "" when there are none and the reader cannot add one."""
    body = p["body"]
    root = wiki.root
    sections = articles.load(root, body)
    editable = bool(getattr(wiki, "writable", False)) and not L.static
    if not sections and not editable:
        return ""
    parts = []
    for i, s in enumerate(sections):
        imported = articles.is_imported(s)
        head = f"<h2 id='{e(_slug(s['heading']))}'>{e(s['heading'])}</h2>" if s["heading"] else ""
        tools = ""
        if editable:
            tools = ("<div class='art-tools m-only'>"
                     "<button type=button data-a=edit>Edit</button>"
                     + (f"<button type=button data-a=up{' disabled' if i == 0 else ''} aria-label='Move up'>Up</button>"
                        f"<button type=button data-a=down{' disabled' if i == len(sections) - 1 else ''} aria-label='Move down'>Down</button>")
                     + "<button type=button data-a=delete>Delete</button></div>"
                     f"<textarea hidden class=art-raw>{e(s['text'])}</textarea>")
        parts.append(f"<section class='art{' imported' if imported else ''}' data-id='{e(s['id'])}' data-heading='{e(s['heading'], quote=True)}'>"
                     f"{head}<div class=art-text>{markdown(s['text'], notes.mark)}</div>{licence_line(s)}{tools}</section>")
    add = ""
    if editable:
        add = "<div class='art-add m-only'><button type=button data-a=add>Add section</button></div>"
    script = f"{assets.tag('articles.js')}" if editable else ""
    return f"<div class=articles data-body='{e(body)}'>{''.join(parts)}{add}</div>{script}"
