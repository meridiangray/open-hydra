"""domainspage.py — the Rolodex page (the address stays /domains): every listed entry, filtered by facets (facets.py), as cards or rows.

OR within a facet, AND across; each facet's counts are for the other choices made (its own left out); a name
search; sort and group by any shown facet. The state is kept in the address (#…), so a filtered view can be
linked. Drawn by assets/domains.js from the data this page carries."""
from __future__ import annotations

import json

from hydra.wiki.views import geomap, radial, pagectx, viewside
from hydra.wiki.pages import facets
from hydra.wiki.look import assets, icons, rarity
from hydra.wiki.links import Links


def model(wiki, L) -> dict:
    got = getattr(wiki, "_facets", None)
    if got is None:                                    # once per wiki: the wiki is made afresh after every rebuild
        got = wiki._facets = facets.compute(wiki)
    svg = lambda name: icons.svg(wiki.root, name, 16) if name else ""
    role_icons = {}
    try:
        c = pagectx.Ctx(wiki, Links(static=False), None)
        role_icons = {r.get("label") or k: svg(r.get("icon") or "") for k, r in c.reg.badges.rules.items()}
    except Exception:
        pass
    fs = [{**f, "svg": svg(f["icon"]), **({"vicons": role_icons} if f["key"] == "role" else {})} for f in got["facets"]]
    ents, marks, rs = [], {}, rarity.resolver(wiki)
    for e in got["entities"]:
        p = wiki.pages[e["b"]]
        im = [m for m in pagectx.images(p) if m["kind"] in ("portrait", "logo")]
        r = rs.of(e["b"])
        if r:                                          # the mark once per level and icon; each entry carries its key and its hover
            key = f"{r['level']}:{r['icon']}"
            marks.setdefault(key, rarity.mark(wiki, r, 14, title=False))
        ents.append({**e, "href": L.page(e["b"]), **({"img": L.asset(im[0]["path"])} if im else {}),
                     **({"r": [key, rs.title(r)]} if r else {})})
    go = {"radial": L.radial("ZZBODYZZ"), "chart": L.chart("ZZBODYZZ"), "graph": L.graph("ZZBODYZZ"), "org": L.org("ZZBODYZZ"), "map": L.map("ZZBODYZZ")}
    go = {k: v.replace("ZZBODYZZ", "{}") for k, v in go.items() if v}
    on = {}                                            # the charts that hold an entry: r radial and graph, o org chart, m atlas
    for e in ents:
        b = e["b"]
        f = ("r" if b in wiki.listed else "") + ("o" if b in wiki.on_org else "") + ("m" if "map" in go and geomap.placed(wiki, b) else "")
        if f:
            on[b] = f
    ti = {}                                            # a type's icon, for an entry with no picture
    for b in (e["b"] for e in ents):
        sc = wiki.pages[b]["schema"]
        ti.setdefault(wiki.type_label(sc), svg(icons.token(sc) or icons.PLACEHOLDER))
    ic = {n: svg(n) for n in ("wiki-w", "chart-donut-3", "affiliate", "sitemap", "map-pin", "x")}
    of, names = radial.memberships(wiki)               # the rail's Types, Collections and Groups
    nodes = {e["b"]: {"t": e["t"], "s": wiki.pages[e["b"]]["schema"], "k": wiki.type_label(wiki.pages[e["b"]]["schema"]), **of(e["b"])} for e in ents}
    return {"nodes": nodes, "sets": names(), "facets": fs, "entities": ents, "go": go, "on": on, "ti": ti, "ic": ic, "rar": marks, "live": not L.static}


def render(wiki, L) -> str:
    m = model(wiki, L)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", r"<\/")
    return ("<h1>Rolodex</h1><div class='dm-wrap vwrap'><section class='panel dm-main vstage' data-act-stage><div class=dm-bar id=dm-bar></div>"
            "<div id=dm-list></div><div class=dm-more><button type=button class=dm-clear id=dm-more hidden>More</button></div></section>"
            + viewside.html() + "</div>"
            + viewside.script(wiki, L, [e["b"] for e in m["entities"]], "domains")
            + f"<script type=application/json id=dm-data>{data}</script>{assets.tag('domains.js')}")
