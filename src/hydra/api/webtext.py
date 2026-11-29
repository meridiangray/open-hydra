"""webtext.py — a web page's text with its structure, for `fetch_source`.

`html_text(raw, host)` gives the page's text as paragraphs separated by blank lines, its headings as Markdown lines
(`# Headline`, `## Subhead`, ... up to six `#`), which `source_outline` and the Sources spans read, and none of the
page furniture: menus, headers and footers outside the article, side columns, cookie and share bars, "related" and
"more" lists. The words are the page's own, so quotes still match the kept text. When the page has a `<main>` or
`<article>` with text, only that is kept.

It returns `(text, headline, headings)`; `headline` is the page's own title (og:title, else the first `<h1>`, else
`<title>`, with the site's menu words and the site's name cut off) and `headings` is [{level, title, offset}], the
offset the line's place in `text`. `wiki_text(raw)` is the same for Wikipedia's wikitext: `== Section ==` becomes `##`.
"""
from __future__ import annotations

import html
import re
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

import yaml

from hydra.api import wikibox
from hydra.archive import layout
from hydra.sources import structure
from hydra.machine.userdirs import config_dir

_MENU_WORDS = r"(?:Menu|Search|Chevron|User|Close|Open|Sign ?[Ii]n|Log ?[Ii]n|Subscribe|Account|Toggle)"
MENU = re.compile(rf"(?<=[a-z]){_MENU_WORDS}|{_MENU_WORDS}(?=[A-Z])")      # glued to the word before, or after


def _wiki_clean(t: str) -> str:
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"<ref[^>/]*/>", "", t)
    t = re.sub(r"<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"\{\{\s*(?:snd|spnd|sndash|spaced ndash|ndash|nbsp)\s*\}\}", " – ", t, flags=re.I)
    for _ in range(4):
        t = re.sub(r"\{\{(?:convert|cvt)\|([\d.,]+)\|(\w+)[^{}]*\}\}", r"\1 \2", t)
        t = re.sub(r"\{\{(?:lang|nowrap)\|(?:[a-z-]+\|)?([^{}|]*)\}\}", r"\1", t)
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:File|Image|Category):[^\]]*\]\]", "", t)
    t = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[\[([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", t)
    t = re.sub(r"'''?", "", t)
    t = re.sub(r"<[^>]+>", "", t)
    return html.unescape(t)


INFOBOX = "Infobox"                          # the first line of the infobox block, which a blank line sets apart from the article


def tidy_brackets(t: str) -> str:
    """Brackets a removed pronunciation or audio span left empty or with a stray separator: "(; born 1955)" -> "(born 1955)", "()" gone."""
    t = re.sub(r"\(\s*[;,]\s*", "(", t)
    t = re.sub(r"\s*[;,]\s*\)", ")", t)
    t = re.sub(r"[ ]*\(\s*\)", "", t)
    return t


def _wiki_text(raw: str) -> str:
    """Wikitext -> its infobox (`Infobox`, then one `Label: value` line per field: hydra.api.wikibox), a blank line, then the article's text."""
    lines, rest = wikibox.infobox(raw, _wiki_clean)
    body = tidy_brackets(_wiki_clean(rest))
    body = re.sub(r"^=+\s*(.*?)\s*=+\s*$", r"\n\1\n", body, flags=re.M)
    body = re.sub(r"[ \t]+", " ", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return ("\n".join([INFOBOX, *lines]) + "\n\n" if lines else "") + body


_OLD_LINE = re.compile(r"[A-Za-z]\w*(?: \w+)*: ")
_OLD_MEDIA = {"image", "caption", "alt", "image_size", "imagesize", "logo", "signature", "map", "flag"}


def _old_header(lines: list[str]) -> list[str]:
    """The old infobox lines (`reign_type1: Alma mater`, `reign1: ...`, `image: ...`) as `Label: value` lines: a `x_type`
    line labels the `x` line after it, picture and caption lines and lines with a template left in them are dropped."""
    pairs = [tuple(x.split(": ", 1)) for x in lines]
    names = {k for k, _ in pairs}
    types = {k.replace("_type", "", 1): v for k, v in pairs if re.fullmatch(r"\w+?_type\d*", k)}
    out = []
    for k, v in pairs:
        if (re.fullmatch(r"\w+?_type\d*", k) and k.replace("_type", "", 1) in names) or k.lower() in _OLD_MEDIA \
                or "{{" in v or "}}" in v:
            continue
        label = types.get(k) or k.replace("_", " ").strip()
        out.append(f"{label[:1].upper()}{label[1:]}: {v}")
    return out


def reclean_wiki(text: str, rows: list[tuple[str, str]] | None = None) -> str:
    """A Wikipedia source kept by an older version, with its header block and brackets cleaned as `wiki_text` does now:
    the raw infobox lines become the `Infobox` block (the article's own labels; `rows` [(label, value)] from the retrieved page replace
    them when given), "(; born 1955)" becomes "(born 1955)". The article's words are not changed; text without the old block comes back as it was."""
    head, sep, body = text.partition("\n\n")
    lines = head.split("\n")
    old = len(lines) >= 3 and all(_OLD_LINE.match(x) for x in lines) and any(x.split(":")[0].lower() in _OLD_MEDIA or "_" in x.split(":")[0] for x in lines)
    if not sep or not old:
        return text
    kept = [f"{a}: {b}" for a, b in rows] if rows else _old_header(lines)
    return "\n".join([INFOBOX, *kept]) + "\n\n" + tidy_brackets(body)


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP_TAGS = {"script", "style", "noscript", "form", "svg", "nav", "aside", "footer", "template", "button", "select",
             "dialog", "iframe", "canvas"}
BLOCK = {"p", "div", "li", "tr", "blockquote", "section", "article", "br", "ul", "ol", "table", "figure", "figcaption",
         "dd", "dt", "dl", "pre", "main", "header", "details", "summary", "address"}
CELLS = {"td", "th"}
GROUPS = {"ul": "list", "ol": "list", "table": "table", "blockquote": "quote"}    # containers that become one span over their parts
SKIP_ROLES = {"navigation", "complementary", "contentinfo", "search", "dialog", "alertdialog"}
FURNITURE = {"cookie", "cookies", "consent", "gdpr", "share", "sharing", "sharebar", "social", "related", "newsletter",
             "breadcrumb", "breadcrumbs", "sidebar", "advert", "advertisement", "ads", "adslot", "promo", "popup",
             "modal", "toolbar", "paywall", "subscribe", "comments", "taboola", "outbrain", "recirculation",
             "skiplink", "sr-only"}
RELATED = re.compile(r"^(related( \w+){0,3}|more( \w+){0,3}|read more|you may( also)? like|recommended( for you)?"
                     r"|also read|share( this)?( \w+)?|trending|most (read|popular)|popular|latest( news)?"
                     r"|sign up.*|newsletter|comments?)$", re.I)
SEP = re.compile(r"\s+[|–—·-]\s+|\s*\|\s*")


def _words(s: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", s.lower()) if w]


BLOCKS = {"div", "article", "section", "main", "td"}   # what readability buckets paragraphs under
GOOD = ("article-body", "articlebody", "article__body", "story-body", "storybody", "entry-content", "post-content",
        "post__content", "rich-text", "richtext", "wysiwyg", "prose", "body-text", "c-body")


def _simple(sel: str) -> tuple[str, frozenset, str]:
    """'div.wsw#id' -> (tag, classes, id): the small selector language a site template uses."""
    head, _, ident = sel.strip().partition("#")
    ident, _, more = ident.partition(".")
    parts = (head + ("." + more if more else "")).split(".")
    tag = parts[0].lower()
    return ("" if tag == "*" else tag), frozenset(c.lower() for c in parts[1:] if c), ident


def _chains(selectors) -> list[list[tuple]]:
    out = []
    for part in ",".join(str(s) for s in selectors or []).split(","):
        chain = [_simple(s) for s in re.split(r"\s+|>", part) if s]
        if chain:
            out.append(chain)
    return out


def _is(entry: dict, simple: tuple) -> bool:
    tag, classes, ident = simple
    return (not tag or entry["tag"] == tag) and (not ident or entry["id"] == ident) and classes <= entry["classes"]


def _matches(stack: list[dict], chain: list[tuple]) -> bool:
    """The element at the top of `stack` matches the descendant chain (no sibling or child combinators)."""
    if not _is(stack[-1], chain[-1]):
        return False
    i = len(chain) - 2
    for anc in reversed(stack[:-1]):
        if i < 0:
            break
        if _is(anc, chain[i]):
            i -= 1
    return i < 0


class _Page(HTMLParser):
    def __init__(self, content=None, drop=None, base: str = ""):
        super().__init__(convert_charrefs=True)
        self.base = base                                  # the page's address, for links and images
        self.opened: dict[int, tuple] = {}                # marks (links, cells) open now: id -> (kind, attrs)
        self.imgs: list[dict] = []                        # images seen, waiting for their caption
        self.row_th = self.row_kv = False                 # the infobox row being read has a label cell / a value cell
        self.sep_next = False                             # in an infobox cell, a block ended: the next words start an item
        self.stack: list[dict] = []
        self.content, self.drop = _chains(content), _chains(drop)    # a site template's selectors
        self.parts: list[dict] = []                       # {kind: p|h, level, text, region, block, links, tpl}
        self.n = 0
        self.bias: dict[int, float] = {}                  # a block's head start (a known article container)
        self.links = 0                                   # characters inside <a> in the paragraph being read
        self.buf: list = []                               # text, and the marks' ("o", id, kind, attrs) / ("c", id)
        self.head: int | None = None                      # the heading level being read
        self.sup: tuple[int, int] | None = None           # (heading level, stack depth) of a suppressed "Related" run
        self.og = self.site = self.title = ""
        self.h1 = ""
        self._h1_done = False
        self._in_title = False
        self._titled = False

    # -- state
    def _skipped(self) -> bool:
        return any(e["skip"] for e in self.stack)

    def _region(self) -> str:
        tags = {e["tag"] for e in self.stack}
        return "main" if "main" in tags else "article" if "article" in tags else "any"

    def _inside_content(self) -> bool:
        return any(e["tag"] in ("main", "article") for e in self.stack)

    # -- marks: where inside a part's text a link, a cell or a footnote mark sits (the page's structure spans)
    def _mark(self, kind: str, attrs: dict) -> int | None:
        if self._skipped():
            return None
        self.n += 1
        self.opened[self.n] = (kind, attrs)
        self.buf.append(("o", self.n, kind, attrs))
        return self.n

    def _unmark(self, mid: int | None) -> None:
        if mid is not None and mid in self.opened:
            del self.opened[mid]
            self.buf.append(("c", mid))

    def _infobox_cell(self) -> bool:
        box = next((i for i, e in enumerate(self.stack) if e["tag"] == "table" and "infobox" in e["classes"]), None)
        return box is not None and any(e["tag"] in CELLS for e in self.stack[box:])

    def _sep(self):
        """A block inside an infobox cell: its items stay on the field's one line, set off by "; "."""
        if self._skipped():
            return
        tail = "".join(x for x in self.buf if isinstance(x, str)).rstrip()
        if tail and tail[-1] not in ":;":
            self.buf.append("; ")

    def _block(self, end: bool = False):
        if not self._infobox_cell():
            self._flush()
        elif end:
            self.sep_next = True                  # the next words are another item
        else:
            self._sep()

    def _absolute(self, href: str) -> str:
        href = (href or "").strip()
        if not href or href.startswith(("#", "javascript:", "data:")):
            return ""
        full = urllib.parse.urljoin(self.base, href) if self.base else href
        return full if full.startswith(("http://", "https://", "mailto:")) else ""

    def _collapse(self) -> tuple[str, list[tuple]]:
        """The buffer as the part's text (white space folded) and its marks [(kind, attrs, start, end)]."""
        raw, at, opens = [], {}, {}
        n = 0
        for x in self.buf:
            if isinstance(x, str):
                raw.append(x)
                n += len(x)
            elif x[0] == "o":
                opens[x[1]] = (x[2], x[3], n)
            elif x[1] in opens:
                at[x[1]] = n
        for mid in opens:
            at.setdefault(mid, n)
        joined = "".join(raw)
        keep, out, size, space = {}, [], 0, False
        for i, ch in enumerate(joined):
            keep[i] = size
            if ch.isspace():
                space = bool(out)
            else:
                if space:
                    out.append(" ")
                    size += 1
                    space = False
                out.append(ch)
                size += 1
        keep[len(joined)] = size
        text = "".join(out)
        marks = []
        for mid, (kind, attrs, s) in opens.items():
            a, b = keep.get(s, 0), keep.get(at[mid], len(text))
            a, b = b - len(text[a:b].lstrip()), a + len(text[a:b].rstrip())          # a mark holds words, not the spaces beside them
            if a < b:
                marks.append((kind, attrs, a, b))
        return text, marks

    def _flush(self):
        text, marks = self._collapse()
        links, self.links, self.sep_next = self.links, 0, False
        self.buf = [("o", m, *self.opened[m]) for m in self.opened]          # a mark still open goes on in the next part
        if not text or self._skipped() or self.sup:
            return
        block = next((e["n"] for e in reversed(self.stack) if e["tag"] in BLOCKS), 0)
        sk, sattrs = self._structural()
        box = any(e["tag"] == "table" and "infobox" in e["classes"] for e in self.stack)
        marks = [m for m in marks if m[0] not in ("key", "value", "cell") or (sk == "kv" and m[0] != "cell")] if box else marks
        self.parts.append({"kind": "h" if self.head else "p", "level": self.head or 0, "text": text,
                           "region": self._region(), "block": block, "links": links,
                           "chain": tuple(e["n"] for e in self.stack if e["tag"] in BLOCKS),
                           "tpl": any(e["tpl"] for e in self.stack),
                           "sk": sk, "sattrs": sattrs, "marks": marks,
                           "groups": tuple((e["n"], GROUPS[e["tag"]], {"ordered": e["tag"] == "ol"} if e["tag"] in ("ul", "ol") else {})
                                           for e in self.stack if e["tag"] in GROUPS and not (box and e["tag"] in ("ul", "ol"))),
                           "imgs": self.imgs if sk == "caption" else []})
        if sk == "caption":
            self.imgs = []

    def _structural(self) -> tuple[str, dict]:
        """The kind of structure the part being flushed is: heading, item, note, kv, row, caption or paragraph."""
        if self.head:
            return "heading", {"level": self.head}
        for e in reversed(self.stack):
            if e["tag"] == "li":
                return ("note", {"id": e["id"]}) if e["id"].startswith("cite_note") else ("item", {})
            if e["tag"] == "tr":
                box = any(x["tag"] == "table" and "infobox" in x["classes"] for x in self.stack)
                if box and self.row_kv:
                    return "kv", {}
                return ("caption", {}) if box else ("row", {})
            if e["tag"] == "figcaption" or any("caption" in c for c in e["classes"]):
                return "caption", {}
        return "paragraph", {}

    def _furniture(self, tag: str, a: dict) -> bool:
        if tag in ("html", "body", "main", "article"):
            return False
        if "hidden" in a or (a.get("aria-hidden") or "").lower() == "true":
            return True
        if (a.get("role") or "").lower() in SKIP_ROLES:
            return True
        words = set(_words(a.get("class") or "") + _words(a.get("id") or ""))
        return bool(words & FURNITURE)

    # -- events
    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs if k}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key == "og:title" and a.get("content") and not self.og:
                self.og = a["content"]
            elif key == "og:site_name" and a.get("content") and not self.site:
                self.site = a["content"]
            return
        if tag in VOID:
            if tag == "br":
                self._block()
            elif tag == "img" and not self._skipped() and a.get("src"):
                self.imgs.append({"src": urllib.parse.urljoin(self.base, a["src"]) if self.base else a["src"],
                                  "alt": a.get("alt", "")})
            return
        if tag in ("p", "li") and self.stack and self.stack[-1]["tag"] == tag:   # an optional end tag left out
            self._close(tag)
        skip = (tag in SKIP_TAGS or self._furniture(tag, a)
                or (tag == "header" and not self._inside_content()))
        if tag == "title" and not self._skipped() and not self._titled and not any(e["tag"] == "svg" for e in self.stack):
            self._in_title = True
        if tag == "title":
            skip = True
        if re.fullmatch(r"h[1-6]", tag):
            self._flush()
            level = int(tag[1])
            if self.sup and level <= self.sup[0]:
                self.sup = None
            self.head = level
        elif tag in BLOCK:
            self._block()
            if tag == "tr":
                self.row_th = self.row_kv = False
        self.n += 1
        words = (a.get("class", "") + " " + a.get("id", "")).lower()
        entry = {"tag": tag, "skip": skip, "n": self.n, "id": a.get("id", ""), "tpl": False,
                 "classes": frozenset(c.lower() for c in a.get("class", "").split()),
                 "good": any(g in words for g in GOOD)}
        self.stack.append(entry)
        if tag in BLOCKS:
            self.bias[self.n] = (3000.0 if entry["good"] else 0.0) + (1500.0 if tag == "article" else 0.0)
        if self.drop and any(_matches(self.stack, c) for c in self.drop):
            entry["skip"] = True
        if self.content and any(_matches(self.stack, c) for c in self.content):
            entry["tpl"] = True
        if tag == "a":
            href = a.get("href", "")
            ref = href.startswith("#cite_note")
            if ref or self._absolute(href):
                entry["mark"] = self._mark("ref", {"target": href[1:]}) if ref else \
                    self._mark("link", {"href": self._absolute(href)})
        elif tag in CELLS:
            box = any(e["tag"] == "table" and "infobox" in e["classes"] for e in self.stack)
            if box and tag == "th":
                self.row_th = True
                entry["mark"] = self._mark("key", {})
            elif box and tag == "td" and self.row_th:
                if not self._skipped():
                    self.buf.append(": ")
                self.row_kv = True
                entry["mark"] = self._mark("value", {})
            else:
                entry["mark"] = self._mark("cell", {"header": tag == "th"})

    def _close(self, tag: str):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                for e in reversed(self.stack[i:]):
                    self._unmark(e.get("mark"))
                del self.stack[i:]
                return

    def handle_endtag(self, tag):
        if tag in VOID or not any(e["tag"] == tag for e in self.stack):
            return
        if tag == "title" and self._in_title:
            self._in_title, self._titled = False, True
        if re.fullmatch(r"h[1-6]", tag):
            text = self._collapse()[0]
            skipped = self._skipped_without(tag)
            if text and not skipped and not self.h1 and tag == "h1" and not self._h1_done:
                self.h1, self._h1_done = text, True
            self.stack_pop_to(tag)
            if text and not skipped and not self.sup and RELATED.match(text):
                self.buf = [("o", m, *self.opened[m]) for m in self.opened]
                self.sup = (self.head or 6, len(self.stack))
            else:
                self._flush()
            self.head = None
            return
        if tag in BLOCK:
            self._block(end=True)
        self._close(tag)
        if tag in ("tr", "figure"):
            self.imgs = []
            if tag == "tr":
                self.row_th = self.row_kv = False
        if self.sup and len(self.stack) < self.sup[1]:
            self.sup = None

    def _skipped_without(self, tag: str) -> bool:
        return any(e["skip"] for e in self.stack[:-1]) if self.stack and self.stack[-1]["tag"] == tag else self._skipped()

    def stack_pop_to(self, tag: str):
        self._close(tag)

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skipped():
            if self.sep_next and data.strip():
                self.sep_next = False
                self._sep()
            self.buf.append(data)
            if any(e["tag"] == "a" for e in self.stack):
                self.links += len(data)

    # (a cell's text is set off from the next cell)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


def _clean_headline(og: str, h1: str, title: str, site: str, host: str) -> str:
    for t in (og, h1, title):
        t = re.sub(r"\s+", " ", t or "").strip()
        if not t:
            continue
        m = MENU.search(t)
        if m and m.start() > 0:
            t = t[:m.start()].rstrip(" |-·:")
        h1n = re.sub(r"\s+", " ", h1 or "").strip()
        if h1n and t != h1n and t.lower().startswith(h1n.lower()) and SEP.match(t[len(h1n):] + " "):
            t = h1n
        parts = SEP.split(t)
        if len(parts) > 1:
            keys = {"".join(_words(site)), "".join(_words(re.sub(r"^www\.", "", host).rsplit(".", 1)[0]))
                    if host else "", "".join(_words(host))} - {""}

            def is_site(p: str) -> bool:
                k = "".join(_words(p))
                return len(k) >= 3 and any(k == s or k in s or s in k for s in keys)
            if is_site(parts[-1]):
                parts = parts[:-1]
            elif is_site(parts[0]):
                parts = parts[1:]
            if len(parts) == 1:
                t = parts[0].strip()
        return t[:300]
    return ""


def _fold(s: str) -> str:
    return " ".join(re.sub(r"[^\w ]", "", s.lower()).split())


def _prose(parts: list[dict]) -> int:
    return sum(len(x["text"]) for x in parts if x["kind"] == "p")


def _readable(p: _Page) -> list[dict] | None:
    """Readability (Arc90 style): bucket the paragraphs by their nearest block, score each block by its prose minus
    its link density (a head start for a known article container), keep the winner's parts; None when none holds
    enough prose to be an article."""
    best, best_score = None, 0.0
    for key in {x["block"] for x in p.parts if x["kind"] == "p"}:
        paras = [x for x in p.parts if x["kind"] == "p" and x["block"] == key]
        prose = _prose(paras)
        if prose < 200:
            continue
        ratio = sum(x["links"] for x in paras) / (prose + 1)
        score = prose + p.bias.get(key, 0.0) - ratio * prose * 1.5 + (400.0 if sum(len(x["text"]) > 60 for x in paras) >= 2 else 0.0)
        if score > best_score:
            best, best_score = key, score
    return None if best is None else [x for x in p.parts if best in x["chain"]]


def html_text(raw: str, host: str = "", template: dict | None = None) -> tuple[str, str, list[dict]]:
    """(text, headline, headings): see the module's docstring. `template`: {content: [selectors], drop: [selectors]}
    for a known site, tried before the page's `<main>`/`<article>` and readability."""
    return html_structure(raw, host, template)[:3]


def html_structure(raw: str, host: str = "", template: dict | None = None, base: str = "") -> tuple[str, str, list[dict], list[dict]]:
    """(text, headline, headings, spans): `html_text`, and the page's structure as spans over that text
    (hydra.sources.structure): headings with levels, paragraphs, lists and items, tables with rows and cells, an
    infobox's rows as `kv` with `key` and `value` (its label and value on one line, "Born: 7 March 1955"; several
    items of a value set off by "; "), footnotes as `note` and their marks as `ref`, an image with its caption as
    `figure`, and links as `link` with an absolute `href` (`base`: the page's address, else `https://<host>/`)."""
    template = template or {}
    p = _Page(template.get("content"), template.get("drop"), base or (f"https://{host}/" if host else ""))
    p.feed(raw)
    p._flush()
    parts = p.parts
    chosen = [x for x in parts if x["tpl"]] if template.get("content") else []
    if _prose(chosen) == 0:
        chosen = []
        for region in ("main", "article"):
            chosen = [x for x in parts if x["region"] == region]
            if _prose(chosen) >= 300:
                break
            chosen = []
        if not chosen:
            chosen = _readable(p) or []
    parts = chosen or parts
    headline = _clean_headline(p.og, p.h1, p.title, p.site, host)
    lines: list[dict] = list(parts)
    if headline and not any(x["level"] == 1 and (_fold(x["text"]) == _fold(headline) or _fold(headline) in _fold(x["text"])
                                                 or _fold(x["text"]) in _fold(headline)) for x in lines):
        lines.insert(0, {"level": 1, "text": headline, "sk": "heading", "sattrs": {"level": 1}, "marks": [],
                         "groups": (), "imgs": []})
    out, heads, spans, groups, at = [], [], [], {}, 0
    for x in lines:
        lv, tx = x["level"], x["text"]
        line = ("#" * lv + " " if lv else "") + tx
        if lv:
            heads.append({"level": lv, "title": tx, "offset": at})
        out.append(line)
        s = at + (lv + 1 if lv else 0)                  # where the part's own words start
        e = s + len(tx)
        spans.append(structure.span(x["sk"], s, e, **x["sattrs"]))
        spans += [structure.span(k, s + a, s + b, **attrs) for k, attrs, a, b in x["marks"]]
        for img in x["imgs"][:1]:
            spans.append(structure.span("figure", s, e, src=img["src"], alt=img["alt"] or None))
        for gid, kind, attrs in x["groups"]:
            lo, hi = groups.get(gid, (s, e, kind, attrs))[:2]
            groups[gid] = (min(lo, s), max(hi, e), kind, attrs)
        at += len(line) + 2
    spans += [structure.span(kind, lo, hi, **attrs) for lo, hi, kind, attrs in groups.values()]
    text = "\n\n".join(out)
    return text, headline, heads, structure.nest(spans, len(text))


TEMPLATES = "fetch-templates.yaml"


def template_for(host: str, root=None) -> dict | None:
    """A site template for `host`: `.hydra/rules/fetch-templates.yaml` in the archive `root`, else the machine's
    `fetch-templates.yaml` in hydra's config folder. The file is `sites: [{hosts: [example.com, "*.example.com"],
    content: [selectors], drop: [selectors]}]`; selectors are `tag`, `tag.class`, `.class`, `#id` and descendant
    chains. A broken file is no template."""
    host = (host or "").lower()
    files = ([Path(root) / layout.RULES_DIR / TEMPLATES] if root else []) + [config_dir() / TEMPLATES]
    for f in files:
        try:
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        for site in (doc.get("sites") if isinstance(doc, dict) else doc) or []:
            if not isinstance(site, dict) or not site.get("content"):
                continue
            hosts = [str(h).lower().lstrip("*.") for h in site.get("hosts") or []]
            if any(host == h or host.endswith("." + h) for h in hosts):
                return {"content": site["content"], "drop": site.get("drop") or []}
    return None


def wiki_text(raw: str) -> tuple[str, list[dict]]:
    """Wikitext -> (text with `==` sections as `##` lines, headings)."""
    marked = re.sub(r"^(={2,6})[ \t]*(.*?)[ \t]*\1[ \t]*$",
                    lambda m: "\n" + "#" * (len(m.group(1))) + " " + m.group(2) + "\n", raw, flags=re.M)
    text = _wiki_text(marked)
    heads = [{"level": len(m.group(1)), "title": m.group(2), "offset": m.start()}
             for m in re.finditer(r"(?m)^(#{2,6}) (.+?)\s*$", text)]
    return text, heads
