"""actdata.py — what the action button (assets/act.js) carries on a page that is not a chart: an entry and what can be done
with it, and a quick search for an entry to carry.

    entry(wiki, L, body, here=False) -> {b, t, k, img, face, acts: [{svg, label, href}]}    what can be done to it: Label it on
                                         a live wiki (Rename… and Find an entity… are the button's own)
    charts(wiki, L, body)             -> the icon links at the top right of its page: each chart that holds it, centred on it
    find(wiki, L, q)                  -> [{b, t, k, s, on}]                                  listed entries q may mean (Catalog.search)
    script(wiki, L, body)             -> the <script type=application/json id=act-entry> an entry's page carries

GET /act/entry/<body>.json and /act/find?q= (site.py) answer with them."""
from __future__ import annotations

import json
import urllib.parse

from hydra.wiki.views import pagectx, geomap
from hydra.wiki.look import icons
from hydra.records import entities
from hydra.universe import hid

FIND = 12                                         # entries a search lists


def entry(wiki, L, body: str, here: bool = False) -> dict | None:
    p = wiki.pages.get(body)
    if not p:
        return None
    ic = lambda t: icons.svg(wiki.root, t, 17)
    acts = []                                      # the charts are the page's own shortcuts (charts()), not the ring's
    if not L.static and getattr(wiki, "writable", False):
        acts.append({"svg": ic("tags"), "label": "Label it", "href": "/labelling#sel=" + urllib.parse.quote(body)})
    imgs = pagectx.images(p)
    face = next((m for m in imgs if m["kind"] in ("portrait", "logo")), None)
    return {"b": body, "t": wiki.title(body), "k": wiki.type_label(p["schema"]),
            "img": L.asset(face["path"]) if face else None,
            "face": icons.svg(wiki.root, icons.token(p["schema"]) or icons.PLACEHOLDER, 24), "acts": [a for a in acts if a["svg"]]}


def find(wiki, L, q: str) -> list[dict]:
    """The listed entries `q` may mean, best first: the strict lookup's search (entities.py `Catalog.search`: an exact title
    or alias, a title it begins, a part of one, a close spelling); a plain title search when the catalog cannot be read.
    The right rail's Find (viewside.js) lists them under the view's own; `s` its type, `on` the charts that hold it."""
    raw = (q or "").strip()
    if len(raw) < 2:
        return []
    hits = []
    if raw[:2].upper() == "H-" and hid.is_h(raw):       # an H-ID pasted in, the upper-case display form included
        b = hid.body(raw)
        hits = [b] if b in wiki.listed and b in wiki.pages else []
    try:
        hits += [h.get("body") for h in entities.catalog(wiki.root, build=False).search(raw, limit=FIND * 4)]
        hits = [b for b in dict.fromkeys(hits) if b in wiki.listed and b in wiki.pages]
    except Exception:                                  # no universe build to read: the titles alone
        hits = []
    if not hits:
        k = raw.casefold()
        hits = [b for b in wiki.listed if b in wiki.pages and k in wiki.title(b).casefold()]
        hits.sort(key=lambda b: (not wiki.title(b).casefold().startswith(k), len(wiki.title(b)), wiki.title(b).casefold()))
    out = []
    for b in hits[:FIND]:
        s = wiki.pages[b]["schema"]
        on = ("r" if b in wiki.listed else "") + ("o" if b in wiki.on_org else "") + ("m" if L.map() and geomap.placed(wiki, b) else "")
        out.append({"b": b, "t": wiki.title(b), "k": wiki.type_label(s), "s": s, "on": on})
    return out


def script(wiki, L, body: str) -> str:
    got = entry(wiki, L, body, here=True)
    return ("<script type=application/json id=act-entry>" + json.dumps(got, ensure_ascii=False).replace("</", "<\\/") + "</script>") if got else ""


def charts(wiki, L, body: str) -> str:
    """The charts that hold an entity, as icons at the top right of its page, each opening that chart centred on it."""
    from html import escape as e
    rows = []
    if body in wiki.listed:
        rows.append(("Graph", "affiliate", L.chart(body)))
    if body in wiki.on_org:
        rows.append(("Org Chart", "sitemap", L.org(body)))
    if L.map() and geomap.placed(wiki, body):
        rows.append(("Atlas", "map-2", L.map(body)))
    if body in wiki.listed:
        rows.append(("Timeline", "timeline", L.timeline(body)))
    links = "".join(f"<a href='{e(h, quote=True)}' title='In the {t}' aria-label='In the {t}'>{icons.svg(wiki.root, ic, 17)}</a>"
                    for t, ic, h in rows if h)
    return f"<nav class=e-charts aria-label='In the charts'>{links}</nav>" if links else ""
