"""documentspage.py — the Documents page (B70, slice 1): the local sources as a list by kind, and a workbench for the one
picked: its Local tab, with the catalogue card on the right when hydra's record carries catalogue fields (else the plain
Local facts). A Wikipedia source has no card: its Retrieve button (a click, never on open) brings the article in. The Text,
Records, Quoted and Review steps come in later slices. assets/documents.js draws it.

    model(wiki, L) -> {docs: [...], kinds: [...]}
    render(wiki, L) -> the page's inner HTML
    retrieve(wiki, body) -> {html, local}: Wikipedia's article for that source, fetched now and kept (pages/wikipull.py); local: the entity's own sections (B127)
    start(wiki, body) -> {job}, poll(job) -> {state, done, total, html?, error?}: the same in the background, for the progress ring (B124)
    text(wiki, body) -> {text, pages, marks, records}: the Text step's kept text with its cited quotes placed (GET /documents/text)
"""
from __future__ import annotations

import bisect
import json
import os
import re
import threading
import uuid
from html import escape as e
from urllib.parse import quote, urlsplit

from hydra.api import sources as kept
from hydra.api.errors import IngestError
from hydra.archive import resources
from hydra.archive.history import found
from hydra.schema import loader as schema
from hydra.sources import kinds, provenance
from hydra.universe import hid
from hydra.wiki.look import assets, icons
from hydra.wiki.pages import libraryconf, sourcebrowser as S, wikipull
from hydra.wiki.links import Links
from hydra.wiki.views import cardcfg, methods, pagectx, viewside

STEPS = ("Local", "Text", "Records", "Quoted", "Review")
CATALOGUE = ("sourceKind", "summary", "keywords", "accessNumber")      # what Apollo's accepted catalogue writes into the record


def _icon(wiki, key: str, size: int = 16) -> str:
    name = (kinds.load(wiki.root).get(key) or {}).get("icon") or ""
    return (icons.svg(wiki.root, "tabler:" + name, size) if name else "") or icons.svg(wiki.root, "file-text", size)


def _size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit == "bytes" else f"{n:,.1f} {unit}"
        n /= 1024
    return ""


def _format(d) -> str:
    f = d["file"]
    ext = (f.get("fileName") or "").rsplit(".", 1)[-1].upper() if "." in (f.get("fileName") or "") else ""
    return ext or (f.get("mimeType") or "")


def _plain(facts) -> str:
    return f"<section class=src-card><dl class=sc-rows>{''.join(f'<dt>{a}</dt><dd>{b}</dd>' for a, b in facts)}</dl></section>"


def _wiki(d, key: str = "") -> str:
    """"wikipedia" or "wikidata" for those sources (they get no card), else ""."""
    o = provenance.origin(d["url"]) if d["url"] else ""
    return "wikidata" if provenance.is_wikidata(o) else "wikipedia" if o == "wikipedia.org" or key == "wiki" else ""


# B77: the archive app a source belongs to: (name, Tabler icon). The key a connector wrote (scribble-zero importKey) names the app;
# without one the kind does (paper -> Zotero, book -> Calibre, web page -> ArchiveBox, video -> Tube Archivist, photo -> none yet).
APPS = {"zotero": ("Zotero", "school"), "calibre": ("Calibre", "books"), "archivebox": ("ArchiveBox", "archive"),
        "tube": ("Tube Archivist", "movie"), "photo": ("Photos", "photo")}
BY_KIND = {"article": "zotero", "book": "calibre", "web": "archivebox", "wiki": "archivebox", "video": "tube", "image": "photo"}


def _base(env: str) -> str:
    """The address the person configured for an app (the environment name Hydra's importers read), http(s) only; else ""."""
    v = (os.environ.get(env) or "").strip().rstrip("/")
    s = urlsplit(v)
    return v if s.scheme in ("http", "https") and s.hostname and not s.username and not s.password else ""


def app_of(keys, kind: str) -> dict:
    """The source's archive-app button: {k, n, href, why}; href "" when it cannot open (why says so in a few words), {} for no button."""
    key = next((k for k in keys if re.match(r"(zotero|calibre|archivebox|video):", k)), "")
    app = key.split(":", 1)[0].replace("video", "tube") if key else BY_KIND.get(kind, "")
    if not app:
        return {}
    name = APPS[app][0]
    out = {"k": app, "n": name, "href": "", "why": f"Not in {name}"}
    rest = key.split(":", 1)[1] if key else ""
    if app == "photo":
        out["why"] = "No photo app yet"
    elif app == "zotero" and rest:
        grp = re.fullmatch(r"g(\d+)/(\w+)", rest)
        out["href"] = f"zotero://select/groups/{grp[1]}/items/{grp[2]}" if grp else f"zotero://select/library/items/{quote(rest)}"
    elif app == "calibre" and rest:
        lib = re.sub(r"\W", "_", os.path.basename((os.environ.get("HYDRA_CALIBRE_LIBRARY") or "").rstrip("/\\"))) or libraryconf.library_name()   # B137: else the running library's own name
        book = rest.rpartition("/")[2]
        if not lib:
            out["why"] = "No Calibre library set"
        elif book.isdigit():
            out["href"] = f"calibre://show-book/{lib}/{book}"
    elif app == "archivebox" and rest:
        base = _base("HYDRA_ARCHIVEBOX_URL")
        out["href"], out["why"] = (f"{base}/archive/{quote(rest)}/index.html", "") if base else ("", "No ArchiveBox address set")
    elif app == "tube" and rest:
        base = _base("HYDRA_VIDEO_URL")
        ext, _, vid = rest.partition(":")
        if not base:
            out["why"] = "No Tube Archivist address set"
        elif ext.lower().startswith("youtube") and vid:
            out["href"] = f"{base}/video/{quote(vid)}/"
    if out["href"]:
        out["why"] = ""
    return out


def _entity(wiki, qid: str) -> str:
    """The body of the entity whose Wikidata key is the one Wikipedia gives this article (its wikibase_item), and no other;
    "" when none or several hold it."""
    found = sorted(b for b, p in wiki.pages.items() if qid and not S.is_source(p)
                   and any(k.get("ns") == "wikidata" and k.get("key") == qid for k in p.get("keys") or ()))
    return found[0] if len(found) == 1 else ""


def _local(wiki, L, qid: str) -> str:
    """Hydra's own card (the entity page's infobox) for that entity; "" when there is none."""
    b = _entity(wiki, qid)
    return methods.infobox(wiki.pages[b], pagectx.Ctx(wiki, L, wiki.pages[b])) if b else ""


def _view(wiki, L, content) -> str:
    """B127, the Local view: the archive's own sections for that entity, drawn by the entity page's own renderers (EntityPages.local_view)."""
    b = _entity(wiki, (content or {}).get("wikidata") or "")
    return wiki.local_view(L, b) if b else ""


def _wp(wiki, L, content) -> str:
    return wikipull.html(content, _local(wiki, L, (content or {}).get("wikidata") or ""), cardcfg.button(wiki.root))


def model(wiki, L) -> dict:
    docs = []
    for c in wiki.source_catalog["documents"]:
        body = c["body"]
        page = wiki.pages.get(body) if body else None
        if not page:
            continue                                                   # a link or an unresolved name is not a kept source
        d = S.fields(wiki, body)
        ents = sorted({b for x in c.get("cites") or [] for b in x["es"] if b in wiki.pages})
        key = kinds.of(wiki.root, S.hints(wiki, body, page))
        f = d["file"]
        facts = [("Kind", e(kinds.label(wiki.root, key)))]
        facts += [(a, e(b)) for a, b in (("File", f.get("fileName")), ("Format", _format(d)), ("Size", _size(f.get("fileSize"))),
                                         ("Retrieved", S.day(f.get("retrievedAt")))) if b]
        if page.get("h"):
            facts.append(("ID", f"<code>{e(hid.display(page['h']))}</code>"))
        wk = _wiki(d, key)
        keys = S.values(wiki, body, "importKey")
        app = app_of(keys, key)
        if not wk and not L.static and not any(re.match(r"(zotero|calibre):", k) for k in keys):     # B137: a source that is in a running library opens there
            hit = libraryconf.find({"title": d["title"] or c["title"]}, S.values(wiki, body, "author"), S.values(wiki, body, "identifiers"))
            if hit:
                app = {"k": hit["app"], "n": APPS[hit["app"]][0], "href": hit["href"], "why": ""}
        if app.get("href") and app.get("k") in ("zotero", "calibre"):
            facts.append(("Library", e(app["n"])))
        got = wikipull.stored(wiki.root, body) if wk == "wikipedia" else None
        has = any(S.values(wiki, body, p) for p in CATALOGUE)
        title = d["title"] or c["title"] or (urlsplit(d["url"]).hostname if d["url"] else "") or "Untitled"
        site = (urlsplit(d["url"]).hostname or "").removeprefix("www.") if d["url"] else ""
        docs.append({"b": body, "t": title, "k": key, "outlet": c["group"] or site, "site": site, "date": S.day(d["publishedAt"]),
                     "sort": d["publishedAt"] or f.get("retrievedAt") or "", "n": len(c.get("cites") or []), "url": d["url"],
                     "wk": wk, "iswp": wk == "wikipedia" or bool(c.get("wp")), "app": app, "photo": app_of([], "image") if wk == "wikipedia" else {}, "pull": wk == "wikipedia" and bool(wikipull.title_of(d["url"])),
                     "wp": _wp(wiki, L, got) if wk == "wikipedia" else "", "local": _view(wiki, L, got) if wk == "wikipedia" else "",
                     "card": "" if wk else S.card_html(wiki, d, facts) if has else _plain(facts), "cat": has and not wk, "ic": _icon(wiki, key, 16),
                     "ents": ents})
    docs.sort(key=lambda x: (x["sort"], x["t"].casefold()), reverse=True)
    present = {d["k"] for d in docs}
    return {"docs": docs, "kinds": [[k, v["label"], _icon(wiki, k, 17)] for k, v in kinds.load(wiki.root).items() if k in present]}


def render(wiki, L) -> str:
    m = model(wiki, L)
    m["all"] = icons.svg(wiki.root, "layers", 17)
    m["steps"] = list(STEPS)
    m["icons"] = {k: icons.svg(wiki.root, k, 15) for k in ("chevron-right", "check", "circle-dashed")}
    m["icons"]["retrieve"] = icons.svg(wiki.root, "tabler:cloud-download", 16)
    m["icons"]["wikipedia"] = icons.svg(wiki.root, "tabler:brand-wikipedia", 16)
    m["icons"]["link"] = icons.svg(wiki.root, "tabler:link", 16)
    m["icons"]["fold"] = icons.svg(wiki.root, "panel-left-close", 16)             # the pair of the right rail's fold button
    m["icons"]["unfold"] = icons.svg(wiki.root, "panel-left-open", 16)
    m["apps"] = {k: icons.svg(wiki.root, "tabler:" + ic, 16) for k, (_, ic) in APPS.items()}
    rail = viewside.nodes(wiki, [b for d in m["docs"] for b in d["ents"]])
    m.update(rail)
    m["trace"] = not L.static                                         # B81: the rail's Trace reads /documents/found, which a static site has not
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return ("<h1>Documents</h1>"
            "<div class='dc dc-wrap vwrap'>"
            "<section class='panel dc-list' aria-label=Sources><div class=dc-head><div class=dc-kinds role=tablist aria-label=Kind></div><button type=button class=dc-fold id=dc-fold aria-controls=dc-rows aria-keyshortcuts='['></button></div><div class=dc-rows id=dc-rows></div></section>"
            "<section class='panel dc-work' id=dc-work aria-label=Document></section>"
            + viewside.html(page=True) + "</div>"
            + viewside.script(wiki, L, list(rail["nodes"]), "documents")
            + f"<script type=application/json id=dc-data>{data}</script>{assets.tag('offsite.js')}{assets.tag('progressring.js')}{assets.tag('doctrace.js')}{assets.tag('documents.js')}{assets.tag('wpcard.js')}{assets.tag('panel.js')}{assets.tag('references.js')}")


def retrieve(wiki, body: str, progress=None) -> dict:
    """The person's click on Retrieve: the source's Wikipedia article, fetched and kept; -> {html}. Raises wikipull.Error.
    `progress(done, total)` hears each step (total None while unknown)."""
    page = wiki.pages.get(body)
    if not page:
        raise wikipull.Error("No such source.")
    url = S.fields(wiki, body)["url"]
    if not wikipull.title_of(url):
        raise wikipull.Error("This source is not a Wikipedia article.")
    L, content = Links(static=False), wikipull.retrieve(wiki.root, body, url, progress=progress)
    return {"html": _wp(wiki, L, content), "local": _view(wiki, L, content)}


_JOBS: dict = {}
_JOBS_LOCK = threading.Lock()


def start(wiki, body: str) -> dict:
    """Retrieve in the background (B124): -> {job}; poll(job) tells how far it is. One job per source at a time."""
    with _JOBS_LOCK:
        for jid, j in _JOBS.items():
            if j["b"] == body and j["state"] == "running":
                return {"job": jid}
        for jid in [k for k, j in _JOBS.items() if j["state"] != "running"][:-8]:      # the last few finished ones stay for a late poll
            del _JOBS[jid]
        jid = uuid.uuid4().hex[:12]
        job = _JOBS[jid] = {"b": body, "state": "running", "done": 0, "total": None}

    def tell(done, total):
        job["done"], job["total"] = done, total

    def run():
        try:
            job.update(retrieve(wiki, body, tell))
            job["state"] = "done"
        except wikipull.Error as x:
            job["error"], job["state"] = str(x), "failed"
        except Exception as x:                                  # a bug must not leave the ring turning for ever
            job["error"], job["state"] = str(x) or "Could not retrieve it.", "failed"
    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def poll(job: str) -> dict:
    """-> {state: running|done|failed, done, total, html?, error?}; {state: failed, error} for a job it does not know."""
    j = _JOBS.get(job)
    if not j:
        return {"state": "failed", "error": "No such job."}
    return {k: j[k] for k in ("state", "done", "total", "html", "local", "error") if k in j}


def _ends(root, ids: set) -> dict:
    """{record id: "source → target"} for the link records among `ids` that have no page of their own (an Ownership, a Payment)."""
    out = {}
    for f in resources.record_files(root)[0]:
        for r in kept.load_records(f):
            if not isinstance(r, dict) or r.get("id") not in ids:
                continue
            edge = next((s["edge"] for n in schema.ancestors(r.get("schema") or "") if (s := schema.SCHEMA.get(n)) and s.get("edge")), None) or {}
            ends = [((r.get("properties") or {}).get(edge.get(k)) or [""])[0] for k in ("source", "target")]
            if all(ends):
                out[r["id"]] = " → ".join(map(str, ends))
    return out


def _sid(wiki, body: str) -> str:
    """The id of the source whose kept text the page `body` stands for, "" when none is kept."""
    return next((m.split("/", 1)[-1] for m in (wiki.pages.get(body) or {}).get("members") or () if kept.text_of(wiki.root, m.split("/", 1)[-1])), "")


def _seen(wiki, body: str) -> dict:
    """{entity body: {at, pdf, label}} for every entity the kept source names (the Trace's set, not only the ones whose records cite it):
    where the document first names it, as the offset of that first quote, the PDF page and the page number printed on it."""
    sid = _sid(wiki, body)
    try:
        rows = found.found(wiki.root, sid)["rows"] if sid else []
    except (IngestError, OSError, ValueError):
        return {}
    labels, first = kept.page_labels_of(wiki.root, sid), {}
    for r in rows:
        b = wiki.body_of_record(r["record"])
        at = r["at"][0] if r["at"] else None
        if b in wiki.pages and (b not in first or (at is not None and (first[b]["at"] is None or at < first[b]["at"]))):
            pdf = int(r["page"]) if str(r.get("page") or "").isdigit() else None
            first[b] = {"at": at, "pdf": pdf, "label": labels.get(pdf)}
    return first


def records(wiki, body: str) -> str:
    """B176, B187: the pills and tables of what one document says (the kinds of entity it names, then the entity page's panel cut to
    the records citing it), built when that document is opened (GET /documents/records). "" for a Wikipedia article, an unknown
    body or a document nothing cites."""
    c = next((c for c in wiki.source_catalog["documents"] if c["body"] == body), None)
    if not c or body not in wiki.pages or _wiki(S.fields(wiki, body), kinds.of(wiki.root, S.hints(wiki, body, wiki.pages[body]))):
        return ""
    ents = sorted({b for x in c.get("cites") or [] for b in x["es"] if b in wiki.pages})
    return wiki.document_views(Links(static=False), body, ents, _seen(wiki, body))


def text(wiki, body: str) -> dict:
    """B82, the Text step: the source's kept text (the text `found` matched its quotes against), its page ranges, and the marks
    (one per placed quote: record, category, [start, end], quieter for a record's further quotes) with the records they name.
    Offsets are UTF-16 units, as the page's script counts them. -> {text, pages, marks, records}. {} text when nothing is kept."""
    sid = _sid(wiki, body)
    if not sid:
        return {"text": "", "pages": [], "marks": [], "records": {}}
    txt = kept.text_of(wiki.root, sid) or ""
    wide = [i for i, ch in enumerate(txt) if ord(ch) > 0xFFFF]
    u = (lambda n: n + bisect.bisect_left(wide, n)) if wide else (lambda n: n)
    marks, recs = [], {}
    for row in found.found(wiki.root, sid)["rows"]:
        if row["placed"] != "quote" or not row["at"]:
            continue
        rid = row["record"]
        if rid not in recs:
            b = wiki.body_of_record(rid)
            recs[rid] = {"t": wiki.title(b) if b else "", "k": row["schema"], "h": Links(static=False).page(b) if b else ""}
        marks.append({"r": rid, "c": row["cat"] or "ent", "s": u(row["at"][0]), "e": u(row["at"][1]), "q": 0, "f": row["field"]})
        marks += [{"r": rid, "c": row["cat"] or "ent", "s": u(x["at"][0]), "e": u(x["at"][1]), "q": 1, "f": row["field"]} for x in row["more"]]
    bare = {r for r, v in recs.items() if not v["t"]}
    for rid, name in (_ends(wiki.root, bare) if bare else {}).items():
        recs[rid]["t"] = name
    marks.sort(key=lambda m: (m["s"], m["q"]))
    pages = [{"p": g["page"], "s": u(g["start"])} for g in kept.page_ranges_of(wiki.root, sid)]
    return {"text": txt, "pages": pages, "marks": marks, "records": recs}
