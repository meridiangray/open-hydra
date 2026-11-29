"""sourcespage.py — the Sources page in the Collections pattern (owner, 2026-11-19; the draft was
hydra-docs/previews/redesigns/sources-v4): the sources grouped by where they come from (an outlet: the publisher, else the
site; Wikipedia is one), each outlet one line that unrolls its articles, the entries they support and its evidence; a rail
of the kinds of source (web pages, documents, photos, videos, encyclopedias) and the gaps (entries citing nothing,
entries citing Wikipedia alone or Wikidata alone); a side panel for the outlet or the article picked.

Only what the archive records: an outlet's logo is the logo of the organisation of that name when the archive keeps one,
else its initials; an author is a source's recorded author, with a face when the archive has a portrait of them. No line
counts "articles" or "journalists": a source is not always an article, nor its author a journalist (owner, 2026-11-21: the
Pollard source is a CIA report).

    model(wiki, L) -> {docs: [...], gaps: {nothing, wikipedia, wikidata}, entries}
    render(wiki, L) -> the page's inner HTML (assets/sourcespage.js draws it)
"""
from __future__ import annotations

import json
from collections import Counter

from hydra.sources import provenance
from hydra.wiki.views import pagectx, viewside
from hydra.wiki.pages import sourcebrowser as S
from hydra.wiki.look import assets, icons

KINDS = (("all", "All", "layers"), ("web", "Web pages", "globe"), ("document", "Documents", "file-text"), ("photo", "Photos", "image"),
         ("video", "Videos", "video"), ("encyclopedia", "Encyclopedias", "book-open"), ("database", "Databases", "tabler-database"), ("unresolved", "Unresolved", "circle-dashed"))


def _kind(d, group: str) -> str:
    mime, sch = d.get("mime") or "", d.get("schema") or ""
    if group == "Wikipedia":
        return "encyclopedia"
    if _wikidata(d, group):
        return "database"
    if group.startswith("Unresolved") or d.get("kind") == "unresolved":
        return "unresolved"
    if mime.startswith("image/") or sch == "Image":
        return "photo"
    if mime.startswith("video/") or sch == "Video":
        return "video"
    return "document" if d.get("file") else "web"


def _wikidata(d, group: str) -> bool:
    """Wikidata is structured data, a source of its own: its URL, or a kept document it publishes"""
    return provenance.is_wikidata(provenance.origin(d.get("url") or "")) or provenance.is_wikidata(provenance.family("", group))         or (d.get("publisher") or "").strip().lower() in ("wikidata", "wikidata.org", "www.wikidata.org")


def _host(url) -> str:
    return (url.split("/")[2] if url and "//" in url else "").lower().removeprefix("www.")


def model(wiki, L) -> dict:
    cat = wiki.source_catalog
    by_title = {}
    for b, p in wiki.pages.items():
        by_title.setdefault(p.get("title") or "", b)

    def face(name, kinds):
        """the picture of the page of that name, when the archive keeps one of these kinds"""
        b = by_title.get(name)
        im = next((m for m in pagectx.images(wiki.pages[b]) if m["kind"] in kinds), None) if b else None
        return L.asset(im["path"]) if im else None

    kind = lambda b: wiki.type_label(wiki.pages[b]["schema"], plural=True)
    docs, faces = [], {}
    for d in cat["documents"]:
        cites = d.get("cites") or []
        ents = sorted({b for c in cites for b in c.get("es") or () if b in wiki.pages}, key=lambda b: wiki.title(b).casefold())
        group = d.get("group") or ""
        url = S.safe_url(d.get("url"))
        pub = (d.get("publisher") or "").strip()
        cls = _kind(d, group)
        outlet = "Wikipedia" if group == "Wikipedia" else "Wikidata" if cls == "database" else (pub.lower().removeprefix("www.") if "." in pub and " " not in pub else pub) \
            or _host(url) or ("Unresolved" if group.startswith("Unresolved") else group) or "Unknown"
        author = ", ".join(S.values(wiki, d["body"], "author")) if d.get("body") else ""
        if author and author not in faces:
            faces[author] = face(author, ("portrait",))
        if outlet not in faces:
            faces[outlet] = face(outlet, ("logo",))
        types = Counter(kind(b) for b in ents)
        docs.append({"cls": cls, "iswp": bool(d.get("wp")), "outlet": outlet, "group": "Encyclopedias" if group == "Wikipedia" else "Databases" if cls == "database" else
                     "Unresolved" if group.startswith("Unresolved") else "News and web",
                     "author": author, "t": d.get("title") or url or d["id"],
                     "href": L.page(d["body"]) if d.get("body") else "", "url": url,
                     "published": d.get("published") or "", "retrieved": d.get("retrieved") or "", "file": bool(d.get("file")),
                     "n": len(cites), "quoted": sum(1 for c in cites if c.get("q")), "located": sum(1 for c in cites if c.get("at")),
                     "types": types.most_common(),
                     "ents": [[t, [[wiki.title(b), L.page(b), b] for b in ents if kind(b) == t]] for t, _ in types.most_common()],
                     "quotes": [{"q": c["q"], "what": c.get("what") or ""} for c in cites if c.get("q")][:3]})
    docs.sort(key=lambda x: (-x["n"], x["t"].casefold()))
    row = lambda e: [e["title"], L.page(e["id"]), e["id"]]
    gaps = {"nothing": sorted((row(e) for e in cat["entries"] if e.get("coverage") == "none"), key=lambda r: r[0].casefold()),
            "wikipedia": sorted((row(e) for e in cat["entries"] if e.get("coverage") == "wiki"), key=lambda r: r[0].casefold()),
            "wikidata": sorted((row(e) for e in cat["entries"] if e.get("coverage") == "wikidata"), key=lambda r: r[0].casefold())}
    return {"docs": docs, "gaps": gaps, "entries": len(cat["entries"]), "faces": {k: v for k, v in faces.items() if v}}


def render(wiki, L) -> str:
    m = model(wiki, L)
    m["kinds"] = [[k, label, icons.svg(wiki.root, ic, 15)] for k, label, ic in KINDS]
    m["icons"] = {k: icons.svg(wiki.root, k, 15) for k in ("x", "book-open", "link", "globe")}
    rail = viewside.nodes(wiki, [r[2] for d in m["docs"] for _, rows in d["ents"] for r in rows] + [r[2] for rows in m["gaps"].values() for r in rows])
    m.update(rail)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return ("<h1>Sources</h1>"
            "<div class='sp sp-wrap vwrap'><nav class=sp-rail id=sp-rail aria-label='Show'></nav>"          # B105: the filter row sits over the list, so the column starts at the page's top like Collections'
            "<div class='panel sp-list' id=sp-list data-act-stage></div>" + viewside.html(page=True) + "</div>"
            + viewside.script(wiki, L, list(rail["nodes"]), "sources")
            + f"<script type=application/json id=sp-data>{data}</script>{assets.tag('sourcespage.js')}")
