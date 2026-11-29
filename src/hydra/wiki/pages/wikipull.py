"""wikipull.py — Retrieve on the Documents page: a Wikipedia source's article, fetched only on the person's click and kept
on this machine (`.hydra/cache/wikipedia/<id>.json`), then drawn as the wiki's own markdown (links, italics, bold kept) with
Wikipedia's infobox as a card.

    title_of(url)            -> the article's title for an <lang>.wikipedia.org/wiki/<title> address, else ""
    stored(root, body)       -> {format, title, url, revision, retrieved, text, infobox, wikidata} or None (format 1: plain text only)
    retrieve(root, body, url, get=None) -> the same, fetched now (`get(url) -> dict` is the HTTP call; a test passes a fake)
    convert(page_html, host) -> (markdown, {title, rows: [{label, value}]}) from `action=parse`'s HTML
    html(content, local="")  -> the article, the attribution line, then the card (`local`: Hydra's own card for the same entity)

The converter reads Wikipedia's HTML with the standard library and keeps only what the wiki's markdown can say: headings,
paragraphs, bold, italic, links (made absolute), lists, quotes. Tables other than the infobox, reference marks,
the reference list, navigation boxes, hatnotes and maintenance boxes are dropped. Raw Wikipedia HTML is never shown.

B117, the pictures (cache format 3, adds only). Retrieve also keeps each figure of the article (a thumbnail, a gallery item, the
infobox picture; not an icon under MIN_W px): `images` is a list of {file, key, caption, side, w, role, section, para, at, credit}.
`file` is the Commons name; `key` the kept copy (`/media/<key>`, a 640 px thumbnail in `.hydra/cache/wikipedia/media/`, the archive's
media store layout with its `<key>.credit.json` beside it); `side` right / left / center / "" (a gallery item); `w` the width
Wikipedia draws it at; `role` lead (the infobox picture), figure or gallery. Where it sits: `section` (the heading it is under, ""
for the lead), `para` (how many paragraphs of that section come before it) and `at` (the character offset in `text` of the block it
comes before): `at` is tried first and, when the text no longer has a block there, section + para find the place. A file whose
licence is not free, or that is not on Commons, is not downloaded; `skipped` lists {file, why}.

B127, the citations (cache format 4, adds only). The reference list is kept as `refs`: [{id, text}], one per note of the article's
`<ol class=references>` in reading order (`id`: the note's own id made safe, `text`: the note as markdown, its links absolute).
Each citation marker of the running text stays in `text` as `[^<note id> <label>]` (label "1", "a", "Note 2"): the wiki's own
source-note syntax, so the drawn article links each marker to its note and each note back to the places it was read. A copy older
than format 4 has no markers and no notes, and draws none until it is retrieved again.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from datetime import datetime, timezone
from html import escape as e, unescape
from html.parser import HTMLParser
from pathlib import Path

from hydra import media
from hydra.api import images as aimages, sources as asrc, webtext
from hydra.api.errors import IngestError
from hydra.archive import layout
from hydra.shape import hints
from hydra.wiki.views import articleview

HOST = re.compile(r"^[a-z-]{2,12}\.wikipedia\.org$")
HEAD = re.compile(r"^(={2,6})\s*(.*?)\s*\1$")
VOID = {"br", "img", "link", "meta", "hr", "wbr", "input", "source", "col", "area", "base", "embed", "track"}
DROP_TAGS = {"style", "script", "link", "meta", "img", "figure", "svg", "noscript", "audio", "video", "table", "iframe", "math"}
DROP_CLASS = {"mw-editsection", "reference", "reflist", "references", "refbegin", "mw-references-wrap", "navbox", "navbox-styles",
              "hatnote", "dablink", "rellink", "ambox", "metadata", "sidebar", "thumb", "gallery", "mw-empty-elt", "noprint",
              "geo", "geo-default", "geo-dms", "geo-dec", "toc", "side-box", "portal", "vertical-navbox", "succession-box",
              "authority-control", "shortdescription", "Inline-Template", "Template-Fact", "mw-cite-backlink", "printfooter",
              "catlinks", "navigation-not-searchable", "sistersitebox", "mbox-small", "tmbox", "cmbox", "imbox", "ombox", "mw-jump-link",
              "magnify"}
DROP_ID = {"coordinates", "toc", "siteSub", "contentSub", "catlinks"}
DROP_SECTIONS = {"references", "external links", "further reading", "notes", "footnotes", "notes and references", "citations"}
SKIP_NS = {"file", "special", "category", "talk", "template", "template talk", "help", "portal", "wikipedia", "user", "mediawiki"}
BLOCK = {"p", "div", "ul", "ol", "li", "dl", "dt", "dd", "blockquote", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6",
         "tr", "td", "th", "pre", "center", "details", "summary", "header", "footer", "aside", "main"}
ITALIC = {"i", "em", "cite", "var"}
BOLD = {"b", "strong"}


class Error(Exception):
    """A short line for the person: why Wikipedia could not be read."""


# ---- the address and the kept copy ---------------------------------------------------------------------------------

def _parts(url: str):
    p = urllib.parse.urlsplit(str(url or ""))
    host = (p.hostname or "").lower()
    if p.scheme in ("http", "https") and HOST.match(host) and p.path.startswith("/wiki/"):
        return host, urllib.parse.unquote(p.path[6:]).replace("_", " ").strip()
    return "", ""


def title_of(url: str) -> str:
    return _parts(url)[1]


def _file(root, body: str) -> Path:
    return Path(root) / layout.CACHE_DIR / "wikipedia" / (hashlib.sha1(str(body).encode("utf-8")).hexdigest()[:16] + ".json")


def stored(root, body: str) -> dict | None:
    try:
        got = json.loads(_file(root, body).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get("text") else None


def _get(url: str) -> dict:
    """Through hydra's one fetcher (api.sources: its limits, refusals and User-Agent); its error becomes the person's line."""
    try:
        return asrc.get_json(url)
    except (IngestError, ValueError) as exc:
        raise Error("Could not reach Wikipedia.") from exc


# ---- the HTML as a small tree --------------------------------------------------------------------------------------

class _Node:
    __slots__ = ("tag", "attrs", "kids", "cls")

    def __init__(self, tag: str, attrs: dict):
        self.tag, self.attrs, self.kids = tag, attrs, []
        self.cls = set((attrs.get("class") or "").split())


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        n = _Node(tag, {k: v or "" for k, v in attrs})
        self.stack[-1].kids.append(n)
        if tag not in VOID:
            self.stack.append(n)

    def handle_startendtag(self, tag, attrs):
        n = _Node(tag, {k: v or "" for k, v in attrs})
        self.stack[-1].kids.append(n)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].kids.append(data)


def _tree(page_html: str) -> _Node:
    t = _Tree()
    t.feed(str(page_html or ""))
    t.close()
    return t.root


def _drop(n: _Node) -> bool:
    if n.tag in DROP_TAGS or n.cls & DROP_CLASS or n.attrs.get("id") in DROP_ID:
        return True
    if "mw:File" in (n.attrs.get("typeof") or "") or n.attrs.get("role") in ("navigation", "note"):
        return True
    if re.search(r"display\s*:\s*none", n.attrs.get("style") or ""):
        return True
    return any(c.startswith(("navbox", "ambox", "mbox", "sidebar", "hatnote")) for c in n.cls)


def _walk(n: _Node):
    for k in n.kids:
        if isinstance(k, _Node):
            yield k
            yield from _walk(k)


# ---- inline: text, bold, italic, links -----------------------------------------------------------------------------

def _href(h: str, host: str) -> str:
    h = (h or "").strip()
    if h.startswith("//"):
        h = "https:" + h
    if h.startswith("/wiki/"):
        name = urllib.parse.unquote(h[6:].split("#", 1)[0]).split(":", 1)
        if len(name) == 2 and name[0].replace("_", " ").lower() in SKIP_NS:
            return ""
        h = f"https://{host}{h}"
    elif not re.match(r"https?://[^\s]+$", h):
        return ""                                      # an anchor, an edit or red link, a mail address: the words only
    return h.replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def _mark(inner: str, mark: str) -> str:
    body = inner.strip()
    if not body:
        return inner
    lead, tail = inner[:len(inner) - len(inner.lstrip())], inner[len(inner.rstrip()):]
    return f"{lead}{mark}{body}{mark}{tail}"


def _sid(raw: str) -> str:
    """A note's id as the `[^id label]` syntax can carry it."""
    return re.sub(r"[^A-Za-z0-9_.:-]", "_", urllib.parse.unquote(raw or "").lstrip("#"))


def _marker(n: _Node) -> str:
    """The `[^note label]` mark for a citation marker (<sup class=reference><a href=#cite_note-..>[1]</a></sup>), "" for any other."""
    a = next((x for x in _walk(n) if x.tag == "a" and x.attrs.get("href", "").startswith("#cite_note")), None)
    label = re.sub(r"[\]\[\^\s]+", " ", _plain(a)).strip()[:40] if a is not None else ""
    return f"[^{_sid(a.attrs['href'])} {label}]" if label else ""


def _inline(n, host: str, nl: bool = False, depth=(False, False), cite: bool = True) -> str:
    """Text of a node as markdown. `nl`: line breaks and block children are kept as new lines (an infobox value).
    `cite`: a citation marker of the text stays as a `[^note label]` mark (never in an infobox value, a caption or a note)."""
    if isinstance(n, str):
        return re.sub(r"\s+", " ", n).replace("*", "∗")
    if cite and not nl and n.tag == "sup" and "reference" in n.cls:
        return _marker(n)
    if _drop(n):
        return ""
    bold, ital = depth
    if n.tag == "br":
        return "\n" if nl else " "
    if (n.tag in BOLD or n.tag in ITALIC) and not (n.tag == "cite" and "citation" in n.cls):   # a CS1 citation is set upright
        is_bold = n.tag in BOLD
        inner = "".join(_inline(k, host, nl, (bold or is_bold, ital or not is_bold), cite) for k in n.kids)
        if is_bold:
            return inner if bold else _mark(inner, "**")
        if ital:
            return inner
        return _mark(inner, "_" if bold or "**" in inner else "*")
    inner = "".join(_inline(k, host, nl, depth, cite) for k in n.kids)
    if n.tag == "a":
        url = _href(n.attrs.get("href", ""), host)
        text = inner.strip().replace("[", "(").replace("]", ")").replace("\n", " ")
        if not (url and text):
            return inner
        return inner[:len(inner) - len(inner.lstrip())] + f"[{text}]({url})" + inner[len(inner.rstrip()):]
    if nl and n.tag in BLOCK:
        return f"\n{inner}\n"
    return inner


ZERO = re.compile("[​-‍﻿]")           # Wikipedia's invisible spacers in marriage and list cells


def _lines(n, host: str) -> list[str]:
    """A table cell as markdown lines (a break, a list item or a block each starts a line)."""
    text = ZERO.sub("", _inline(n, host, nl=True))
    return [x for x in (re.sub(r"[ \t]+", " ", l).strip() for l in text.split("\n")) if x]


def _text(n) -> str:
    """A node's words only: no marks, no dropped parts."""
    if isinstance(n, str):
        return n
    if _drop(n):
        return ""
    return " " if n.tag == "br" else "".join(_text(k) for k in n.kids)


def _plain(n, host: str = "") -> str:
    return re.sub(r"\s+", " ", _text(n)).strip()


# ---- figures (B117) -------------------------------------------------------------------------------------------------

MIN_W = 40                                              # narrower than this is an icon, a flag or a sprite
CAPTION = {"thumbcaption", "gallerytext", "infobox-caption"}
SIDES = (("mw-halign-left", "left"), ("tleft", "left"), ("mw-halign-right", "right"), ("tright", "right"),
         ("mw-halign-center", "center"), ("mw-halign-none", "center"), ("tnone", "center"), ("center", "center"))


def _file_name(n: _Node) -> str:
    """The Commons file name of the picture inside `n`: from its File: link, else from its thumbnail address; "" when it is not an image."""
    a = next((x for x in _walk(n) if x.tag == "a" and re.match(r"(\./|/wiki/)(File|Image):", x.attrs.get("href", ""))), None)
    name = urllib.parse.unquote(a.attrs["href"].split(":", 1)[1].split("#", 1)[0]) if a else ""
    if not name:
        img = next(x for x in _walk(n) if x.tag == "img")
        m = re.search(r"/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/]+)", img.attrs.get("src", ""))
        name = urllib.parse.unquote(m.group(1)) if m else ""
    name = name.replace("_", " ").strip()
    return name if name.lower().endswith(hints.IMAGE_TYPES) else ""


def _figure(n: _Node, host: str) -> dict | None:
    """{file, caption, side, w} for the figure `n` (a figure, a thumb box, a gallery item, an infobox picture cell), or None."""
    img = next((x for x in _walk(n) if x.tag == "img"), None)
    if img is None:
        return None
    try:
        w = int(float(img.attrs.get("width") or 0))
    except ValueError:
        w = 0
    name = _file_name(n)
    if not name or (w and w < MIN_W):
        return None
    cap = next((x for x in _walk(n) if x.tag == "figcaption" or x.cls & CAPTION), None)
    caption = re.sub(r"\s+", " ", _inline(cap, host, cite=False)).strip() if cap is not None else ""
    side = next((s for c, s in SIDES if c in n.cls), "right" if n.tag == "figure" or "thumb" in n.cls else "")
    return {"file": name, "caption": caption, "side": side, "w": w}


def _figures(n: _Node, host: str) -> list | None:
    """The figures a block-level node is (a figure, a thumb box or a gallery), or None when it is not one."""
    if n.tag == "ul" and "gallery" in n.cls:
        return [{**f, "role": "gallery", "side": ""} for li in n.kids if isinstance(li, _Node) and li.tag == "li" and (f := _figure(li, host))]
    if n.tag == "figure" or (n.tag == "div" and "thumb" in n.cls):
        f = _figure(n, host)
        return [{**f, "role": "figure"}] if f else []
    return None


def _lead(root: _Node, host: str) -> dict | None:
    """The infobox's picture: the first picture cell of its table, with its caption."""
    table = _infobox_table(root)
    for td in _walk(table) if table is not None else ():
        if td.tag == "td" and (f := _figure(td, host)):
            return {**f, "role": "lead", "side": "", "section": "", "para": 0, "at": 0}
    return None


# ---- blocks ---------------------------------------------------------------------------------------------------------

def _blocks(n: _Node, host: str, out: list, quote: bool = False) -> None:
    """Append (level, text) for headings (level 2..6) and (0, text) for the other blocks, in reading order."""
    run: list = []

    def flush():
        text = re.sub(r" +", " ", "".join(_inline(k, host) for k in run)).strip()
        run.clear()
        if text:
            out.append((0, text))

    for k in n.kids:
        figs = _figures(k, host) if isinstance(k, _Node) and not quote else None
        if figs is not None:
            flush()
            out.extend((-1, f) for f in figs)
            continue
        if isinstance(k, _Node) and _drop(k):
            continue
        if isinstance(k, str) or k.tag not in BLOCK:
            run.append(k)
            continue
        flush()
        if re.fullmatch(r"h[2-6]", k.tag):
            text = _plain(k, host)
            if text:
                out.append((int(k.tag[1]), text))
        elif k.tag in ("ul", "ol"):
            items: list = []
            _items(k, host, items, 0)
            if items:
                out.append((0, "\n".join(items)))
        elif k.tag == "blockquote":
            inner: list = []
            _blocks(k, host, inner, True)
            text = "\n>\n".join("\n".join("> " + l for l in t.split("\n")) for lv, t in inner if t and lv >= 0)
            if text:
                out.append((0, text))
        elif k.tag in ("dt", "dd", "li", "p", "pre", "summary"):
            text = re.sub(r" +", " ", _inline(k, host)).strip()
            if k.tag == "dt" and text:
                text = _mark(text, "**") if "**" not in text else text
            if text:
                out.append((0, text))
        else:
            _blocks(k, host, out)
    flush()


def _items(lst: _Node, host: str, out: list, depth: int) -> None:
    ordered = lst.tag == "ol"
    n = 0
    for li in lst.kids:
        if not isinstance(li, _Node) or li.tag != "li" or _drop(li):
            continue
        own = _Node("li", {})
        own.kids = [k for k in li.kids if not (isinstance(k, _Node) and k.tag in ("ul", "ol"))]
        text = re.sub(r" +", " ", _inline(own, host)).strip()
        n += 1
        if text:
            out.append(f"{n}. {text}" if ordered and depth == 0 else f"- {text}")
        for k in li.kids:
            if isinstance(k, _Node) and k.tag in ("ul", "ol") and not _drop(k):
                _items(k, host, out, depth + 1)


def _markdown(root: _Node, host: str) -> tuple[str, list]:
    """(the article's markdown, its figures each with its place: section, para and at, see the module's note)."""
    flat: list = []
    _blocks(root, host, flat)
    kept, skip = [], 0
    for level, text in flat:
        if level > 0:
            skip = level if text.casefold() in DROP_SECTIONS else (skip if skip and level > skip else 0)
            if skip:
                continue
        elif skip:
            continue
        kept.append((level, text))
    out, figs, pend, section, para, pos = [], [], [], "", 0, 0
    for i, (level, text) in enumerate(kept):
        if level < 0:
            pend.append(text)
            continue
        if level:                                       # a heading with nothing under it goes
            nxt = next(((l, t) for l, t in kept[i + 1:] if l >= 0), (0, ""))
            if not nxt[1] or (nxt[0] and nxt[0] <= level):
                continue
            text = "#" * (level - 1) + " " + text
        figs += [{**f, "section": section, "para": para, "at": pos} for f in pend]
        pend = []
        out.append(text)
        section, para = (kept[i][1], 0) if level else (section, para + 1)
        pos += len(text) + 2
    return "\n\n".join(out).strip(), figs


# ---- the infobox ----------------------------------------------------------------------------------------------------

def _infobox_table(root: _Node):
    return next((n for n in _walk(root) if n.tag == "table" and any(c.startswith("infobox") for c in n.cls)
                 and not n.cls & {"navbox", "sidebar"}), None)


def _infobox(root: _Node, host: str) -> dict:
    """The first infobox table as {title, rows: [{label, value}]}; a value is markdown, its lines joined by a newline."""
    table = _infobox_table(root)
    if table is None:
        return {"title": "", "rows": []}
    title, rows = "", []
    cap = next((n for n in _walk(table) if n.tag == "caption"), None)
    if cap is not None:
        title = _plain(cap, host)
    for tr in (n for n in _walk(table) if n.tag == "tr"):
        ths = [k for k in tr.kids if isinstance(k, _Node) and k.tag == "th" and not _drop(k)]
        tds = [k for k in tr.kids if isinstance(k, _Node) and k.tag == "td" and not _drop(k)]
        if ths and not tds and not title and "infobox-above" in ths[0].cls:
            title = _plain(ths[0], host)
        if not (ths and tds):
            continue
        label, value = _plain(ths[0], host), "\n".join(l for td in tds for l in _lines(td, host))
        if label and value:
            rows.append({"label": label, "value": value})
    return {"title": title, "rows": rows}


def _refs(root: _Node, host: str) -> list:
    """B127: the article's notes, [{id, text}] in reading order: every <li> of an `<ol class=references>`, its back-links left out."""
    out, seen = [], set()
    for ol in (n for n in _walk(root) if n.tag == "ol" and "references" in n.cls):
        for li in ol.kids:
            if not isinstance(li, _Node) or li.tag != "li" or not li.attrs.get("id"):
                continue
            sid, text = _sid(li.attrs["id"]), re.sub(r" +", " ", _inline(li, host, cite=False)).strip()
            text = re.sub(r"^\^\s*", "", text)
            if text and sid not in seen:
                seen.add(sid)
                out.append({"id": sid, "text": text})
    return out


def parse_all(page_html: str, host: str) -> tuple[str, dict, list, list]:
    """(markdown, infobox, figures, notes): parse() and the reference list; the markdown carries the citation markers."""
    root = _tree(page_html)
    text, figs = _markdown(root, host)
    lead = _lead(root, host)
    return text, _infobox(root, host), ([lead] if lead else []) + figs, _refs(root, host)


def parse(page_html: str, host: str) -> tuple[str, dict, list]:
    """(markdown, infobox, figures): the infobox picture first (role lead), then the article's figures in reading order."""
    return parse_all(page_html, host)[:3]


def convert(page_html: str, host: str) -> tuple[str, dict]:
    return parse(page_html, host)[:2]


# ---- the old plain-text form (format 1) ----------------------------------------------------------------------------

def markdown(extract: str) -> str:
    """Wikipedia's plain-text extract (`== Heading ==` lines) as the wiki's markdown; a heading with nothing under it goes."""
    out = []
    for line in str(extract or "").replace("\r\n", "\n").split("\n"):
        h = HEAD.match(line.strip())
        out.append(("#" * (len(h.group(1)) - 1) + " " + h.group(2), len(h.group(1))) if h else (line.rstrip(), 0))
    keep = []
    for i, (text, level) in enumerate(out):
        if level:
            nxt = next(((t, l) for t, l in out[i + 1:] if t.strip()), ("", 0))
            if not nxt[0] or (nxt[1] and nxt[1] <= level):
                continue
        keep.append(text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()


# ---- Retrieve ------------------------------------------------------------------------------------------------------

def _qid(parsed: dict) -> str:
    """The Wikidata item Wikipedia itself gives the article (page property wikibase_item): a dict in format version 2, a list in 1."""
    props = parsed.get("properties") or {}
    if isinstance(props, dict):
        return str(props.get("wikibase_item") or "")
    for p in props:
        if isinstance(p, dict) and p.get("name") == "wikibase_item":
            return str(p.get("value") or p.get("*") or "")
    return ""


MAX_IMAGES = 40                                         # one Retrieve fetches at most this many pictures
WIDTH = 640                                             # the thumbnail's width on Commons


def media_store(root) -> media.FolderStore:
    """Where the kept pictures live: the media store's layout (`<sha256>.<ext>` with `<name>.credit.json` beside it) under the cache."""
    return media.FolderStore(Path(root) / layout.CACHE_DIR / "wikipedia" / "media")


def _bytes(url: str) -> bytes:
    return asrc._get(url)[0]


def _commons(names: list, get) -> dict:
    """{file name: its Commons extmetadata, or None when Commons has no such file}, one request per 40 names."""
    out = {}
    for i in range(0, len(names), 40):
        titles = ["File:" + n for n in names[i:i + 40]]
        got = get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "prop": "imageinfo", "iiprop": "extmetadata", "format": "json", "formatversion": 2, "redirects": 1,
             "titles": "|".join(titles)})) or {}
        q = got.get("query") or {}
        final = {t: t for t in titles}
        for m in (q.get("normalized") or []) + (q.get("redirects") or []):
            final = {k: (m["to"] if v == m["from"] else v) for k, v in final.items()}
        pages = {p.get("title"): p for p in q.get("pages") or [] if isinstance(p, dict)}
        for t in titles:
            info = (pages.get(final[t]) or {}).get("imageinfo") or []
            out[t[5:]] = (info[0].get("extmetadata") or {}) if info and isinstance(info[0], dict) else None
    return out


def _credit(name: str, meta: dict) -> dict:
    """The picture's credit as the media store writes it: {artist, licence, licence_url, commons}."""
    def v(k):
        return " ".join(unescape(re.sub(r"<[^>]*>", " ", str((meta.get(k) or {}).get("value") or ""))).split())
    page = "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(name.replace(" ", "_"), safe="()_,:'")
    c = {"author": v("Artist"), "licence": v("LicenseShortName"), "url": page, "licence_url": v("LicenseUrl")}
    try:
        return aimages.credit_sidecar(c) or {}
    except IngestError:
        return aimages.credit_sidecar({**c, "licence_url": ""}) or {}


def _unfree(meta) -> str:
    """Why a file is not kept (not on Commons, no licence, not free), or ""."""
    if meta is None:
        return "Not on Commons."
    licence = str((meta.get("LicenseShortName") or {}).get("value") or "").strip()
    if not licence:
        return "No licence recorded."
    if str((meta.get("NonFree") or {}).get("value") or "").lower() in ("true", "1") or licence.lower().startswith("fair use"):
        return "Not a free licence."
    return ""


def _kind(data: bytes) -> str:
    for sig, ext in ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG", ".png"), (b"GIF8", ".gif")):
        if data.startswith(sig):
            return ext
    return ".webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def _keep_images(root, figs: list, get, fetch, step=None) -> tuple[list, list]:
    """Download each free picture once and put it in the store; -> (images with their key and credit, [{file, why}] not kept).
    A failure of one picture (or of Commons' answer) skips it; nothing is retried. `step()` is called after each picture is dealt with."""
    names = list(dict.fromkeys(f["file"] for f in figs))
    skipped = [{"file": n, "why": "Over the limit."} for n in names[MAX_IMAGES:]]
    names = names[:MAX_IMAGES]
    try:
        metas = _commons(names, get)
    except (Error, IngestError, ValueError, OSError):
        metas = {n: None for n in names}
    store, kept = media_store(root), {}
    for n in names:
        why = _unfree(metas.get(n))
        if not why:
            try:
                url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(n.replace(" ", "_")) + f"?width={WIDTH}"
                data = fetch(url)
                ext = _kind(data)
                if not ext:
                    why = "Not an image."
                else:
                    credit = _credit(n, metas[n])
                    kept[n] = (store.put(data, name="x" + ext, credit=credit).name, credit)
            except (Error, IngestError, ValueError, OSError):
                why = "Could not download."
        if why:
            skipped.append({"file": n, "why": why})
        if step:
            step()
    return [{**f, "key": kept[f["file"]][0], "credit": kept[f["file"]][1]} for f in figs if f["file"] in kept], skipped


def retrieve(root, body: str, url: str, get=None, fetch=None, progress=None) -> dict:
    """`get(url) -> dict` is the JSON call and `fetch(url) -> bytes` the picture download; a test passes fakes.
    `progress(done, total)` is told the steps (the article, then each picture): total None until the article says how many."""
    host, title = _parts(url)
    if not title:
        raise Error("This source is not a Wikipedia article.")
    tell = progress or (lambda done, total: None)
    tell(0, None)
    get = get or _get
    query = urllib.parse.urlencode({"action": "parse", "format": "json", "formatversion": 2, "redirects": 1, "page": title,
                                    "prop": "text|revid|displaytitle|properties", "disableeditsection": 1})
    got = get(f"https://{host}/w/api.php?{query}") or {}
    if got.get("error") and (got["error"] or {}).get("code") != "missingtitle":
        raise Error("Could not reach Wikipedia.")
    parsed = got.get("parse") or {}
    text, box, figs, refs = parse_all(parsed.get("text") or "", host) if parsed.get("text") else ("", {"title": "", "rows": []}, [], [])
    if not text:
        raise Error("Wikipedia has no article of that name.")
    shown = parsed.get("title") or title
    pics = min(len({f["file"] for f in figs}), MAX_IMAGES)
    count = [1]
    tell(1, 1 + pics)

    def step():
        count[0] += 1
        tell(count[0], 1 + pics)
    images, skipped = _keep_images(root, figs, get, fetch or _bytes, step) if figs else ([], [])
    content = {"format": 4, "title": shown, "url": f"https://{host}/wiki/" + urllib.parse.quote(shown.replace(" ", "_"), safe="()_,:'"),
               "revision": parsed.get("revid") or "", "retrieved": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "text": text,
               "infobox": {"title": box["title"] or shown, "rows": box["rows"]}, "wikidata": _qid(parsed),
               "images": images, "skipped": skipped, "refs": refs}
    f = _file(root, body)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return content


def reclean_kept(root) -> list[str]:
    """One-time: the Wikipedia sources kept by an older version get the cleaned header block and brackets (webtext.reclean_wiki), the
    infobox rows from the article retrieved for the source when there is one. -> the ids of the sources rewritten. Citations are
    found by their quoted words, which the article's text keeps; the entry's id and checksum stay as they were."""
    done, cached = [], {}
    for g in (Path(root) / layout.CACHE_DIR / "wikipedia").glob("*.json"):       # the retrieved articles, by their address
        try:
            c = json.loads(g.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(c, dict) and c.get("url"):
            cached[urllib.parse.unquote(c["url"]).replace(" ", "_").rstrip("/")] = c
    for r in asrc.source_entries(Path(root)):
        props = r.get("properties") or {}
        url = (props.get("sourceUrl") or [""])[0]
        if not title_of(url):
            continue
        f = Path(root) / asrc.SOURCE_FILES / r["collection"] / (props.get("fileName") or [""])[0]
        if not f.is_file():
            continue
        got = cached.get(urllib.parse.unquote(url).replace(" ", "_").rstrip("/"))
        rows = [(x["label"], re.sub(r";\s*\(", " (", "; ".join(v for v in (_flat(l) for l in str(x["value"]).split("\n")) if v)))
                for x in ((got or {}).get("infobox") or {}).get("rows") or [] if x.get("label") and x.get("value")]
        old = f.read_text(encoding="utf-8")
        new = webtext.reclean_wiki(old, rows)
        if new != old:
            f.write_text(new, encoding="utf-8")
            done.append(r["id"])
    return done


# ---- drawing --------------------------------------------------------------------------------------------------------

def _value(text: str) -> str:
    lines: list[str] = []
    for l in (ZERO.sub("", x).strip() for x in str(text).split("\n")):
        if lines and l[:1] in ",;":                   # a mark Wikipedia puts after a break belongs to the line before it
            lines[-1] += l
        elif l:
            lines.append(l)
    return "<br>".join(articleview.inline(l) for l in lines)


def _flat(md: str) -> str:
    """A caption's words, without its marks and link addresses."""
    return re.sub(r"\s+", " ", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md or "").replace("*", "")).strip()


def _credit_line(im: dict) -> str:
    c = im.get("credit") or {}
    return " · ".join(x for x in (c.get("artist"), c.get("licence")) if x)


def _img(im: dict) -> str:
    return (f"<img src='/media/{e(im['key'], quote=True)}' alt='{e(_flat(im.get('caption')) or im['file'], quote=True)}' "
            f"title='{e(_credit_line(im), quote=True)}' loading=lazy>")


def _figure_html(im: dict) -> str:
    cap = f"<figcaption>{articleview.inline(im['caption'])}</figcaption>" if im.get("caption") else ""
    w = f" style='width:{max(120, min(int(im.get('w') or 220), 360))}px'" if im.get("w") else ""
    return f"<figure class='wp-fig wp-{e(im.get('side') or 'g')}'{w}>{_img(im)}{cap}</figure>"


def _place(text: str, im: dict) -> int | None:
    """The offset of the block `im` comes before: its `at` while the text still has a block starting there, else the
    `para`-th paragraph under its `section`; None when neither is there."""
    at = im.get("at")
    if isinstance(at, int) and 0 <= at < len(text) and (at == 0 or text[at - 2:at] == "\n\n"):
        return at
    blocks, pos = [], 0
    for part in text.split("\n\n"):
        blocks.append((pos, part))
        pos += len(part) + 2
    sec = im.get("section") or ""
    i = next((k + 1 for k, (_, b) in enumerate(blocks) if re.fullmatch(r"#{1,5} " + re.escape(sec), b)), None) if sec else 0
    n = 0
    for k in range(i, len(blocks)) if i is not None else ():
        if re.match(r"#{1,5} ", blocks[k][1]) or n == (im.get("para") or 0):
            return blocks[k][0]
        n += 1
    return None


def _article(content: dict, marks: dict | None = None) -> str:
    """The article's markdown drawn, each kept picture (not the lead) before the block it sat before on Wikipedia.
    Each citation marker becomes a superscript link to its note; `marks` collects {note id: [label, ...]}, one label per place it is read."""
    text = content["text"]
    known = {r["id"] for r in content.get("refs") or ()}
    marks = {} if marks is None else marks

    def note(sid: str, label: str) -> str:
        if sid not in known:
            return ""
        marks.setdefault(sid, []).append(label)
        return (f"<sup class='fn wp-ref'><a id='wpr-{e(sid, quote=True)}-{len(marks[sid])}' href='#wpn-{e(sid, quote=True)}' "
                f"title='Reference'>[{e(label)}]</a></sup>")
    at: dict = {}
    for im in content.get("images") or ():
        if im.get("key") and im.get("role") != "lead" and (p := _place(text, im)) is not None:
            at.setdefault(p, []).append(im)
    out, last = [], 0
    for p in sorted(at) + [len(text)]:
        seg = text[last:p].strip("\n")
        if seg:
            out.append(articleview.markdown(seg, note))
        figs = at.get(p) or []
        out += [_figure_html(f) for f in figs if f.get("role") != "gallery"]
        gal = [_figure_html(f) for f in figs if f.get("role") == "gallery"]
        out += [f"<div class=wp-gal>{''.join(gal)}</div>"] if gal else []
        last = p
    return "".join(out)


def _references(content: dict, marks: dict) -> str:
    """The "References" section: each kept note with its label (the first marker's, else its number) and its back-link(s),
    one per place the text read it (a "^" for one, "a b c" for several). "" when the copy has no notes."""
    lis = []
    for k, r in enumerate((r for r in content.get("refs") or () if r.get("text")), 1):
        sid, got = e(r["id"], quote=True), marks.get(r["id"]) or []
        back = "".join(f"<a href='#wpr-{sid}-{i}' aria-label='Back to the text'>{'^' if len(got) == 1 else chr(96 + i) if i < 27 else i}</a>"
                       for i in range(1, len(got) + 1))
        lis.append(f"<li id='wpn-{sid}'><span class=wp-lab>{e(got[0] if got else str(k))}</span>"
                   f"{f'<span class=wp-bk>{back}</span>' if back else ''}<span class=wp-tx>{articleview.inline(r['text'])}</span></li>")
    return f"<h3 id=wp-references>References</h3><ol class=wp-refs>{''.join(lis)}</ol>" if lis else ""


def _pictures(content: dict) -> str:
    """The card's Wikipedia face, top: the lead picture and a strip of the article's other pictures."""
    ims = [i for i in content.get("images") or () if i.get("key")]
    lead = next((i for i in ims if i.get("role") == "lead"), None)
    rest = [i for i in ims if i is not lead][:8]
    return ((f"<figure class=wp-lead>{_img(lead)}</figure>" if lead else "")
            + (f"<div class=wp-strip>{''.join(_img(i) for i in rest)}</div>" if rest else ""))


def _card(content: dict, local: str, cfg: str = "") -> str:
    box = content.get("infobox") or {}
    if not box.get("rows"):
        return ""
    rows = "".join(f"<dt>{e(r['label'])}</dt><dd>{_value(r['value'])}</dd>" for r in box["rows"])
    return (f"<div class=wpc data-w=wiki>"
            f"<section class='src-card wpc-wiki'><h3 class=wpc-t>{e(box.get('title') or content.get('title') or '')}{cfg}</h3>{_pictures(content)}<dl class=sc-rows>{rows}</dl></section>"
            + (f"<section class='src-card wpc-local'>{local}</section>" if local else "") + "</div>")


def html(content: dict | None, local: str = "", cfg: str = "") -> str:
    if not content:
        return ""
    day = ""
    try:
        d = datetime.strptime(content.get("retrieved") or "", "%Y-%m-%d")
        day = f"{d.day} {d.strftime('%b %Y')}"
    except ValueError:
        pass
    note = ", ".join(x for x in ("Wikipedia", f"revision {content['revision']}" if content.get("revision") else "", day) if x)
    marks: dict = {}
    article = _article(content, marks)
    return (f"<div class='dc-wp art-text'>{article}{_references(content, marks)}</div>"
            f"<p class=dc-attr><a href='{e(content.get('url') or '', quote=True)}' rel=noreferrer>{e(note)}</a> · CC BY-SA 4.0</p>"
            + (_card(content, local, cfg) if content.get("format", 1) >= 2 else ""))
