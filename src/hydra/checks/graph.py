"""graph.py: how the relationship graph is shaped, and what its shape says is missing (lag-check plan §3.1).

    graph_metrics(root, scope=None, mode="events", connectors="project") -> {findings, stale, counted, shape, snapshot}
    graph_delta(root, before, after=None, scope=None) -> {findings, stale, counted, delta, snapshot}

Nodes are entities by H id (the pages of the last universe build, as `graphquery._Graph` reads them: merged records
are one node, suppressed and out-of-scope entries are left out); an edge names the record it comes from.
`mode="events"` (default) also lets an Event connect the entities it names in `involved` / `organizer`, and a GeoLink
connect its entity to its Place. `connectors="project"` (default) drops the Event nodes and ties each pair of
participants through the Event record (`type: "event"`): nodes stay entities, so degree, groups and core mean
entity to entity. `connectors="bipartite"` keeps each Event as a node (`kind: "event"`) tied to its participants.
`mode="relations"` is v1: relationship records only. Events with no participant are one count, never a finding each.

`shape` describes the structure (hub share, stars, groups, core, brokers, bridges, islands); a shape alone is never a
finding. A finding needs a second signal, a sentence (a record's quote) that names both entities: two central entities
with no tie, spokes of a star, or an island and another entity. Metrics use the whole graph; `scope` (record ids or refs
a batch touched) only limits the flags to the entities those records belong to or tie.
Never writes, never builds: stale pages return `stale: True` and nothing else.
"""
from __future__ import annotations

from itertools import combinations

import networkx as nx

from hydra.schema import loader as schema
from hydra.checks.common import View, finding, local_id, readonly, result
from hydra.checks.values import _flat

MIN_EDGES = 6
HUB_FLAG = 0.6            # this share of a node's neighbours have no other tie: a star
HUB_MIN_DEGREE = 4
CENTRAL_N = 5             # how many of the highest-ranked nodes are compared for a missing tie
CENTRAL_MIN_DEGREE = 3
RECORD_CAP = 12           # records named in one finding
SENTENCE_CAP = 4          # sentences named in one finding
ISLAND_CAP = 3            # island-named-with flags in one window
EVENT_ENDS = ("involved", "organizer")


def _pg(view: View, b: str) -> dict:
    p = view.graph.pages.get(b)
    if p:
        return p
    return {"h": b, "title": view.label(b), "schema": (view.recs.get(b) or {}).get("schema") or "Event"}


def _named(view: View, *bs: str) -> dict:
    """The entities a finding names, beside its `what`: `entities` (H ids, in the order the finding names them) and
    `entity_records` (H id -> the record ids behind it)."""
    hs = list(dict.fromkeys(_pg(view, b)["h"] for b in bs))
    return {"entities": hs,
            "entity_records": {_pg(view, b)["h"]: list(view.members.get(b) or [b]) for b in dict.fromkeys(bs)}}


def _is(view: View, b: str, ancestor: str) -> bool:
    return schema.is_a(_pg(view, b).get("schema") or "Thing", ancestor)


def _collect(view: View, mode: str, connectors: str):
    """(entity nodes, connector nodes, edges, info). An edge is {from, to, type, record}."""
    g = view.graph
    events_on = mode == "events"
    ents = {b for b in g.listed if not (events_on and _is(view, b, "Event"))}
    edges = [dict(e) for e in g.edges if e["from"] in ents and e["to"] in ents]
    info = {"events": 0, "events_without_participants": 0, "geolinks": 0, "geolinks_to_context": 0}
    conns: dict[str, str] = {}
    if not events_on:
        return ents, conns, edges, info
    seen = {(min(e["from"], e["to"]), max(e["from"], e["to"]), local_id(e["record"])) for e in edges}
    events: dict[str, list] = {}
    for rid, rec in view.recs.items():
        sch = rec.get("schema") or "Thing"
        if sch not in schema.SCHEMA:
            continue
        if schema.is_a(sch, "Event"):
            k = view.key(rid)
            ev = events.setdefault(k, [])
            parts = list(dict.fromkeys(view.key(eid) for p, eid, _t in view.ends(rec) if p in EVENT_ENDS))
            parts = [x for x in parts if x in ents]
            ev.append((rid, parts))
        elif schema.is_a(sch, "GeoLink"):
            all_ends = {view.key(eid) for _p, eid, _t in view.ends(rec)}
            ks = sorted(all_ends & ents)
            if len(all_ends) > len(ks):
                info["geolinks_to_context"] += 1          # its Place is context (not in scope), so not a node
            for a, b in combinations(ks, 2):
                if (a, b, rid) not in seen:
                    seen.add((a, b, rid))
                    edges.append({"from": a, "to": b, "type": "geolink", "record": rid})
                    info["geolinks"] += 1
    for k, rows in events.items():
        if not any(parts for _r, parts in rows):
            info["events_without_participants"] += 1
            continue
        info["events"] += 1
        for rid, parts in rows:
            if connectors == "bipartite":
                conns[k] = k
                edges += [{"from": k, "to": x, "type": "event", "record": rid} for x in parts]
            else:
                for a, b in combinations(sorted(parts), 2):
                    if (a, b, k) not in seen:
                        seen.add((a, b, k))
                        edges.append({"from": a, "to": b, "type": "event", "record": rid})
    return ents, conns, edges, info


def _nx(ents, conns, edges) -> nx.Graph:
    G = nx.Graph()
    for b in sorted(ents):
        G.add_node(b, kind="entity")
    for b in sorted(conns):
        G.add_node(b, kind="event")
    for e in sorted(edges, key=lambda e: (e["from"], e["to"], str(e["record"]))):          # a fixed order, so Louvain repeats
        if G.has_edge(e["from"], e["to"]):
            d = G[e["from"]][e["to"]]
            d["weight"] += 1
        else:
            G.add_edge(e["from"], e["to"], weight=1, records=[], types=set())
            d = G[e["from"]][e["to"]]
        d["records"].append(e["record"])
        d["types"].add(e["type"])
    return G


def _pagerank(G: nx.Graph, damping: float = 0.85, rounds: int = 100, tol: float = 1e-10) -> dict:
    """PageRank by power iteration over edge weights (networkx's own needs scipy, which hydra does not carry)."""
    n = len(G)
    if not n:
        return {}
    rank = dict.fromkeys(G, 1 / n)
    out = {u: sum(d["weight"] for d in G[u].values()) for u in G}
    for _ in range(rounds):
        dangling = sum(rank[u] for u in G if not out[u])
        new = {}
        for v in G:
            s = sum(rank[u] * d["weight"] / out[u] for u, d in G[v].items())
            new[v] = (1 - damping) / n + damping * (s + dangling / n)
        moved = sum(abs(new[v] - rank[v]) for v in G)
        rank = new
        if moved < tol:
            break
    return rank


def _measures(G: nx.Graph) -> dict:
    deg = dict(G.degree())
    wdeg = dict(G.degree(weight="weight"))
    rank = _pagerank(G)
    btw = nx.betweenness_centrality(G) if len(G) else {}
    core = nx.core_number(G) if len(G) else {}
    comp = {}
    parts = sorted(nx.connected_components(G), key=lambda c: (-len(c), sorted(c)[0]))
    for i, c in enumerate(parts):
        for b in c:
            comp[b] = i
    hub = {}
    for b in G:
        nb = list(G[b])
        hub[b] = round(sum(1 for x in nb if deg[x] == 1) / len(nb), 3) if nb else 0.0
    return {"deg": deg, "wdeg": wdeg, "rank": rank, "btw": btw, "core": core, "comp": comp, "hub": hub,
            "parts": parts}


def _shape(view: View, G: nx.Graph, m: dict, total: int, info: dict, conns) -> dict:
    """The structure, in numbers; whole graph, never a capped view. Describes; raises nothing."""
    title = lambda b: _pg(view, b)["title"]
    h = lambda b: _pg(view, b)["h"]
    ent = [b for b in G if G.nodes[b].get("kind") == "entity"]
    tied = [b for b in ent if m["deg"][b]]
    top = sorted(ent, key=lambda b: (-m["wdeg"][b], b))[:3]
    stars = [b for b in ent if m["deg"][b] >= HUB_MIN_DEGREE and m["hub"][b] >= HUB_FLAG]
    out = {
        "connected_share": round(len(tied) / len(ent), 3) if ent else 0.0,
        "hub": [{"entity": h(b), "title": title(b), "ties": m["wdeg"][b], "share": round(m["wdeg"][b] / total, 3) if total else 0.0}
                for b in top],
        "stars": [{"entity": h(b), "title": title(b), "degree": m["deg"][b], "spokes": round(m["hub"][b], 2)}
                  for b in sorted(stars, key=lambda b: (-m["deg"][b], b))[:5]],
        "components": [len(c) for c in m["parts"] if len(c) > 1][:8],
    }
    if G.number_of_edges():
        allc = nx.community.louvain_communities(G, weight="weight", seed=7)
        comms = [c for c in allc if len(c) > 1]
        comms.sort(key=lambda c: (-len(c), sorted(c)[0]))
        out["groups"] = {"count": len(comms), "modularity": round(nx.community.modularity(G, allc, weight="weight"), 3),
                         "sizes": [len(c) for c in comms[:8]],
                         "lead": [title(max(c, key=lambda b: (m["wdeg"][b], b))) for c in comms[:5]]}
        k = max(m["core"].values())
        core = [b for b in G if m["core"][b] == k]
        out["core"] = {"k": k, "size": len(core), "members": [title(b) for b in sorted(core, key=lambda b: (-m["wdeg"][b], b))[:6]]}
        brokers = []
        for ap in nx.articulation_points(G):
            C = G.subgraph(nx.node_connected_component(G, ap)).copy()
            C.remove_node(ap)
            sizes = sorted((len(c) for c in nx.connected_components(C)), reverse=True)
            if len(sizes) > 1 and sum(sizes[1:]) >= 2:
                brokers.append((sum(sizes[1:]), ap))
        brokers.sort(key=lambda t: (-t[0], t[1]))
        out["brokers"] = {"count": len(brokers), "top": [{"entity": h(b), "title": title(b), "cuts_off": n} for n, b in brokers[:5]]}
        bridges = list(nx.bridges(G))
        out["bridges"] = {"count": len(bridges), "inner": sum(1 for a, b in bridges if m["deg"][a] > 1 and m["deg"][b] > 1)}
    legal = [b for b in ent if not m["deg"][b] and schema.is_a(_pg(view, b).get("schema") or "Thing", "LegalEntity")]
    out["islands"] = {"legal": len(legal), "other": len([b for b in ent if not m["deg"][b]]) - len(legal)}
    out["events"] = {"with_participants": info["events"], "without_participants": info["events_without_participants"],
                     "as_nodes": len(conns)}
    return out


# ---- the second signal: a sentence that names both ends ---------------------------------------------------------

def _needles(view: View, G: nx.Graph) -> dict[str, list[str]]:
    own: dict[str, set] = {}
    for b in G:
        if G.nodes[b].get("kind") != "entity":
            continue
        ids = view.members.get(b) or [b]
        names = {_flat(n) for i in ids for pn in ("name", "alias", "weakAlias") for n in view.prop(view.recs.get(i), pn)}
        own[b] = {n for n in names if len(n) >= 4}
    last: dict[str, set] = {}
    for b, names in own.items():
        if schema.is_a(_pg(view, b).get("schema") or "Thing", "Person"):
            for n in names:
                w = n.split()
                if len(w) > 1 and len(w[-1]) >= 5:
                    last.setdefault(w[-1], set()).add(b)
    full = {n for names in own.values() for n in names}
    for w, bs in last.items():
        if len(bs) == 1 and w not in full:
            own[next(iter(bs))].add(w)
    return {b: sorted(n) for b, n in own.items()}


def _sentences(view: View, G: nx.Graph) -> dict[str, set]:
    """entity -> the records whose quote names it."""
    need = _needles(view, G)
    by: dict[str, set] = {b: set() for b in need}
    for rid, rec in view.recs.items():
        q = view.quote(rec)
        if not q:
            continue
        qf = f" {_flat(q)} "
        for b, ns in need.items():
            if any(f" {n} " in qf for n in ns):
                by[b].add(rid)
    return by


def _flags(view: View, G: nx.Graph, m: dict, scope: set | None, rel: tuple | None = None) -> list[dict]:
    """`rel` is (relationship-only graph, its pagerank): an Event is not a stated tie between two entities, so
    "no tie joins them" is judged without Events."""
    out = []
    keep = lambda *bs: scope is None or any(b in scope for b in bs)
    title = lambda b: _pg(view, b)["title"]
    h = lambda b: _pg(view, b)["h"]
    ent = [b for b in G if G.nodes[b].get("kind") == "entity"]
    said = None

    def named():
        nonlocal said
        if said is None:
            said = _sentences(view, G)
        return said

    # two central entities with no tie, and a sentence that names both
    R, rank = rel or (G, m["rank"])
    central = [b for b in sorted(ent, key=lambda b: (-rank[b], b)) if R.degree(b) >= CENTRAL_MIN_DEGREE][:CENTRAL_N]
    for a, b in combinations(central, 2):
        if not R.has_edge(a, b) and keep(a, b):
            both = sorted(named().get(a, set()) & named().get(b, set()))
            if both:
                out.append(finding(
                    "graph", "warn", h(a), both[:SENTENCE_CAP],
                    f"{title(a)} and {title(b)} are both central (ties {R.degree(a)} and {R.degree(b)}), no tie joins them, "
                    f"and {len(both)} sentence(s) name both.",
                    "Read the sentences that name both; record the relation if one is stated.", measure="central-unlinked",
                    **_named(view, a, b)))
    # spokes of a star that one sentence names together
    for b in sorted(ent, key=lambda b: (-m["deg"][b], b)):
        if m["deg"][b] >= HUB_MIN_DEGREE and m["hub"][b] >= HUB_FLAG and keep(b):
            spokes = sorted((x for x in G[b] if m["deg"][x] == 1 and x in named()), key=lambda x: (title(x), x))
            pairs = []
            for x, y in combinations(spokes, 2):
                s = sorted(named()[x] & named()[y])
                if s:
                    pairs.append((x, y, s))
            if pairs:
                text = "; ".join(f"{title(x)} and {title(y)}" for x, y, _s in pairs[:3])
                out.append(finding(
                    "graph", "warn", h(b), [r for _x, _y, s in pairs[:SENTENCE_CAP] for r in s[:1]],
                    f"{title(b)} is a star ({m['deg'][b]} ties) and one sentence names two of its spokes together: {text}.",
                    "Read the sentences; record a tie between the spokes if one is stated.", measure="spokes-named-together",
                    **_named(view, b, *(s for x, y, _s in pairs[:3] for s in (x, y)))))
    # a legal-entity island that a sentence names beside another legal entity
    # (the archive's top hub is never the "other" entity: a case file names its subject in nearly every sentence;
    # a window raises at most ISLAND_CAP of these, the best supported first)
    legal = [b for b in ent if schema.is_a(_pg(view, b).get("schema") or "Thing", "LegalEntity")]
    top = max(ent, key=lambda b: (m["wdeg"][b], b), default=None)
    islands = []
    for b in sorted(legal):
        if m["deg"][b] or not keep(b):
            continue
        near = []
        for c in legal:
            if c != b and c != top:
                s = sorted(named().get(b, set()) & named().get(c, set()))
                if s:
                    near.append((len(s), c, s))
        if near:
            near.sort(key=lambda t: (-t[0], title(t[1])))
            islands.append((near[0][0], title(b), finding(
                "graph", "warn", h(b), near[0][2][:SENTENCE_CAP],
                f"{title(b)} ({_pg(view, b)['schema']}) has no tie, and a sentence names it beside "
                f"{', '.join(title(c) for _n, c, _s in near[:3])}{', ...' if len(near) > 3 else ''}.",
                "Read the sentence; record how it relates if the text says.", measure="island-named-with",
                **_named(view, b, *(c for _n, c, _s in near[:3])))))
    islands.sort(key=lambda t: (-t[0], t[1]))
    out.extend(f for _n, _t, f in islands[:ISLAND_CAP])
    return out


def _snapshot(view: View, G: nx.Graph, m: dict, edges: list) -> dict:
    h = lambda b: _pg(view, b)["h"]
    total = len(edges)
    ent = [b for b in G if G.nodes[b].get("kind") == "entity"]
    top = max(ent, key=lambda b: (m["wdeg"][b], b), default=None)
    return {
        "entities": sorted(h(b) for b in ent), "edges": total,
        "edge_records": sorted({e["record"] for e in edges if e["record"]}),
        "components": len(m["parts"]), "islands": sorted(h(b) for b in ent if not m["deg"][b]),
        "top": h(top) if top else None, "top_share": round(m["wdeg"][top] / total, 3) if top and total else 0.0,
        "nodes": {h(b): {"title": _pg(view, b)["title"], "schema": _pg(view, b)["schema"], "kind": G.nodes[b].get("kind"),
                         "degree": m["deg"][b], "weighted_degree": m["wdeg"][b], "pagerank": round(m["rank"][b], 5),
                         "hub": m["hub"][b], "betweenness": round(m["btw"][b], 5), "core": m["core"][b],
                         "component": m["comp"][b]} for b in G},
    }


def _scope_bodies(view: View, scope) -> set | None:
    """The entities the scoped records are, or tie. None: no scope."""
    if scope is None:
        return None
    out = set()
    for rid in view.selected(scope):
        rec = view.recs[rid]
        if rid in view.body:
            out.add(view.body[rid])
        for _p, eid, _t in view.ends(rec):
            out.add(view.key(eid))
    return out


def graph_metrics(root, scope=None, mode: str = "events", connectors: str = "project") -> dict:
    """`mode`: "events" (Events and GeoLinks connect) or "relations" (relationship records only, v1).
    `connectors`: "project" (participants tie through the Event) or "bipartite" (Event nodes kept)."""
    with readonly(root):
        view = View(root)
        if view.stale:
            return {**result(view, [], {}), "shape": None, "snapshot": None}
        ents, conns, edges, info = _collect(view, mode, connectors)
        G = _nx(ents, conns, edges)
        m = _measures(G)
        snap = _snapshot(view, G, m, edges)
        Gr = _nx(ents, {}, [e for e in edges if e["type"] != "event"]) if mode == "events" else G
        findings = _flags(view, G, m, _scope_bodies(view, scope), (Gr, _pagerank(Gr)) if mode == "events" else None)
        by = {}
        for f in findings:
            by[f["measure"]] = by.get(f["measure"], 0) + 1
        shape = _shape(view, G, m, len(edges), info, conns)
        listed = view.graph.listed
        v1_tied = {e["from"] for e in view.graph.edges} | {e["to"] for e in view.graph.edges}
        counted = {"mode": mode, "connectors": connectors if mode == "events" else None,
                   "entities": len(ents), "edges": len(edges), "components": snap["components"],
                   "islands": len(snap["islands"]), "findings_by_measure": by,
                   "connected_share": shape["connected_share"],
                   "connected_share_relations_only": round(len(v1_tied) / len(listed), 3) if listed else 0.0,
                   "events_without_participants": info["events_without_participants"], "geolinks": info["geolinks"],
                   "geolinks_to_context_places": info["geolinks_to_context"]}
        if mode == "events":
            tied_all = sum(1 for b in ents if m["deg"][b]) + info["events"]
            denom = len(ents) + info["events"] + info["events_without_participants"]
            counted["connected_share_with_events"] = round(tied_all / denom, 3) if denom else 0.0
        return {**result(view, findings, counted), "shape": shape, "snapshot": snap}


def graph_delta(root, before: dict, after: dict | None = None, scope=None, **kw) -> dict:
    """What changed between two snapshots of `graph_metrics` (`after` omitted: the graph now), and what that
    says: a window that added entities and no tie. The subject's share is reported in `delta`, not flagged."""
    with readonly(root):
        cur = None
        if after is None:
            cur = graph_metrics(root, scope, **kw)
            if cur["stale"]:
                return {**cur, "delta": None}
            after = cur["snapshot"]
        if not before or not after:
            return {"findings": [], "stale": False, "counted": {}, "delta": None, "snapshot": after}
        new_e = sorted(set(after["entities"]) - set(before["entities"]))
        gone_e = sorted(set(before["entities"]) - set(after["entities"]))
        new_r = sorted(set(after["edge_records"]) - set(before["edge_records"]))
        findings = []
        if new_e and not new_r:
            findings.append(finding(
                "graph", "warn", new_e[0], [], f"{len(new_e)} entities were added and no tie.",
                "Ask whether the new entities tie to each other or to ones already there.", measure="added-without-ties",
                entities=new_e))
        delta = {"entities_added": new_e, "entities_removed": gone_e, "edge_records_added": new_r,
                 "components": [before["components"], after["components"]],
                 "top_share": [before["top_share"], after["top_share"]]}
        counted = {"entities_added": len(new_e), "edges_added": len(new_r)}
        return {"findings": findings, "stale": False, "counted": counted, "delta": delta, "snapshot": after}
