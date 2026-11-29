"""sourcebrowser.py — the Sources page's data and markup: every source the archive cites, as a reference list
(each with the citations it supports: the entry, what the record says, where in the source, the words quoted),
and the entries that cite nothing or Wikipedia alone. assets/sources.js draws it."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from urllib.parse import unquote, urlsplit

from hydra.sources import citations, kinds, provenance
from hydra.schema import loader as schema
from hydra.archive import layout, resources
from hydra.wiki.look import assets, icons


def safe_url(value):
    try:
        parts = urlsplit(str(value or ""))
        return str(value) if parts.scheme.lower() in ("http", "https") and parts.hostname and not parts.username and not parts.password else ""
    except ValueError:
        return ""


def is_record(page) -> bool:
    """True for a source record (a document, article or page kept as a source), not an entity a source backs."""
    return schema.is_a(page["schema"], "Document") or page["schema"] in ("Article", "Page", "Pages")


def hints(wiki, body, page) -> dict:
    """The fields of a kept document that say what kind it is (hydra/sources/kinds.py)."""
    got = {p: values(wiki, body, p) for p in ("sourceKind", "identifiers", "sourceUrl", "publisher", "author", "publishedAt", "title", "mimeType", "fileName")}
    return {**got, "title": got["title"] or [page["title"]], "schema": page["schema"]}


def is_wikipedia(doc) -> bool:
    """B98: a catalogue source that is a Wikipedia article: its family is Wikipedia (any language, by URL or publisher)."""
    return str(doc.get("group") or "").startswith("Wikipedia") or provenance.origin(doc.get("url") or "") == "wikipedia.org"


def wikipedia_bodies(wiki) -> set:
    """B98: the pages of the Wikipedia sources, for the lists that are drawn per request (search)."""
    if not hasattr(wiki, "_wp_bodies"):
        wiki._wp_bodies = {d["body"] for d in wiki.source_catalog["documents"] if d.get("wp") and d.get("body")}
    return wiki._wp_bodies


def catalog(wiki):
    documents, entries = {}, {}
    by_url = defaultdict(list)
    for body, page in wiki.pages.items():
        if is_record(page):
            url = safe_url(wiki.first(body, "sourceUrl"))
            if url and body not in by_url[url]:
                by_url[url].append(body)

    def blank(key, title, kind, group, url=""):
        return {"id": key, "title": _clean_title(title or "") or title, "body": "", "url": url, "group": group, "kind": kind, "publisher": "",
                "published": "", "retrieved": "", "file": "", "call": "", "cites": {}}

    def saved(body, title):
        key = "document:" + body
        if key not in documents:
            page = wiki.pages.get(body)
            first = lambda prop: str(wiki.first(body, prop) or "") if page else ""
            url, publisher_url = safe_url(first("sourceUrl")), safe_url(first("publisherUrl"))
            documents[key] = {**blank(key, page["title"] if page else title or "Untitled",
                                      "saved" if page else "unresolved",
                                      provenance.family(first("publisher"), url or publisher_url) or kinds.label(wiki.root, kinds.of(wiki.root, hints(wiki, body, page) if page else {})),
                                      url),
                              "body": body if page else "", "publisher": first("publisher"),
                              "published": first("publishedAt") or first("publicationDate"), "retrieved": first("retrievedAt"),
                              "file": first("fileName"), "call": first("accessNumber"), "mime": first("mimeType"),
                              "schema": page["schema"] if page else ""}
        return key

    def linked(raw):
        url = safe_url(raw)
        if url and len(by_url.get(url, [])) == 1:
            body = by_url[url][0]
            return saved(body, wiki.pages[body]["title"])
        key = "url:" + str(raw)
        if key not in documents:
            parts = urlsplit(url) if url else None
            title = unquote(parts.path.rstrip("/").rsplit("/", 1)[-1]).replace("_", " ").replace("-", " ") if parts else str(raw)
            documents[key] = blank(key, title or provenance.origin(url), "link",
                                   provenance.family("", url) or "Unlinked", url)
        return key

    for body in sorted(wiki.listed):
        page = wiki.pages[body]
        cited, missing, wikipedia, wikidata = set(), set(), set(), set()
        says = defaultdict(list)                          # citation number -> what the relationships it backs say
        for r in page["relations"]:
            for n in r.get("cites") or ():
                other = wiki.title(r["other"]) if r.get("other") else r.get("name") or ""
                says[n].append(f"{r['verb']} {other}".strip())
        for n, citation in enumerate(page.get("citations") or []):
            record = citation.get("record") or f"{body}#{n}"
            origins = provenance._origins(citation, wiki.pages)
            if origins == ["unsourced"]:
                missing.add(record)
            else:
                cited.add(record)
                if all(provenance.is_wiki(o) for o in origins):
                    wikipedia.add(record)
                    if all(provenance.is_wikidata(o) for o in origins):
                        wikidata.add(record)
            at = {}
            for d in citation.get("docs") or []:
                key = saved(d["h"], d.get("title")) if d.get("h") else None
                if not key:
                    key = "unresolved:" + str(d.get("title") or "Untitled")
                    documents.setdefault(key, blank(key, d.get("title") or "Untitled", "unresolved", "Unresolved"))
                at[key] = d.get("at") or ""
            for url in citation.get("urls") or []:
                at.setdefault(linked(url), "")
            first = next((l.strip() for l in citations.shown_quote(citation.get("quote")).splitlines() if l.strip()), "")
            what = "; ".join(dict.fromkeys(says.get(citation.get("n"), []))) or \
                (schema_label(wiki, citation.get("schema")) + " record")
            for key, where in at.items():                 # one citation per record, with every entry it backs
                c = documents[key]["cites"].setdefault(record, {"es": [], "what": what, "at": where, "q": first})
                if body not in c["es"]:
                    c["es"].append(body)
        entries[body] = {
            "id": body, "title": page["title"], "kind": wiki.type_label(page["schema"]), "missing": len(missing),
            "records": len(cited | missing), "coverage": "wikidata" if cited and cited == wikidata else "wiki" if cited and cited == wikipedia else "other" if cited else "none",
        }
    title = lambda b: entries[b]["title"].casefold()
    for doc in documents.values():
        doc["wp"] = is_wikipedia(doc)                  # B98: the one fact Settings > Wikipedia hides by
        for c in doc["cites"].values():
            c["es"].sort(key=title)
        doc["cites"] = sorted(doc["cites"].values(), key=lambda c: (title(c["es"][0]), c["at"], c["what"]))
        doc["entries"] = sorted({b for c in doc["cites"] for b in c["es"]}, key=title)
    return {"documents": list(documents.values()), "entries": list(entries.values())}


def schema_label(wiki, name) -> str:
    return wiki.type_label(name) if name else "A"


def _host(url) -> str:
    return (urlsplit(url).hostname or "").lower() if url else ""


def _ext(d) -> str:
    for name in (d.get("file"), urlsplit(d.get("url") or "").path):
        tail = (name or "").rsplit(".", 1)
        if len(tail) == 2 and 0 < len(tail[1]) <= 5:
            return tail[1].lower()
    return ""


def _is(d, *names) -> bool:
    return any(schema.is_a(d.get("schema") or "", n) for n in names) if d.get("schema") else False


def _mime(d, *starts) -> bool:
    return (d.get("mime") or "").lower().startswith(starts)


# One row per tag a source can carry: (key, icon, label, tooltip, detector, link). The detector sees the document row
# (schema, mime, file, url); `link` is where the tag goes: the source's URL, its entry page, or nowhere.
TAGS = [
    ("wikipedia", "wiki-w", "Wikipedia", "Wikipedia article", lambda d: _host(d["url"]).endswith("wikipedia.org"), "url"),
    ("pdf", "file-pdf", "PDF", "PDF file", lambda d: _mime(d, "application/pdf") or _ext(d) == "pdf", "page"),
    ("document", "file-text", "Document", "Document",
     lambda d: d.get("schema") == "Document" or _mime(d, "text/plain", "application/msword", "application/vnd.openxml")
     or _ext(d) in ("doc", "docx", "odt", "rtf", "txt"), "page"),
    ("image", "image", "Image", "Image", lambda d: _is(d, "Image") or _mime(d, "image/") or _ext(d) in ("png", "jpg", "jpeg", "gif", "webp", "tif", "tiff"), "page"),
    ("video", "video", "Video", "Video", lambda d: _is(d, "Video") or _mime(d, "video/") or _ext(d) in ("mp4", "mov", "webm", "mkv", "avi"), "page"),
    ("audio", "music", "Audio", "Audio", lambda d: _is(d, "Audio") or _mime(d, "audio/") or _ext(d) in ("mp3", "wav", "ogg", "flac", "m4a"), "page"),
    ("dataset", "table", "Dataset", "Dataset", lambda d: _is(d, "Table", "Dataset") or _mime(d, "text/csv", "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheet")
     or _ext(d) in ("csv", "tsv", "xls", "xlsx", "ods", "json"), "page"),
    ("web", "globe", "Web page", "Web page",
     lambda d: bool(d["url"]) and not _host(d["url"]).endswith("wikipedia.org") and not _ext(d) in ("pdf", "png", "jpg", "jpeg", "gif", "mp4", "mp3", "csv", "xlsx")
     and (d.get("kind") == "link" or _is(d, "Article", "Page", "Pages")), "url"),
]


def tags(d) -> list:
    """The tags one source row earns, as {key, icon, label, tip, link}; `link` is "url", "page" or "" (resolved by `render`)."""
    got = [dict(key=k, icon=i, label=l, tip=t, link=lk) for k, i, l, t, test, lk in TAGS if test({"url": "", **d})]
    if any(t["key"] == "wikipedia" for t in got):        # the W already says what it is: an article
        got = [t for t in got if t["key"] not in ("document", "web")]
    return got


def wikipedia_entry(wiki, body) -> bool:
    """True when an entry's own source is a Wikipedia page: the W says what it is, so it is not also an Article."""
    return _host(safe_url(wiki.first(body, "sourceUrl"))).endswith("wikipedia.org")


def type_html(wiki, bodies) -> str:
    """The Collections card's type chips for the entries a source backs (a Wikipedia page shows the W, not Article)."""
    from collections import Counter
    from html import escape as esc
    kinds = Counter("wikipedia" if wikipedia_entry(wiki, b) else wiki.pages[b]["schema"] for b in bodies if b in wiki.pages)
    out = []
    for k, n in kinds.most_common():
        if k == "wikipedia":
            icon, label = "wiki-w", "Wikipedia"
        else:
            icon, label = icons.token(k) or icons.PLACEHOLDER, wiki.type_label(k, plural=n != 1)
        out.append(f"<span class='srcs-tag col-type' title='{esc(label, quote=True)}'>{icons.svg(wiki.root, icon, 13)}"
                   + ("" if k == "wikipedia" else f"<span>{esc(label)}</span>") + f"<b>{n:,}</b></span>")
    return "".join(out)


def tag_html(wiki, d, href) -> str:
    from html import escape as esc
    out = []
    for t in tags(d):
        target = d["url"] if t["link"] == "url" else href if t["link"] == "page" else ""
        tip = esc(f"{t['tip']}" + (f": {d['url']}" if d.get("url") else ""), quote=True)
        body = icons.svg(wiki.root, t['icon'], 13) + ("" if t["key"] == "wikipedia" else f"<span>{esc(t['label'])}</span>")
        out.append(f"<a class=srcs-tag href='{esc(target, quote=True)}' title='{tip}'>{body}</a>" if target
                   else f"<span class=srcs-tag title='{tip}'>{body}</span>")
    return "".join(out)


def render(wiki, links):
    data = wiki.source_catalog
    data = {
        "documents": [{**d, "href": (h := links.page(d["body"]) if d["body"] else ""), "tags": tag_html(wiki, d, h), "types": "" if _host(d["url"]).endswith("wikipedia.org") else type_html(wiki, d.get("entries") or [])} for d in data["documents"]],
        "entries": [{**entry, "href": links.page(entry["id"])} for entry in data["entries"]],
    }
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    return ("<section class=srcs id=source-browser aria-label=Sources>"
            "<div class=srcs-bar><div class=seg role=tablist id=source-tabs></div>"
            "<input id=source-search type=search placeholder='Find a source or entry' aria-label='Find a source or entry' autocomplete=off></div>"
            "<div id=source-list></div>"
            "<noscript><p>Sources need JavaScript.</p></noscript>"
            f"<script type=application/json id=source-data>{payload}</script>"
            f"{assets.tag('sources.js')}</section>")


# ---- a source as a reader meets it: the cite template on an entry's References, and the source's own page

from hydra.sources.sourcetitle import clean as _clean_title

READER = ("title", "author", "publisher", "publishedAt", "sourceUrl", "summary", "language", "keywords", "duration",
          "pictured", "accessNumber")
MACHINE = (("contentHash", "Checksum"), ("fileSize", "Size"), ("mimeType", "MIME type"), ("fileName", "File name"),
           ("processingAgent", "Read by"), ("processingStatus", "Processing"), ("processingError", "Processing error"),
           ("retrievedAt", "Retrieved"))
KIND_LABEL = {"pdf": "PDF", "document": "Document", "image": "Image", "video": "Video", "audio": "Audio",
              "dataset": "Dataset", "web": "Web page", "wikipedia": "Wikipedia"}
ID_TITLE = re.compile(r"(?:doc|src)-[a-z0-9]+")
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def is_source(p) -> bool:
    return schema.is_a(p["schema"], "Document")


def day(s) -> str:
    """1987-10-30 -> 30 Oct 1987; 1987-10 -> Oct 1987; anything else as written."""
    m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?(?:[T ].*)?", str(s or "").strip())
    if not m or (m.group(2) and not 1 <= int(m.group(2)) <= 12):
        return str(s or "").strip()
    y, mo, d = m.groups()
    return " ".join(x for x in (str(int(d)) if d else "", _MONTHS[int(mo) - 1] if mo else "", y) if x)


def _claims(wiki) -> dict:
    """{entity: {prop: [values]}} for the properties a source is described by, read once from the build's claims:
    the infobox leaves out a summary, and FollowTheMoney hides the processing fields."""
    if not hasattr(wiki, "_source_claims"):
        want = {*READER, *(k for k, _ in MACHINE), "importKey"}      # importKey: documentspage.py names the source's archive app from it
        out: dict = {}
        for c in resources.read_jsonl(wiki.root / layout.CLAIMS_JSONL):
            if c.get("prop") in want and c.get("value") not in (None, ""):
                vals = out.setdefault(c.get("entity"), {}).setdefault(c["prop"], [])
                if str(c["value"]) not in vals:
                    vals.append(str(c["value"]))
        wiki._source_claims = out
    return wiki._source_claims


def values(wiki, body, prop) -> list[str]:
    for m in (wiki.pages.get(body) or {}).get("members") or ():
        got = _claims(wiki).get(m.split("/", 1)[-1], {}).get(prop)
        if got:
            return got
    for box in (wiki.pages.get(body) or {}).get("infobox") or []:       # no claims file: what the page shows
        if box["prop"] == prop:
            return [str(v.get("value") or (wiki.title(v["h"]) if v.get("h") else "")) for v in box["values"]
                    if v.get("value") or v.get("h")]
    if prop == "summary":
        return list((wiki.pages.get(body) or {}).get("lead") or [])[:1]
    return []


def fields(wiki, body) -> dict:
    """A kept source's reader fields (and its machine ones under `file`), as one dict of strings; lists joined."""
    one = lambda prop: "; ".join(values(wiki, body, prop))
    page = wiki.pages.get(body) or {}
    d = {k: one(k) for k in READER}
    d["title"] = d["title"] if d["title"] and not ID_TITLE.fullmatch(d["title"]) else ""    # an id is not a title
    d["title"] = _clean_title(d["title"]) or d["title"][:140]                              # no scraped icon and menu words
    d["url"] = safe_url((values(wiki, body, "sourceUrl") or [""])[0])
    d["file"] = {k: one(k) for k, _ in MACHINE}
    d["schema"] = page.get("schema") or ""
    if d["pictured"]:
        d["pictured"] = "; ".join(wiki.title(h) if h in wiki.pages else h for h in values(wiki, body, "pictured"))
    return d


def kind_of(d) -> dict | None:
    """The first tag a source row earns: {key, icon, label}; None when it earns none."""
    row = {"url": d.get("url") or "", "schema": d.get("schema") or "", "mime": (d.get("file") or {}).get("mimeType", "") if isinstance(d.get("file"), dict) else d.get("mime", ""),
           "file": (d.get("file") or {}).get("fileName", "") if isinstance(d.get("file"), dict) else d.get("file", ""), "kind": d.get("kind", "")}
    got = tags(row)
    return got[0] if got else None


def kind_icon(wiki, d, size=14) -> str:
    k = kind_of(d)
    return icons.svg(wiki.root, k["icon"] if k else "file-text", size)


def cite_html(wiki, L, d, at="") -> str:
    """One reference as Wikipedia's cite templates read: icon, Author. "Title." Publisher, date. p. 23. Retrieved date.
    `d` is `fields()` plus `body` (its page, or "" when it has none) and `title`; `at` the place in it."""
    from html import escape as e
    title = e(d["title"] or (urlsplit(d["url"]).hostname if d.get("url") else "") or "Untitled")
    href = L.page(d["body"]) if d.get("body") else d.get("url") or ""
    name = f"<a href='{e(href, quote=True)}'{'' if d.get('body') else ' rel=noreferrer'}>{title}</a>" if href else title
    head = f"{e(d['author'])}. " if d.get("author") else ""
    pub = ", ".join(x for x in (f"<i>{e(d['publisher'])}</i>" if d.get("publisher") else "", e(day(d.get("publishedAt")))) if x)
    got = (d.get("file") or {}).get("retrievedAt", "") if isinstance(d.get("file"), dict) else ""
    tail = " ".join(x for x in (f"{pub}." if pub else "", f"{e(at)}." if at else "", f"Retrieved {e(day(got))}." if got else "") if x)
    ext = (f" <a class=ext href='{e(d['url'], quote=True)}' rel=noreferrer title='Open the original'>{icons.svg(wiki.root, 'link', 12)}</a>"
           if d.get("url") and d.get("body") else "")
    return f"<span class=cite>{kind_icon(wiki, d)}<span>{head}“{name}{'' if title.endswith(('.', '?', '!')) else '.'}” {tail}{ext}</span></span>"


def card_html(wiki, d, facts=()) -> str:
    """A kept source's catalogue card (kind, who and when, link, summary, rows). `facts`: (label, html) rows to add; given
    them, the author, publisher, date and language are rows too, each named (the Documents page's Local tab)."""
    from html import escape as e
    k = kind_of(d)
    meta = [x for x in (d["author"], d["publisher"], day(d["publishedAt"]), d["language"]) if x]
    rows = []
    if facts:
        rows = [(a, e(b)) for a, b in (("Author", d["author"]), ("Publisher", d["publisher"]), ("Published", day(d["publishedAt"])),
                                       ("Language", d["language"])) if b]
        meta = []
    if d["accessNumber"]:
        rows.append(("Call number", e(d["accessNumber"])))
    if d["duration"]:
        rows.append(("Duration", e(d["duration"])))
    if d["pictured"]:
        rows.append(("Pictured", e(d["pictured"])))
    if d["keywords"]:
        rows.append(("Keywords", "".join(f"<span class=srcs-tag>{e(x.strip())}</span>" for x in d["keywords"].split(";") if x.strip())))
    link = (f"<p class=sc-link><a href='{e(d['url'], quote=True)}' rel=noreferrer>{icons.svg(wiki.root, 'link', 14)}"
            f"<span>{e(urlsplit(d['url']).hostname or d['url'])}</span></a></p>") if d["url"] else ""
    rows += list(facts)
    summary = f"<div class=sc-sum><b>Summary</b><p>{e(d['summary'])}</p></div>" if d["summary"] else ""
    table = f"<dl class=sc-rows>{''.join(f'<dt>{a}</dt><dd>{b}</dd>' for a, b in rows)}</dl>" if rows else ""
    return ("<section class=src-card>"
            f"<div class=sc-kind>{kind_icon(wiki, d, 16)}<span>{e(k['label'] if k else 'Source')}</span></div>"
            + (f"<p class=sc-by>{' · '.join(e(x) for x in meta)}</p>" if meta else "") + link
            + (table + summary if facts else summary + table) + "</section>")


def source_page(wiki, L, p) -> str:
    """The page of a kept source: a catalogue card, then what cites it, entity by entity; the machine fields in a
    folded File block, in Editor view only."""
    from html import escape as e
    body = p["body"]
    d = fields(wiki, body)
    card = card_html(wiki, d)
    cat = next((x for x in wiki.source_catalog["documents"] if x["body"] == body), None)
    by: dict[str, list] = {}
    for c in (cat or {}).get("cites") or []:
        for b in c["es"]:
            by.setdefault(b, []).append(c)
    cited = ""
    if by:
        items = []
        for b in sorted(by, key=lambda b: wiki.title(b).casefold()):
            lines = "".join(
                f"<li>{'' if c['what'].endswith(' record') else e(c['what'])}"
                + (f" <span class=at>{e(c['at'])}</span>" if c["at"] else "")
                + (f"<q>{e(c['q'])}</q>" if c["q"] else "") + "</li>"
                for c in by[b] if not c["what"].endswith(" record") or c["at"] or c["q"])
            items.append(f"<li><a href='{L.page(b)}'>{e(wiki.title(b))}</a>{f'<ul>{lines}</ul>' if lines else ''}</li>")
        cited = f"<h2>Cited by</h2><ul class=src-cited>{''.join(items)}</ul>"
    machine = [(lab, d["file"][key]) for key, lab in MACHINE if d["file"].get(key)]
    file = ("<details class='src-file m-only'><summary>File</summary><dl>"
            + "".join(f"<dt>{e(a)}</dt><dd>{e(b)}</dd>" for a, b in machine) + "</dl></details>") if machine else ""
    head = d["title"] or (urlsplit(d["url"]).hostname if d["url"] else "") or "Untitled source"
    return f"<h1>{e(head)}</h1>{card}{cited}{file}"
