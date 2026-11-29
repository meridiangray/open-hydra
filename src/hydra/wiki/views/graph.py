"""graph.py — the Graph view: the archive's relationships as a directed, force-laid-out graph.

Read from the pages only, as the Radial does (radial.model), so the two views hold the same entries and
links. Every link keeps its FollowTheMoney direction: the edge's source entity to its target (a member to
the organization, an employee to the employer, a person to a relative, an owner to the asset), with the
label each end's page gives the other. `assets/graph.js` lays it out with d3 and moves it between its layouts with
GSAP (both vendored: mapvendor.py), so this view is live only, like the Atlas.

    nodes   {body: {t, s, k, img, former, c, g}}   (the Radial's; c and g index into sets)
    edges   [[source, target, schema, label at the source's page, label at the target's page]]
    colours wiki.yaml `link_colours:`               conf  wiki.yaml `radial:` (what the filter starts with)

The address is the one every view reads (designs D1; viewurl.py): ?c=<collection or group key>&focus=<record or H id>&depth=<n>&edges=a,b.
`focus` with `depth` keeps that entry's neighbourhood; without it the whole archive is drawn, its largest
connected component first. The reading of those parameters, and the layout, are the script's.
"""
from __future__ import annotations

import json

from hydra.wiki.views import radial, viewside, viewurl
from hydra.wiki.look import assets, mapvendor


CAP = 300          # entries drawn when no entry is in focus: the largest connected component, from its busiest entry
DEPTH = 2


def model(wiki, L, rad: dict | None = None) -> dict:
    """The graph of a wiki's listed pages: radial.model's entries and links, without the tree. `rad` is radial.model's,
    when the caller has it already (the Org Chart reads it twice)."""
    m = rad or radial.model(wiki, L)
    nodes = {b: {k: v for k, v in n.items() if k != "pid"} for b, n in m["nodes"].items()}
    return {"nodes": nodes, "edges": m["edges"], "colours": m["colours"], "order": m["order"], "sets": m["sets"], "conf": m["conf"],
            "page": m["page"]}


def _scope(m: dict, c: str, bodies=None) -> set:
    """The entries of the collection or group `c` names (its key, or its title for old links; names the address
    resolved (viewurl) are accepted too); every entry when none is named or it names nothing."""
    if not c:
        return set(m["nodes"])
    want = c.strip().lower()
    if bodies is not None:
        return set(bodies) & set(m["nodes"]) or set(m["nodes"])
    idx = {kind: {i for i, name in enumerate(m["sets"][kind]) if name.lower() == want} for kind in ("collection", "group")}
    keep = {b for b, n in m["nodes"].items() if idx["collection"] & set(n["c"]) or idx["group"] & set(n["g"])}
    return keep or set(m["nodes"])


def _default_edges(types: dict) -> list[str]:
    """The link types drawn when the address names none: all, bar one that is most of the links (Family in a
    dynasty), which would hide the rest."""
    total = sum(types.values())
    big = [t for t, n in types.items() if len(types) > 1 and n * 2 > total]
    return sorted(t for t in types if t not in big)


def subgraph(m: dict, focus: str = "", depth: int = DEPTH, edges: list[str] | None = None, c: str = "",
             cap: int = CAP, bodies=None) -> dict:
    """What to draw for ?c=&focus=&depth=&edges=: {nodes: {body: node}, edges: [[source, target, schema, label,
    back label]], types: {schema: how many links the scope holds}, on: [schemas drawn], focus}. With a focus, that
    entry's neighbourhood to `depth` links (over the link types on); without, the largest connected component,
    its first `cap` entries by distance from its busiest one. Links keep their source -> target direction."""
    scope = _scope(m, c, bodies)
    inscope = [e for e in m["edges"] if e[0] in scope and e[1] in scope and e[0] != e[1]]
    types: dict[str, int] = {}
    for e in inscope:
        types[e[2]] = types.get(e[2], 0) + 1
    focus = focus if focus in scope else ""
    on = sorted(set(edges) & set(types)) if edges is not None else (sorted(types) if focus else _default_edges(types))
    live = [e for e in inscope if e[2] in on]
    adj: dict[str, list[str]] = {}
    for a, b, *_ in live:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)

    def walk(start: str, reach: int = 10 ** 9) -> list[str]:
        seen, order, level = {start}, [start], [start]
        for _ in range(reach):
            level = [y for x in level for y in sorted(adj.get(x, ())) if y not in seen and not seen.add(y)]
            order += level
            if not level:
                break
        return order
    if focus:
        keep = walk(focus, max(1, depth))
    else:
        left, best = set(adj), []
        while left:
            comp = walk(max(left, key=lambda x: (len(adj[x]), x)))
            left -= set(comp)
            if len(comp) > len(best):
                best = comp
        keep = best[:cap]
    kept = set(keep)
    return {"nodes": {b: m["nodes"][b] for b in sorted(kept)},
            "edges": [e for e in live if e[0] in kept and e[1] in kept],
            "types": dict(sorted(types.items())), "on": on, "focus": focus}


def render(wiki, L, query: dict | None = None) -> str:
    """The Graph page for an address's query (parse_qs lists): the drawn subgraph inlined with the filter's names."""
    q = {k: v[-1] for k, v in (query or {}).items() if v}
    m = model(wiki, L)
    v = viewurl.resolve(wiki, query or {})
    depth = min(3, max(1, v.get("depth") or DEPTH))
    got = subgraph(m, v.get("focus") or "", depth, v.get("edges"), q.get("c", ""), bodies=v.get("bodies"))
    linked = {x for e in m["edges"] for x in e[:2]}
    names = {b: n["t"] for b, n in m["nodes"].items() if b in linked}         # what Focus on… offers
    m = {**m, **got, "depth": depth, "c": q.get("c", ""), "names": names}
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", r"<\/")
    missing = ("<p class='meta geomap-missing'>The Graph's library is missing: run "
               "<code>python -m hydra.wiki.look.mapvendor</code>.</p>") if "d3.min.js" in mapvendor.missing() else ""
    body = ("<h1>Graph</h1>" + missing +
            "<div class='vs-own rp-chips graph-chips' id=graph-chips data-key=graph-links data-label=Links data-icon=link hidden></div>"
            "<div class='radial vwrap'>"
            + viewside.chart_tools(wiki, viewside.graph_modes(wiki, "directed")
                             + "<div class='rad-modes graph-layout' id=graph-layout role=group aria-label=Layout></div>"
                             "<span id=graph-focus></span>"
                             "<label hidden>Depth <select id=graph-depth><option>1</option><option>2</option><option>3</option></select></label>"
                             + viewside.tool(wiki, "graph-fit", "maximize", "Fit"))
            + "<div class='radial-stage vstage graph-stage' id=graph-stage></div>"
            + viewside.html() + "</div>"
            + viewside.script(wiki, L, sorted(m["nodes"]), "graph") +
            "<script src='/geo/vendor/d3.min.js'></script><script src='/geo/vendor/gsap.min.js'></script>"
            f"{assets.tag('motion.js')}"
            f"<script type=application/json id=graph-data>{data}</script>"
            f"{assets.tag('graphmode.js')}"
            f"{assets.tag('graph.js')}")
    return wiki.frame(L, "Graph", body)
