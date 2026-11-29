"""orgchart.py — the Org Chart: the archive's relationships as Links cards, assembled by arrangements (owner, 2026-11-27).

The same entries and links as the Graph (graph.model / graph.subgraph: the Radial's, read from the pages), each drawn as
the Links card (linkcards.js: its kind over its name, its role in italics, the facts bubble on its corner).
`assets/orgchart.js` moves the cards between Directed, Radial, Focus and Groups with GSAP (vendored: mapvendor.py), so
this page is live only; the static site keeps the classic chart (org.py), which stays at /org/classic.

    nodes   graph.model's {body: {t, s, k, img, former, c, g}} + sub (the role the card shows in italics) and fx (its
            facts bubble), as the Links view reads them: org.graph, facts.py
    edges   graph.model's [[source, target, schema, label at the source's page, label at the target's page]]
    ways    [[top, kind, label]] beside `edges`, one per link, as the Links view draws it: top 0 when the source is the
            upper end, 1 when the target is; kind parent / other / side; label the role it carries. A link the Links
            view leaves out takes direction.yaml's direction (vertical: other, else side) and no label

The address is the Graph's (?c=&focus=&depth=&edges=) plus ?layout=directed|radial|focus|groups and ?by=; #<body> picks
that entry (an old Org Chart link), or focuses on it when it is not drawn.
"""
from __future__ import annotations

import json
from pathlib import Path

from hydra.archive import layout
from hydra.schema import loader as schema
from hydra.structure import fold
from hydra.wiki.views import facts, graph, org, radial, viewside, viewurl
from hydra.wiki.look import assets, mapvendor


def cards(wiki, L, rad: dict, got: dict) -> dict:
    """What the cards and the arrangements need beyond the Graph's entries and links, for the drawn subgraph `got`:
    {"nodes": {body: node + sub + fx}, "ways": [[top, kind, label]] beside got["edges"]} (see the module doc).
    The Links view's own reading (org.graph: the record graph, direction.yaml) gives the role, direction, kind and
    label; a link it leaves out takes direction.yaml's direction for its type. `rad` is radial.model's."""
    links = org.graph(wiki, L, lambda *a: None, rad)
    nodes = {}
    for b, n in got["nodes"].items():
        fx = facts.of(wiki, b)
        nodes[b] = {**n, "sub": (links["nodes"].get(b) or {}).get("sub", "")} | ({"fx": fx} if fx else {})
    pool: dict[tuple, list] = {}
    for x in links["edges"]:
        pool.setdefault((x["t"], frozenset((x["a"], x["b"]))), []).append(x)
    schema.load(root=wiki.root)
    fam = Path(wiki.root) / layout.DIRECTION
    direction = fold.load_direction(fam if fam.is_file() else None)
    ways = []
    for a, b, t, *_ in got["edges"]:
        hit = pool.get((t, frozenset((a, b))))
        if hit:
            x = hit.pop(0) if len(hit) > 1 else hit[0]
            ways.append([0 if x["a"] == a else 1, x["k"], x["l"] or ""])
            continue
        d = fold.infer_direction(t, direction)
        if d.get("kind") in ("vertical", "dual"):
            edge = (schema.SCHEMA.get(t) or {}).get("edge") or {}
            ways.append([1 if d.get("parent_prop") == edge.get("target") else 0, "other", ""])
        else:
            ways.append([0, "side", ""])
    return {"nodes": nodes, "ways": ways}


def render(wiki, L, query: dict | None = None) -> str:
    """The Org Chart for an address's query (parse_qs lists): the drawn subgraph, its cards' data, the filter's names."""
    q = {k: v[-1] for k, v in (query or {}).items() if v}
    rad = radial.model(wiki, L)
    m = graph.model(wiki, L, rad)
    v = viewurl.resolve(wiki, query or {})
    depth = min(3, max(1, v.get("depth") or graph.DEPTH))
    got = graph.subgraph(m, v.get("focus") or "", depth, v.get("edges"), q.get("c", ""), bodies=v.get("bodies"))
    got.update(cards(wiki, L, rad, got))
    linked = {x for e in m["edges"] for x in e[:2]}
    names = {b: n["t"] for b, n in m["nodes"].items() if b in linked}         # what a focus may name
    m = {**m, **got, "depth": depth, "c": q.get("c", ""), "names": names}
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", r"<\/")
    missing = ("<p class='meta geomap-missing'>The Org Chart's library is missing: run "
               "<code>python -m hydra.wiki.look.mapvendor</code>.</p>") if "gsap.min.js" in mapvendor.missing() else ""
    body = ("<h1>Org Chart</h1>" + missing +
            "<div class='vs-own rp-chips graph-chips' id=oc-chips data-key=org-links data-label=Links data-icon=link hidden></div>"
            "<div class='radial vwrap'>"
            + viewside.chart_tools(wiki, "<div class='rad-modes graph-layout' id=oc-layout role=group aria-label=Arrangement></div>"
                             "<select id=oc-by aria-label='Groups by' title='Groups by' hidden>"
                             "<option value=community>Community</option><option value=kind>Kind</option>"
                             "<option value=c>Collection</option></select>"
                             "<span id=oc-focus></span>"
                             "<label hidden>Depth <select id=oc-depth><option>1</option><option>2</option><option>3</option></select></label>"
                             + viewside.tool(wiki, "oc-fit", "maximize", "Fit"))
            + "<div class='radial-stage vstage org-stage orgchart-stage' id=oc-stage></div>"
            + viewside.html() + "</div>"
            + viewside.script(wiki, L, sorted(m["nodes"]), "org") +
            "<script src='/geo/vendor/gsap.min.js'></script>"
            f"{assets.tag('motion.js')}"
            f"<script type=application/json id=oc-data>{data}</script>"
            f"{assets.tag('linkcards.js')}"
            f"{assets.tag('orgchart.js')}")
    return wiki.frame(L, "Org Chart", body)
