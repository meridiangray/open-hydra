"""org.py — the org chart: bodies under the bodies they belong to, each card holding its posts and their holders.

medusa's org chart was a rank canvas over positions.yaml (a card per rank, its members as chips). In hydra the
same questions are answered by things the pages already carry, so this reads those and nothing else:

    where a unit sits      the page's own parent (`parents`, the read's placement: Government > Ministry > ...)
    which posts it has     Position pages whose `organization` names it (the wiki's Positions section)
    who held them, when    the post's tenure edges (roles.TENURE), with the wiki's incumbent rule
    what a post ranks as   the first role badge rule (wiki.yaml `badge_rules:`) its title fits: king, minister...
    people placed under it the read folds holder > post > body to holder > body; a placed person whose
                           post on this card already names them is not repeated

A unit is any listed page that is not a person or a post and sits in a tree or has posts; a person with
entries placed under them (an owner over their companies) is a unit too. `assets/org.js` draws it top down.
"""
from __future__ import annotations

import json

from hydra.wiki.views import facts, pagectx, viewside, viewurl, radial
from hydra.wiki.look import assets, icons
from hydra.wiki.views.radial import ENDED
from hydra.structure import tree
from hydra.universe import layer

HOLDERS = 3                                          # the latest holders a post row shows (org.js); the rest are counted


def _role(reg, title: str) -> str | None:
    """The role badge a post's title earns: the first role rule that fits, as derive() does for a person."""
    b = reg.badges
    if not b.enabled:
        return None
    return b.post_role(title)


def graph(wiki, L, icon, rad: dict | None = None) -> dict:
    """The Links view: the archive's record graph (`tree.archive_graph`, what `hydra-ctl tree
    --format mermaid` draws) on the wiki's pages. {"nodes": {page: {s, k, sub, icon, c, g}},
    "edges": [{a, b, l, k, t}], "sets", "conf"}: `k` is parent (solid, the primary parent), other
    (another parent) or side (sideways); `t` the link's type (Employment, Family...). The filter
    reads what the Radial's does (radial.model): each page's collections `c` and groups `g` as
    indices into `sets`, and wiki.yaml `radial:` for what starts switched off (`conf`).
    Records map to pages by the universe's H table; a link with an end that is not a listed
    page, or with both ends on one page, is left out, and each is kept once. `rad` is radial.model's, when
    the caller has it already (the Graph)."""
    rad = rad or radial.model(wiki, L)
    g = tree.archive_graph(wiki.root)
    page = layer.h_of_records(wiki.root)
    listed, P = wiki.listed, wiki.pages
    at = {n["id"]: page.get(n["id"]) for n in g["nodes"]}
    nodes, edges, seen = {}, [], set()
    for n in g["nodes"]:
        b = at[n["id"]]
        if b in listed and b not in nodes:
            p = P[b]
            sym = next((x for x in p["badges"] if not x.startswith("flag-")), None)
            r = rad["nodes"].get(b) or {}
            nodes[b] = {"s": p["schema"], "k": wiki.type_label(p["schema"]), "sub": "" if n["title"].strip().lower() in ("unit", wiki.type_label(p["schema"]).lower()) else n["title"],
                        "icon": sym and icon("s:" + sym, sym, wiki.type_label(p["schema"])),
                        "c": r.get("c") or [], "g": r.get("g") or []}
    for x in g["edges"]:
        a, b = at.get(x["from"]), at.get(x["to"])
        key = (a, b, x["label"], x["kind"])
        if a in nodes and b in nodes and a != b and key not in seen:
            seen.add(key)
            edges.append({"a": a, "b": b, "l": x["label"], "k": x["kind"], "t": x["via"] or "Other"})
    return {"nodes": nodes, "edges": edges, "sets": rad["sets"], "conf": rad["conf"], "colours": rad["colours"], "order": rad["order"],
            "types": sorted({e[2] for e in rad["edges"]})}      # the Radial's link types, so a type's colour is one


def model(wiki, L) -> dict:
    listed, P = wiki.listed, wiki.pages
    person, post = wiki.reg.roles.PERSON, wiki.reg.roles.POST
    pid = {b: (P[b]["parents"][-1] if P[b]["parents"] and P[b]["parents"][-1] in listed else None) for b in listed}
    kids = {}
    for b, x in pid.items():
        if x and x != b:
            kids.setdefault(x, []).append(b)
    img = lambda b: (lambda m: L.asset(m[0]["path"]) if m else None)(pagectx.images(P[b], small=True))
    former = lambda b: any(wiki.first(b, prop) for prop in ENDED)
    used = {}

    def icon(key, token, label):
        if key not in used:
            used[key] = {"svg": icons.svg(wiki.root, token or "", 14), "label": label}
        return key

    units = {}
    for b in sorted(listed):
        p = P[b]
        if p["schema"] == post or (p["schema"] == person and b not in kids):
            continue
        c, posts = pagectx.Ctx(wiki, L, p), []
        for q in sorted((x for x in wiki.back.get(b, ()) if x in listed and P[x]["schema"] == post), key=wiki.title):
            terms = c.holders(q)
            title = wiki.title(q, qualified=False)
            role = _role(c.reg, title)
            if role:
                r = c.reg.badges.rules[role]
                icon("b:" + role, r.get("icon"), r.get("label") or role)
            people = {}
            for t in terms:
                if t.get("other") in listed:
                    people.setdefault(t["other"], t)      # a person's first term on the post
            last = [t for t in terms if t.get("other") in listed][::-1]          # every term, latest first: the Years filter needs them all
            posts.append({"b": q, "t": title, "role": role and "b:" + role, "n": len(people),
                          "h": [{"b": t["other"], "from": pagectx.year(t.get("startDate") or t.get("date")),
                                 "to": pagectx.year(t.get("endDate")),
                                 "now": t is terms[-1] and c.incumbent(t)} for t in last]})
        if not posts and not pid[b] and b not in kids:
            continue
        sym = next((x for x in p["badges"] if not x.startswith("flag-")), None)
        units[b] = {"s": p["schema"], "k": wiki.type_label(p["schema"]), "posts": posts,
                    "icon": sym and icon("s:" + sym, sym, wiki.type_label(p["schema"]))}
    for b, u in units.items():
        u["pid"] = pid[b] if pid[b] in units else None
        held = {h["b"] for q in u["posts"] for h in q["h"]}
        u["members"] = sorted((k for k in kids.get(b, ()) if k not in units and P[k]["schema"] == person and k not in held),
                              key=wiki.title)
    people = {h["b"] for u in units.values() for q in u["posts"] for h in q["h"]} | \
             {m for u in units.values() for m in u["members"]}
    links = graph(wiki, L, icon)
    for b, u in [*units.items(), *links["nodes"].items()]:    # the facts beyond its core ties: the bubble on its card, in both views (facts.py)
        fx = facts.of(wiki, b)
        if fx:
            u["fx"] = fx
    ents = {b: {"t": wiki.title(b), "s": P[b]["schema"], "img": img(b), "former": former(b)}
            for b in sorted(set(units) | people | set(links["nodes"]))}
    shown = {q["b"] for u in units.values() for q in u["posts"]}
    ys = sorted(int(y) for u in units.values() for q in u["posts"] for h in q["h"] for y in (h["from"], h["to"]) if y and str(y).lstrip("-").isdigit())
    return {"units": units, "ents": ents, "icons": used, "links": links, "years": [ys[0], ys[-1]] if ys else None,
            "unplaced_posts": sum(1 for b in listed if P[b]["schema"] == post and b not in shown),
            "page": "e-{}.html" if L.static else "/e/{}", "radial": "radial.html#{}" if L.static else "/radial#{}"}


def _ico(d: str) -> str:
    return f"<svg viewBox='0 0 20 20' fill=none stroke=currentColor stroke-width=1.4 stroke-linecap=round stroke-linejoin=round aria-hidden=true>{d}</svg>"


_LINKS = _ico("<path d='M5 6L10 11L15 4M10 11L4.5 15.5M10 11L15.5 15'/><circle cx=5 cy=6 r=1.9 fill=currentColor stroke=none/><circle cx=15 cy=4 r=1.9 fill=currentColor stroke=none/>"
              "<circle cx=10 cy=11 r=1.9 fill=currentColor stroke=none/><circle cx=4.5 cy=15.5 r=1.9 fill=currentColor stroke=none/><circle cx=15.5 cy=15 r=1.9 fill=currentColor stroke=none/>")
_TREE = _ico("<path d='M10 6V9M4.5 15V9H15.5V15'/><rect x=7 y=2.5 width=6 height=3.5 rx=.8 fill=currentColor stroke=none/>"
             "<rect x=2 y=14 width=5 height=3.5 rx=.8 fill=currentColor stroke=none/><rect x=13 y=14 width=5 height=3.5 rx=.8 fill=currentColor stroke=none/>")
_OPEN = _ico("<path d='M5 4.5L10 9L15 4.5M5 11L10 15.5L15 11'/>")
_SHUT = _ico("<path d='M5 9L10 4.5L15 9M5 15.5L10 11L15 15.5'/>")


def _tools(wiki) -> str:
    """View Links | Bodies, the Tree's group, Expand / Collapse and Fit, as the in-chart toolbar the Graph has."""
    b = lambda id, label, svg, extra="": (f"<button type=button id={id} class=vt-icon {extra} title='{label}' aria-label='{label}'>{svg}</button>")
    return ("<span class='seg vt-seg' id=org-view role=group aria-label=View>"
            + b("org-v-bodies", "Tree", _TREE, "data-v=bodies") + b("org-v-links", "Links", _LINKS, "data-v=links") + "</span>"
            "<select id=org-tree aria-label='Tree' title='Entity group'></select>"
            + b("org-open", "Expand all", _OPEN) + b("org-shut", "Collapse", _SHUT)
            + viewside.tool(wiki, "org-fit", "maximize", "Fit"))


def render(wiki, L, query: dict | None = None) -> str:
    m = model(wiki, L)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    body = ("<h1>Org Chart</h1>" +
            "<div class='radial vwrap'>" + viewside.chart_tools(wiki, _tools(wiki))
            + "<div class='org-stage vstage' id=org-stage></div>"
            + viewside.html() + "</div>"
            + viewside.script(wiki, L, sorted(m["ents"]), "org") +
            viewurl.tag(wiki, query) +
            f"<script type=application/json id=org-data>{data}</script>"
            f"{assets.tag('linkcards.js')}{assets.tag('org.js')}")
    return wiki.frame(L, "Org Chart", body)
