"""radial.py — the radial view: the archive's placement tree as rings, its other relationships as chords.

Read from the pages only (`.parsed/pages.jsonl`), like every wiki page, so the live wiki and the static
site draw the same thing. Python builds one graph; `assets/radial.js` lays it out (no library):

    nodes   {body: {t: title, s: schema, k: kind label, pid, img, former}}
            pid is the page's own parent (the last of its `parents`, the read's placement), when listed
    edges   [[a, b, edge, verb at a, verb at b]]: every relationship between two listed pages, once,
            from its source end (a), with the verb each end's page uses ("father" / "father of")
    unplaced  listed pages in no tree (no parent, no child): drawn only when the reader centres on one
    sets    the filters' choices: collections (the files a page's records came from, and universe
            collections) and groups (groups.yaml: a House...); a node lists its own as indices `c`, `g`
    conf    wiki.yaml `radial:`, what the palette starts with:
                radial:
                  hide: [Position]            # entry types switched off (schema or its label)
                  hide_links: [Ownership]     # link types switched off
                  hub: 12                     # centred, an entry with more links is drawn, not walked
                  depth: 2

Two layouts of that graph, picked by the address's #fragment:
    (none)      the whole archive as a chord diagram: every linked entry on one circle, tree by tree,
                every link a curve inside it; the toggle at its top left switches to rings (each tree
                out from its root, rings = depth, the other links as chords)
    #<body>     one entry at the centre, its relationships breadth-first to a chosen depth (tree links
                count too); the first link that reaches a page places it, every other one is a chord
Edge families (`kinds`): the side column's "Link kinds" (viewside.LINK_KINDS) name the families; the chips above the
chart switch whole families, `default_off` starts Family off when it is more than half of the links in view.

Grouped chord (`grouping`): every entry belongs to one arc, the most informative grouping it has, in this order:
    1. its groups.yaml group (a house or branch)            kind "group"
    2. the organization it is a member of (Membership, Employment, Directorship, Representation: the one it has
       most links to, and only when that organization gathers at least two entries; it joins its own arc)  "org"
    3. the arc most of its linked entries are in (a position joins its holder's house, a company its owner's)
    4. its country property                                  kind "country"
    5. its type (Person, Position...)                        kind "type"
An arc of one entry joins "Other". Ribbons are sized by the links between two arcs, in js.
Clicking a node opens its card in the column (its links, and icons to open it in the wiki or centre on it). Nothing is decided here that the
records and the read did not already decide: the tree is the wiki's own breadcrumb chain.
"""
from __future__ import annotations

import json

from hydra import collmeta
from hydra.wiki import assets, views, viewside, viewurl

ENDED = ("deathDate", "dissolutionDate", "endDate")
CONF = {"hide": [], "hide_links": [], "hub": 12, "depth": 2}


def conf(wiki) -> dict:
    given = wiki.conf.get("radial") or {}
    if not isinstance(given, dict) or set(given) - set(CONF):
        raise ValueError(f"wiki.yaml radial: a mapping of {', '.join(CONF)}")
    out = {**CONF, **given}
    if not all(isinstance(out[k], list) for k in ("hide", "hide_links")) or out["depth"] not in (1, 2, 3)             or not isinstance(out["hub"], int) or out["hub"] < 1:
        raise ValueError("wiki.yaml radial: hide and hide_links are lists, depth is 1 to 3, hub a whole number")
    return out


def memberships(wiki):
    """-> (of, names): of(body) gives {"c": [...], "g": [...]}, its collections and groups as indices into
    names()["collection"] and names()["group"], which hold every one met so far. Every view's column filters by these."""
    sets = {"collection": {}, "group": {}}
    label = {"collection": lambda k: collmeta.collection_title(wiki.root, k), "group": lambda k: wiki.cat_label("group", k)}
    uni = wiki.report.get("collections") or {}

    def ids(kind, keys):
        got = sets[kind]
        for k in keys:
            if k not in got:                    # a label once per key (it reads hydra.yaml), not once per entry
                got[k] = (len(got), label[kind](k))
        return sorted(got[k][0] for k in keys)

    def of(b):
        p = wiki.pages[b]
        return {"c": ids("collection", [*(p.get("collection") or ()), *((uni.get(k) or {}).get("title", k)
                                                                      for k in p.get("collections") or ())]),
                "g": ids("group", [key for kind, key in wiki.page_cats.get(b, ()) if kind == "group"])}
    return of, lambda: {kind: [name for _, name in sorted(v.values())] for kind, v in sets.items()}


ORG = ("Organization", "Company", "PublicBody", "LegalEntity")
MEMBER = ("Membership", "Employment", "Directorship", "Representation")


def default_off(counts: dict) -> list[str]:
    """The families that start switched off: Family, when it is more than half of the links in view and not all."""
    total = sum(counts.values())
    return ["family"] if counts.get("family", 0) * 2 > total and len(counts) > 1 else []


def family_of(edge: str) -> str:
    return next((k for k, _, ts in viewside.LINK_KINDS if edge in ts), "other")


def grouping(nodes: dict, edges: list, country=lambda b: None, group_names=()) -> dict:
    """{"of": {body: arc key}, "arcs": {key: {"t": label, "kind": ...}}}: see the module docstring for the rule."""
    belongs: dict = {}
    for a, b, edge, *_ in edges:
        if edge in MEMBER and nodes[b]["s"] in ORG:
            belongs.setdefault(a, {}).setdefault(b, 0)
            belongs[a][b] += 1
    pick = {a: min(c, key=lambda o: (-c[o], o)) for a, c in belongs.items()}
    size: dict = {}
    for o in pick.values():
        size[o] = size.get(o, 0) + 1
    arcs, of = {}, {}
    for b, n in nodes.items():
        if n["g"]:
            of[b], arcs["g" + str(n["g"][0])] = "g" + str(n["g"][0]), {"t": group_names[n["g"][0]], "kind": "group"}
        elif size.get(pick.get(b), 0) >= 2:
            of[b], arcs["o" + pick[b]] = "o" + pick[b], {"t": nodes[pick[b]]["t"], "kind": "org"}
        elif size.get(b, 0) >= 2:
            of[b], arcs["o" + b] = "o" + b, {"t": n["t"], "kind": "org"}
    near: dict = {}
    for a, b, *_ in edges:
        near.setdefault(a, []).append(b)
        near.setdefault(b, []).append(a)
    first = dict(of)
    for b, n in nodes.items():
        if b in first:
            continue
        votes: dict = {}
        for o in near.get(b, ()):
            if o in first:
                votes[first[o]] = votes.get(first[o], 0) + 1
        if votes:
            of[b] = min(votes, key=lambda k: (-votes[k], k))
        elif (c := country(b)):
            of[b], arcs["c" + c.lower()] = "c" + c.lower(), {"t": c, "kind": "country"}
        else:
            of[b], arcs["t" + n["s"]] = "t" + n["s"], {"t": n["k"], "kind": "type"}
    count: dict = {}
    for k in of.values():
        count[k] = count.get(k, 0) + 1
    for b, k in of.items():
        if count[k] < 2:
            of[b] = "other"
            arcs["other"] = {"t": "Other", "kind": "other"}
    arcs = {k: v for k, v in arcs.items() if k in set(of.values())}
    return {"of": of, "arcs": arcs}


def model(wiki, L) -> dict:
    """The radial graph of a wiki's listed pages (see the module docstring)."""
    listed = wiki.listed
    nodes, kids = {}, set()
    member, names = memberships(wiki)
    for b in sorted(listed):
        p = wiki.pages[b]
        pid = p["parents"][-1] if p["parents"] and p["parents"][-1] in listed and p["parents"][-1] != b else None
        img = views.images(p, small=True)
        nodes[b] = {"t": wiki.title(b), "s": p["schema"], "k": wiki.type_label(p["schema"]), "pid": pid,
                    "img": L.asset(img[0]["path"]) if img else None,
                    "former": any(wiki.first(b, prop) for prop in ENDED), **member(b)}
        if pid:
            kids.add(pid)
    back = {}                                       # (target, source, edge) -> the verb on the target's page
    for b in nodes:
        for r in wiki.pages[b]["relations"]:
            if r.get("side") == "target" and r.get("other") in nodes:
                back.setdefault((b, r["other"], r["edge"]), r.get("verb") or "")
    edges, seen = [], set()
    for a in nodes:
        for r in wiki.pages[a]["relations"]:
            b = r.get("other")
            if r.get("side") != "source" or b not in nodes or b == a:
                continue
            verb = r.get("verb") or r["edge"]
            if (a, b, r["edge"], verb) in seen:
                continue
            seen.add((a, b, r["edge"], verb))
            edges.append([a, b, r["edge"], verb, back.get((b, a, r["edge"])) or verb])
    unplaced = sorted(b for b, n in nodes.items() if not n["pid"] and b not in kids)
    return {"nodes": nodes, "edges": edges, "unplaced": unplaced, "conf": conf(wiki),
            "colours": {str(k): str(v) for k, v in (wiki.conf.get("link_colours") or {}).items()},   # Symbology's link colours
            "sets": names(),
            "kinds": {t: family_of(t) for t in sorted({e[2] for e in edges})},
            "kindNames": {k: label for k, label, _ in viewside.LINK_KINDS} | {"other": "Other links"},
            "grouping": grouping(nodes, edges, lambda b: _country(wiki, b), names()["group"]),
            "page": "e-{}.html" if L.static else "/e/{}"}


def _country(wiki, b):
    v = wiki.first(b, "country") or wiki.first(b, "jurisdiction")
    return views.country(v.strip()) if isinstance(v, str) and v.strip() and not v.startswith("H-") else None


def render(wiki, L, query: dict | None = None) -> str:
    """The radial page: the graph inlined as JSON (the static site opens from file:, where fetch fails); `query` is the D1 address."""
    data = json.dumps(model(wiki, L), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    d3 = "" if L.static else "<script src='/geo/vendor/d3.min.js'></script>"
    body = ("<h1>Graph</h1>"
            "<div class='vs-own rp-chips radial-chips' id=radial-chips data-key=radial-relations data-label=Relations data-icon=link hidden></div>"
            "<div class='radial vwrap'>"
            + viewside.tools(viewside.graph_modes(wiki, "radial")
                             + "<span class=rad-modes id=radial-modes role=group aria-label='Layout'></span>"
                             "<span class=radial-mode id=radial-mode></span>"
                             "<label>Depth <select id=radial-depth><option>1</option><option>2</option><option>3</option></select></label>"
                             + viewside.tool(wiki, "radial-fit", "maximize", "Fit"))
            + "<div class='radial-stage vstage' id=radial-stage></div>"
            + viewside.html() + "</div>"
            + viewside.script(wiki, L, sorted(wiki.listed), "radial") +
            ("" if L.static else f"{assets.tag('graphmode.js')}") +
            viewurl.tag(wiki, query)
            + d3 +
            f"<script type=application/json id=radial-data>{data}</script>"
            f"{assets.tag('radial.js')}")
    return wiki.frame(L, "Graph", body)
