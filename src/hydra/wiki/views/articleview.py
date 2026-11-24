"""articleview.py — D11: an entry's article sections as the page shows them.

`markdown` turns the small safe subset (paragraphs, emphasis, links, lists, `[^source p.23]` notes) into HTML;
everything else is escaped, and no raw HTML passes. `render` gives the sections (between the lead and the data)
and the footnotes that go under References, numbered after the page's own citations."""
from __future__ import annotations

import re
from html import escape as e

from hydra.records import articles
from hydra.wiki.pages import sourcebrowser as sb
from hydra.wiki.look import assets

NOTE = re.compile(r"\[\^([A-Za-z0-9_.:-]+)(?:[ \t]+([^\]\n]{1,60}))?\]")
LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
EM = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])|(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])")
LIST = re.compile(r"^(?:[-*]|\d+[.)])[ \t]+")
SLUG = re.compile(r"[^a-z0-9]+")


def _inline(text: str, note) -> str:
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
        mark = note(m.group(1), (m.group(2) or "").strip())
        return pre + mark + _inline(text[m.end():], note)
    if kind == "link":
        return f"{pre}<a href='{e(m.group(2), quote=True)}' rel=noreferrer>{e(m.group(1))}</a>" + _inline(text[m.end():], note)
    tag = "strong" if kind == "bold" else "em"
    inner = _inline(m.group(1) if kind == "bold" else (m.group(1) or m.group(2)), note)
    return f"{pre}<{tag}>{inner}</{tag}>" + _inline(text[m.end():], note)


def markdown(text: str, note=lambda sid, at: "") -> str:
    """`note(source id, place)` -> the HTML mark for a footnote."""
    out = []
    for block in re.split(r"\n\s*\n", str(text or "").replace("\r\n", "\n").strip()):
        lines = [l.rstrip() for l in block.split("\n") if l.strip()]
        if not lines:
            continue
        if all(LIST.match(l) for l in lines):
            tag = "ol" if re.match(r"\d", lines[0]) else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(LIST.sub('', l, 1), note)}</li>" for l in lines) + f"</{tag}>")
        else:
            out.append("<p>" + _inline(" ".join(l.strip() for l in lines), note) + "</p>")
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
