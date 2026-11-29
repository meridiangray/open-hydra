"""api/sources.py — evidence from the web, kept in the archive, and the text quotes are checked against (plain
functions; moved from hydra-mcp, plans/imports.md I2b; `hydra_mcp.sources` re-exports them).

    page(url)                     a web page's published text (the network; writes nothing)
    fetch(root, url)              fetch a page as text and keep it as a source of its own (an Article),
                                  so records cite it by id: `"sources": ["doc-..."]`
    text_of(root, source_id)      a kept source's text (what `check_records` matches quotes against)
    page_labels_of(root, sid)     {PDF page: the number printed on it} of a kept PDF
    verbatim(note, texts)         is the note in one of the texts, word for word

The kept sources themselves (`.hydra/sources/entries/<collection>.json`, their files under `.hydra/sources/files/`):

    source_entries(root)          every kept source document, with the collection it is kept in
    existing_source(root, sid)    one of them by id (with or without its prefix); IngestError when there is none
    source_by_hash(root)          {contentHash: entry}: is this file already kept
    new_source(root, coll, src)   the source document of a new save, from a file or a text (writes nothing)
    resolve_file(root, path)      a file the person gave, by its full path

Wikipedia pages are read through the wiki's own raw text (redirects followed, markup stripped, the
infobox kept as `field: value` lines); any other page as the text of its body. Nothing summarizes:
what is kept is what was published. The request carries a generic User-Agent and nothing else.
After a page is kept, the `source` hook is told (hydra.api.hooks: hydra-mcp logs it on the session's task)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from hydra.sources import pagelabels
from hydra.sources.pagesplit import PART_CHARS, parts_of, split_pages  # noqa: F401  (re-exported: the one page split)
from hydra.schema import dates
from hydra.archive import layout, resources
from hydra.archive.history import store as history
from hydra.records import ingest as hingest
from hydra.sources import structure
from hydra.api import docstructure, files, hooks, mint, webtext
from hydra.api.webtext import MENU, _MENU_WORDS, _wiki_clean, _wiki_text  # noqa: F401  (re-exported to hydra_mcp.sources)
from hydra.api.errors import IngestError

UA = {"User-Agent": "hydra-mcp (source fetch)"}
MAX_BYTES = 8_000_000
PART = 20_000
SOURCE_FILES = layout.SOURCE_FILES_DIR      # the original files sources were read from
AGENT = "agent:hydra-mcp"                         # who history says made a change through these functions


# ---- the kept sources --------------------------------------------------------------------------------------------

def load_records(f: Path) -> list[dict]:
    """A collection or source-entry file's records as written: a JSON array (as `save`
    writes it) or one record per line (as `import` does); [] when it does not parse."""
    try:
        return hingest.raw_records(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []


def source_entries(root: Path) -> list[dict]:
    out = []
    for f in resources.record_files(root)[1]:
        out += [{**r, "collection": f.stem} for r in load_records(f)]
    return out


def source_by_hash(root: Path) -> dict[str, dict]:
    return {h: r for r in source_entries(root) for h in (r.get("properties") or {}).get("contentHash") or []}


def find_entry(entries: list[dict], sid: str) -> dict | None:
    """The entry of `entries` that `sid` names (with or without its prefix), or None. Data in, data out."""
    want = str(sid).strip()
    for r in entries:
        if want in (r["id"], r["id"].split(":", 1)[-1]) or want.split(":", 1)[-1] == r["id"]:
            return r
    return None


def existing_source(root: Path, sid: str) -> dict:
    hit = find_entry(source_entries(root), sid)
    if hit is None:
        raise IngestError(f"no source '{sid}' in the archive (`sources` lists them)")
    return hit


def resolve_file(root: Path | None, path: str) -> Path:
    """A file the person gave, by its full path."""
    p = Path(str(path or "").strip()).expanduser()
    if not str(path or "").strip() or not p.is_absolute():
        raise IngestError(f"'{path}' is not a full path: give the file's full path")
    if not p.is_file():
        raise IngestError(f"{p} not found")
    return p


def new_source(root: Path, collection: str, source: dict) -> tuple[dict, Path | None, list[str]]:
    """The source document of a new ingestion, from a file or a text, and the file to copy."""
    notes, path, props = [], None, {}
    if source.get("file"):
        path = resolve_file(root, source["file"])
        info = files.read(path)
        have = source_by_hash(root).get(info["sha1"])
        if have:
            raise IngestError(f"{path.name} is already saved as evidence '{have['id']}'; to add records from it, "
                              f"save with source={{\"id\": \"{have['id']}\"}}")
        if source.get("text"):
            notes.append("source.text was not used: the file is the evidence")
        title = path.stem
        props = {"fileName": [info["name"]], "mimeType": [info["type"]], "contentHash": [info["sha1"]],
                 "fileSize": [str(info["size"])],
                 "processingAgent": [f"hydra-mcp files.read ({info['extractor']})"],
                 "processingStatus": [f"text extracted; sha1 of the text {info['text_sha1']}"]}
    else:
        text = str(source.get("text") or "").strip()
        if not text:
            raise IngestError("the source is empty: pass source.file (a file to read) or source.text (the raw text)")
        title = text.splitlines()[0][:80]
        props = {"bodyText": [text]}
    props = {"title": [str(source.get("title") or "").strip() or title],
             "retrievedAt": [datetime.now(timezone.utc).date().isoformat()], **props}
    for key, prop in (("url", "sourceUrl"), ("publisher", "publisher"), ("author", "author"),
                      ("published", "publishedAt"), ("language", "language"), ("summary", "summary")):
        if source.get(key):
            props[prop] = [str(source[key]).strip()]
    kw = source.get("keywords")
    if kw:
        props["keywords"] = [str(k).strip() for k in ([kw] if isinstance(kw, str) else kw) if str(k).strip()]
    if props.get("publishedAt") and dates.bounds(props["publishedAt"][0]) is None:
        raise IngestError(f"source.published '{props['publishedAt'][0]}' is not a date (YYYY, YYYY-MM or YYYY-MM-DD)")
    doc = {"id": mint.document_id(props["contentHash"][0] if props.get("contentHash")
                                  else hashlib.sha1(props["bodyText"][0].encode("utf-8")).hexdigest()),
           "schema": "Article" if source.get("url") else "Document", "properties": props}
    return doc, path, notes


# ---- text from a page --------------------------------------------------------------------------------------------


def page_title(og: str, h1: str, title: str) -> str:
    """A fetched page's own title (Archive Workflow G14): its og:title, else its first <h1>, else <title>; and the
    site's menu words glued on after it ("...targets | The NationalMenu SearchUserUserChevron") cut off."""
    for t in (og, h1, title):
        t = re.sub(r"\s+", " ", t or "").strip()
        if not t:
            continue
        m = MENU.search(t)
        if m and m.start() > 0:
            t = t[:m.start()].rstrip(" |-·:")
        return t[:300]
    return ""


def _get(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            data = r.read(MAX_BYTES + 1)
            final = r.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            raise IngestError(f"{url}: no such page ({e.code}); check the address or the article's exact title") from None
        raise IngestError(f"{url} answered {e.code}: the page cannot be fetched this way. Do not work around the "
                          "refusal; ask the person to save the page and give its file to read_file") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise IngestError(f"{url} could not be reached: {e}") from None
    if len(data) > MAX_BYTES:
        raise IngestError(f"{url} is over {MAX_BYTES:,} bytes; save it and give the file to read_file")
    return data, final


def get_json(url: str):
    """A JSON answer from `url`, through the one fetcher above (its limits, refusals and User-Agent)."""
    data, _ = _get(url)
    return json.loads(data)


def _wiki_raw(url: str) -> tuple[str, str]:
    """(a Wikipedia article's raw wikitext, the address to cite): redirects followed."""
    u = urllib.parse.urlsplit(url.strip())
    if not (u.netloc.endswith("wikipedia.org") and u.path.startswith("/wiki/")):
        raise IngestError(f"{url} is not a Wikipedia article")
    title = urllib.parse.unquote(u.path[len("/wiki/"):]).replace("_", " ")
    raw = ""
    for _ in range(4):
        data, _ = _get(f"{u.scheme}://{u.netloc}/w/index.php?" + urllib.parse.urlencode({"title": title, "action": "raw"}))
        raw = data.decode("utf-8", "replace")
        m = re.match(r"\s*#REDIRECT\s*\[\[([^\]|#]+)", raw, re.I)
        if not m:
            break
        title = m.group(1).strip()
    return raw, f"{u.scheme}://{u.netloc}/wiki/" + urllib.parse.quote(title.replace(" ", "_"))


def _html_text(raw: str, host: str = "", template: dict | None = None) -> tuple[str, str]:
    """A page's text with its structure (webtext.html_text) and its own title."""
    text, headline, _ = webtext.html_text(raw, host, template)
    return text, headline


def page(url: str, root: Path | None = None) -> dict:
    """{url (the one to cite), title, text, publisher, kind, headline, headings}: a page's published text, its
    headings kept as Markdown `#` lines (`headings`: level, title, offset). A site template from the archive `root`'s
    rules or the machine's config guides the extraction of a known site."""
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        raise IngestError(f"'{url}' is not a web address (http or https)")
    if u.netloc.endswith("wikipedia.org") and u.path.startswith("/wiki/"):
        raw, cite = _wiki_raw(url)
        text, heads = webtext.wiki_text(raw)
        title = urllib.parse.unquote(cite.rsplit("/wiki/", 1)[1]).replace("_", " ")
        return {"url": cite, "title": title, "text": text, "publisher": "Wikipedia", "kind": "wikitext",
                "headline": title, "headings": heads}
    data, final = _get(url)
    host = urllib.parse.urlsplit(final).netloc
    text, headline, heads, spans = webtext.html_structure(data.decode("utf-8", "replace"), host,
                                                          webtext.template_for(host, root), final)
    return {"url": final, "title": headline or u.netloc, "text": text, "publisher": u.netloc, "kind": "html",
            "headline": headline, "headings": heads, "spans": spans}


# ---- keeping a page ----------------------------------------------------------------------------------------------

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "page"


def assess(got: dict) -> str | None:
    """Why a fetched web page is probably no evidence: a front page, hardly any text, or little but
    navigation. None when it looks like an article. Wikipedia text is never thin."""
    if got.get("kind") != "html":
        return None
    text = got.get("text") or ""
    u = urllib.parse.urlsplit(got.get("url") or "")
    if u.scheme and u.path in ("", "/") and not u.query:
        return f"{u.netloc} is a front page (a root address), not an article"
    if len(text.strip()) < 600:
        return f"very little text ({len(text.strip())} characters)"
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    short = sum(1 for x in lines if len(x.split()) <= 4)
    prose = sum(1 for x in lines if len(x.split()) >= 12)
    if len(lines) >= 10 and short / len(lines) >= 0.8 and prose <= 2:
        return f"mostly navigation: {short} of {len(lines)} lines are menu-sized, {prose} are sentences"
    return None


def fetch(root: Path, url: str, title: str | None = None, published: str | None = None,
          author: str | None = None, publisher: str | None = None, summary: str | None = None,
          language: str | None = None, keywords: list[str] | None = None, prefetched: dict | None = None,
          keep_thin: bool = True) -> dict:
    """Fetch `url` and keep its text as a source of its own; -> its id and the first part of the text.
    `prefetched`: the result of `page(url)` already fetched (a caller that holds the write lock only to write).
    `keep_thin` False: a page that looks useless (see `assess`) is not kept; the result says why."""
    got = prefetched if prefetched is not None else page(url, root)
    if not got["text"].strip():
        raise IngestError(f"{got['url']} has no text to keep (a page built by scripts?): save it as a file instead")
    with tempfile.TemporaryDirectory(prefix="hydra-fetch-") as tmp:
        f = Path(tmp) / f"{_slug(got['title'])}.txt"
        f.write_text(got["text"], encoding="utf-8")
        have = source_by_hash(root).get(files.read(f)["sha1"])
        if have:
            return {"source_id": have["id"], "already_kept": True, "url": got["url"], "title": got["title"],
                    **_part(got["text"], 0)}
        thin = assess(got)
        if thin and not keep_thin:
            return {"kept": False, "quality": "thin", "reason": thin, "url": got["url"], "title": got["title"],
                    "kind": got["kind"], "chars": len(got["text"]), "text": got["text"][:600],
                    "next": "this page is probably no evidence: fetch the article's own address instead; "
                            "to keep it all the same, call again with keep=true"}
        coll, n = f"src-{_slug(got['title'])}", 1
        while (root / layout.SOURCE_ENTRIES / f"{coll}.json").exists():
            n += 1
            coll = f"src-{_slug(got['title'])}-{n}"
        doc, path, _ = new_source(root, coll, {"file": str(f), "url": got["url"], "title": title or got["title"],
                                               "publisher": publisher or got["publisher"],
                                               "published": published, "author": author,
                                               "summary": summary, "language": language,
                                               "keywords": keywords})
        sfile = root / layout.SOURCE_ENTRIES / f"{coll}.json"
        ffile = root / SOURCE_FILES / coll / path.name
        for x in (sfile, ffile):
            x.parent.mkdir(parents=True, exist_ok=True)
        sfile.write_text(json.dumps([doc], indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        ffile.write_bytes(path.read_bytes())
    keep_structure(root, doc["id"], got.get("spans"), got["text"])
    snap = history.auto(root, f"hydra-mcp fetch {got['url']}", who=AGENT)
    hooks.emit("source", root, doc["id"], f"fetch_source {doc['id']} ({got['title']})")
    return {"source_id": doc["id"], "already_kept": False, "kept": True,
            "quality": "thin" if thin else "ok", **({"reason": thin} if thin else {}),
            "url": got["url"], "title": doc["properties"]["title"][0],
            "kind": got["kind"], "kept_as": ffile.relative_to(root).as_posix(), **({"snapshot": snap} if snap else {}),
            **_part(got["text"], 0),
            "next": f'cite it on each record it supports: "sources": ["{doc["id"]}"]; quote it verbatim in `notes`'}


# ---- a kept source's text ----------------------------------------------------------------------------------------

_FILE_INFO: dict = {}


def _file_info(f: Path) -> dict:
    """files.read of a kept file, kept for the process while the file stays as it is (a PDF is slow to read)."""
    st = f.stat()
    key = (str(f), st.st_size, st.st_mtime_ns)
    if key not in _FILE_INFO:
        if len(_FILE_INFO) > 8:
            _FILE_INFO.clear()
        _FILE_INFO[key] = files.read(f)
    return _FILE_INFO[key]


def _kept(root: Path, source_id: str) -> tuple[str, list[dict]] | None:
    """(text, page_ranges) of a kept source: its body text, or its file's text; None when there is none."""
    try:
        r = existing_source(root, source_id)
    except IngestError:
        return None
    props = r.get("properties") or {}
    if props.get("bodyText"):
        return "\n".join(props["bodyText"]), []
    for name in props.get("fileName") or ():
        f = root / SOURCE_FILES / r["collection"] / name
        if f.is_file():
            info = _file_info(f)
            return info["text"], info.get("page_ranges") or []
    return None


def _sidecar(root: Path, r: dict) -> Path:
    """Where a kept source's `structure.json` sits: beside its file (`<file name>.structure.json`), or for a source
    with no file beside its collection's other files, named by its id."""
    props = r.get("properties") or {}
    folder = root / SOURCE_FILES / r["collection"]
    name = (props.get("fileName") or [r["id"].replace(":", "_")])[0]
    return structure.sidecar_path(folder / name)


def structure_of(root: Path, source_id: str) -> dict | None:
    """The stored structure of a kept source (`hydra.sources.structure`): {version, adapter, built, spans}, or None
    when it has none, or its spans no longer fit the text."""
    try:
        r = existing_source(root, source_id)
    except IngestError:
        return None
    doc, text = structure.read(_sidecar(root, r)), text_of(root, source_id)
    return doc if text is not None and structure.fits(doc, text) else None


def keep_structure(root: Path, source_id: str, spans: list[dict] | None, text: str | None = None) -> dict | None:
    """Store the structure of a source just kept: `spans` when the page reader gave them (HTML; `text` is the text
    they are of, which must be what was kept), else the rules' reading of its text. Never fails the keeping: a source without structure is still a source."""
    try:
        kept = text_of(root, source_id)
        if spans and kept is not None and (text is None or text == kept):      # the spans are of the text as kept
            doc = structure.make(docstructure.tag("html"), spans, kept)
            structure.write(_sidecar(root, existing_source(root, source_id)), doc)
            return doc
        return build_structure(root, source_id)
    except (OSError, ValueError, IngestError):
        return None


def build_structure(root: Path, source_id: str, rebuild: bool = False) -> dict:
    """(Re)build a kept source's `structure.json`; -> the document. Rules only, by the source's kind: a PDF's pages,
    furniture, headings and redactions; a kept Wikipedia article's infobox fields; other text's paragraphs and `#`
    headings. A sidecar that is current (this adapter's version, spans fitting the text) is kept unless `rebuild`;
    an "html" one (built from the page's markup, which the text has lost) is kept while it fits."""
    r = existing_source(root, source_id)
    text = text_of(root, source_id)
    if text is None:
        raise IngestError(f"{source_id} has no text to read")
    props = r.get("properties") or {}
    name = docstructure.adapter_for((props.get("sourceUrl") or [""])[0], (props.get("fileName") or [""])[0])
    side = _sidecar(root, r)
    have = structure.read(side)
    if structure.fits(have, text) and (have["adapter"].startswith("html@") or (
            not rebuild and docstructure.current(have, name, text))):
        return have
    pdf = root / SOURCE_FILES / r["collection"] / props["fileName"][0] if name == "pdf" else None
    doc = structure.make(docstructure.tag(name),
                         docstructure.spans_for(name, text, page_ranges_of(root, source_id), pdf), text)
    structure.write(side, doc)
    return doc


def text_of(root: Path, source_id: str) -> str | None:
    """The text of a kept source (its file's text, or its body text); None when there is none."""
    got = _kept(root, source_id)
    return got[0] if got else None


def page_ranges_of(root: Path, source_id: str) -> list[dict]:
    """[{page, start, end}] over the source's text, for a kept PDF; [] for any other source."""
    got = _kept(root, source_id)
    return got[1] if got else []


def page_labels_of(root: Path, source_id: str) -> dict[int, str]:
    """{PDF page: the page number printed on it} for a kept PDF, confirmed labels only (hydra.sources.pagelabels); {} otherwise."""
    got = _kept(root, source_id)
    return pagelabels.labels(got[0], got[1]) if got and got[1] else {}


def pages_of_quote(text: str, ranges: list[dict], quote: str) -> str | None:
    """The page ("14") or pages ("14-15", when the quote runs over a page break) where `quote` stands, found with
    the normalisation `verbatim` uses; None when it is not found or the source has no pages."""
    q = fold(quote)
    if not ranges or not q:
        return None
    pages = [(r["page"], fold(text[r["start"]:r["end"]])) for r in ranges]
    for n, t in pages:
        if q in t:
            return str(n)
    for (n1, t1), (n2, t2) in zip(pages, pages[1:]):
        if q in t1 + " " + t2:
            return f"{n1}-{n2}"
    return None


def _part(text: str, offset: int, span: int = PART) -> dict:
    offset = max(0, int(offset or 0))
    part = text[offset:offset + span]
    nxt = offset + len(part) if offset + len(part) < len(text) else None
    return {"chars": len(text), "offset": offset, "next_offset": nxt, "text": part}


# ---- quotes ------------------------------------------------------------------------------------------------------

_FOLD = str.maketrans({"’": "'", "‘": "'", "‛": "'", "ʼ": "'", "“": '"', "”": '"',
                       "„": '"', "«": '"', "»": '"', "‐": "-", "‑": "-", "‒": "-",
                       "–": "-", "—": "-", "―": "-", "−": "-", "­": None,
                       " ": " ", " ": " ", " ": " ", "​": None})


def fold(s: str) -> str:
    """Comparison form: NFC, typographic quotes/apostrophes and dashes plain, every kind of space one space."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s)).translate(_FOLD)).strip()


MIN_QUOTE_WORDS = 6
QUOTE_RULE = f"a quote should be a full clause: at least {MIN_QUOTE_WORDS} words, or end in . ! or ?"
_SENTENCE_END = re.compile(r"[.!?…][\"')\]]*$")


def full_clause(note: str) -> bool:
    """Is `note` long enough to be a quote: at least MIN_QUOTE_WORDS words, or ending in sentence punctuation?"""
    n = fold(note)
    return len(n.split()) >= MIN_QUOTE_WORDS or bool(_SENTENCE_END.search(n))


def verbatim(note: str, texts: list[str]) -> bool:
    """Does `note` stand in one of `texts` word for word? Spacing, curly quotes and dashes are not counted. Pass only
    the text of the source the note is attributed to. Length is not judged here (place names use this too): see
    `short_quote`."""
    n = fold(note)
    return bool(n) and any(n in fold(t) for t in texts if t)


def quote_problem(note: str, texts: list[str]) -> str | None:
    """Why `note` is no quote of `texts`, in a plain sentence; None when it is one."""
    return None if verbatim(note, texts) else "not in the source's text word for word"


def short_quote(note: str) -> str | None:
    """A warning when a quote is shorter than a full clause (health-check M8); None otherwise. A warning, not a
    refusal: word count cannot tell a short sentence ("Pollard alerted Yagur by telephone") from a fragment."""
    return None if full_clause(note) else f"is short ({QUOTE_RULE}); if the sentence says more, quote the whole clause"


# ---- pages -------------------------------------------------------------------------------------------------------

def source_pages(root: Path, source_id: str, size: int | None = None) -> tuple[dict[int, str], bool] | None:
    """({page: text}, parted) of a kept source by the one page split (`hydra.sources.pagesplit`): a PDF's pages, else
    parts of `size` characters (default PART_CHARS). The text is `text_of`'s, so a quote checks against its page. None
    when the source has no text."""
    got = _kept(root, source_id)
    return None if got is None else split_pages({"text": got[0], "page_ranges": got[1]}, size)


def page_reach() -> int:
    """How many pages each side of the pages asked for `read_pages` adds: env HYDRA_PAGE_REACH (default 1)."""
    try:
        return max(0, int(os.environ.get("HYDRA_PAGE_REACH") or 1))
    except ValueError:
        return 1


def parse_pages(spec: str) -> list[int]:
    """"36-38" or "36,38-40" -> [36, 37, 38] / [36, 38, 39, 40]; IngestError on anything else."""
    out: list[int] = []
    for part in str(spec).split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", part)
        if not m or (m.group(2) and int(m.group(2)) < int(m.group(1))):
            raise IngestError(f"pages '{spec}': give a number or a range like 36-38 (comma between several)")
        out += range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)
    return list(dict.fromkeys(out))


def read_pages(root: Path, source_id: str, page: int | None = None, pages: str | None = None,
               reach: int | None = None, size: int | None = None) -> dict:
    """The text of the pages asked for (`page`, and/or `pages` "36-38"), each under its page number, the page numbers
    the page-flow engine and Apollo use for the same source. `reach` neighbouring pages each side come too (default
    HYDRA_PAGE_REACH), marked as context."""
    got = source_pages(root, source_id, size)
    if got is None:
        raise IngestError(f"no kept source '{source_id}' with text")
    split, parted = got
    want = parse_pages(pages) if pages else []
    if page is not None:
        want = [int(page), *want]
    want = list(dict.fromkeys(want))
    missing = [n for n in want if n not in split]
    if missing or not want:
        last = max(split) if split else 0
        raise IngestError(f"{source_id} has {'parts' if parted else 'pages'} 1-{last}" + (f"; no {missing}" if missing else ""))
    r = page_reach() if reach is None else max(0, int(reach))
    show = sorted({n + d for n in want for d in range(-r, r + 1) if n + d in split})
    label = "part" if parted else "page"
    text = "\n\n".join(f"=== {label} {n}{'' if n in want else ' (context)'} ===\n{split[n]}" for n in show)
    return {"source_id": source_id, "parted": parted, "page_count": len(split), "pages": show, "asked": want, "text": text}
