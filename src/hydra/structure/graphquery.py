"""graphquery.py: asking the relationship graph and the tags, read-only, for an agent.

The graph is the one the Graph and Radial views draw (`wiki/radial.model`): the listed entries of the last
universe build, each relationship an edge from its source end to its target end. Walking it ignores direction;
each edge keeps its own.

    neighbors(root, entity, depth=1, edges=None, as_of=None)  -> {entity, depth, nodes: [{h, title, schema, distance}], edges: [...]}
    paths(root, a, b, max_hops=4, edges=None)                  -> {from, to, paths: [{hops, nodes, steps}]}
    tags(root, entity)                                         -> {entity, tags: [{id, label, fit, score, fits, decision, shows, lacks}]}

An edge is {from, to, type (the relationship schema), label (what the source end is to the target), start, end,
approx, record (the relationship record's id), collection}. `as_of` keeps the edges in force on that date (a year, month or day;
an edge with no dates is always in force). Refusals raise `GraphError` (`.error`, `.why`, `.do`).
"""
from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from hydra.universe import build as ubuild, layer
from hydra.shape import archetypes
from hydra.enrich import enrichlog
from hydra.records import entities

NEIGHBOR_CAP = 200            # nodes one `neighbors` call returns
PATH_CAP = 20                 # paths one `paths` call returns
STEP_CAP = 300_000            # a path search gives up after this many steps (a hairball)
MAX_DEPTH = 4
MAX_HOPS = 6


class GraphError(ValueError):
    def __init__(self, error: str, why: str, do: str):
        super().__init__(f"{error}: {why}")
        self.error, self.why, self.do = error, why, do

    def as_dict(self) -> dict:
        return {"error": self.error, "why": self.why, "do": self.do}


class _Graph:
    def __init__(self, root, build: bool = True):
        """`build=False`: never build; stale pages raise `GraphError("stale pages", ...)` (the read-only checks)."""
        root = Path(root)
        if not layer.is_universe(root):
            raise GraphError("no universe", "this archive has no universe layer", "run `universe_build` first")
        if not ubuild.pages_current(root):
            if not build:
                raise GraphError("stale pages", "the universe pages are older than what they are built from",
                                 "run `universe_build`, then ask again")
            ubuild.build(root)
        pages = {p["body"]: p for p in layer.read_parsed(root, "pages.jsonl") if p["state"] in ("c", "p", "d")}
        self.pages = enrichlog.suppress(root, pages)
        self.listed = {b for b, p in self.pages.items() if (p.get("scope") or {}).get("in", True)}
        self.cat = entities.catalog(root, build=False)
        self.edges: list[dict] = []
        seen = set()
        for a in sorted(self.listed):
            for r in self.pages[a].get("relations") or ():
                b = r.get("other")
                if r.get("side") != "source" or b not in self.listed or b == a:
                    continue
                by_n = {c.get("n"): c for c in self.pages[a].get("citations") or ()}
                cite = next((by_n[n] for n in r.get("cites") or () if n in by_n), {})      # the relationship record's own citation
                e = {"from": a, "to": b, "type": r["edge"], "label": r.get("verb") or r["edge"],
                     "start": r.get("startDate") or r.get("date") or None, "end": r.get("endDate") or None,
                     **({"approx": r["approx"]} if r.get("approx") else {}),
                     "record": cite.get("record") or r.get("rec"), "collection": cite.get("collection")}
                key = (a, b, r["edge"], e["label"], e["start"], e["end"], e["record"])
                if key not in seen:
                    seen.add(key)
                    self.edges.append(e)

    def resolve(self, ref) -> str:
        """The one entry `ref` names (`hydra.records.entities`: an H, a key, a record id, a title only one entry has).
        Never a part of a title and never the first of several: those are refused with the candidate Hs."""
        ref = str(ref or "").strip()
        if not ref:
            raise GraphError("no entity named", "`entity` is empty", "give an H, a key, a record id or a title")
        try:
            b = self.cat.resolve(ref, names="unique").body
        except entities.Ambiguous as e:
            raise GraphError("ambiguous name", str(e), "pass one of those Hs") from None
        except entities.NotFound as e:
            raise GraphError("no such entity", str(e), "find it with `find_entities`, then pass its H") from None
        if b not in self.listed:
            raise GraphError("not in scope", f"'{ref}' is outside the archive's scope, so no view draws it", "pass an entry in scope")
        return b

    def node(self, b: str, distance: int | None = None) -> dict:
        p = self.pages[b]
        return {"h": p["h"], "title": p["title"], "schema": p["schema"], **({} if distance is None else {"distance": distance})}

    def adjacency(self, types, as_of) -> dict[str, dict[str, list[dict]]]:
        adj: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
        for e in self.edges:
            if types and e["type"] not in types or not _in_force(e, as_of):
                continue
            adj[e["from"]][e["to"]].append(e)
            adj[e["to"]][e["from"]].append(e)
        return adj

    def out(self, e: dict) -> dict:
        return {**e, "from": self.pages[e["from"]]["h"], "to": self.pages[e["to"]]["h"]}


def _in_force(e: dict, as_of) -> bool:
    if not as_of:
        return True
    a = str(as_of)
    f, t = str(e.get("start") or ""), str(e.get("end") or "")
    return (not f or f[:len(a)] <= a[:len(f)]) and (not t or t[:len(a)] >= a[:len(t)])


def _types(g: _Graph, edges) -> set | None:
    if not edges:
        return None
    want = {edges} if isinstance(edges, str) else {str(x) for x in edges}
    have = {e["type"] for e in g.edges}
    bad = sorted(want - have)
    if bad:
        raise GraphError("unknown link type", f"{', '.join(bad)} is not a relationship type this archive draws "
                         f"(it has: {', '.join(sorted(have))})", "use those type names")
    return want


def neighbors(root, entity: str, depth: int = 1, edges=None, as_of: str | None = None) -> dict:
    g = _Graph(root)
    start = g.resolve(entity)
    if not isinstance(depth, int) or isinstance(depth, bool) or not 1 <= depth <= MAX_DEPTH:
        raise GraphError("bad depth", f"depth is {depth!r}", f"use a whole number from 1 to {MAX_DEPTH}")
    adj = g.adjacency(_types(g, edges), as_of)
    dist, todo, truncated = {start: 0}, deque([start]), False
    while todo:
        x = todo.popleft()
        if dist[x] >= depth:
            continue
        for y in sorted(adj.get(x, ())):
            if y not in dist:
                if len(dist) >= NEIGHBOR_CAP:
                    truncated = True
                    continue
                dist[y] = dist[x] + 1
                todo.append(y)
    seen, out_edges = set(), []
    for x in dist:
        for y, es in adj.get(x, {}).items():
            if y in dist:
                for e in es:
                    if id(e) not in seen:
                        seen.add(id(e))
                        out_edges.append(g.out(e))
    out_edges.sort(key=lambda e: (e["from"], e["to"], e["type"], str(e["start"])))
    return {"entity": g.node(start), "depth": depth, **({"as_of": as_of} if as_of else {}),
            "nodes": [g.node(b, d) for b, d in sorted(dist.items(), key=lambda kv: (kv[1], g.pages[kv[0]]["title"]))],
            "edges": out_edges,
            **({"truncated": f"stopped at {NEIGHBOR_CAP} entries; narrow with `edges` or a smaller depth"} if truncated else {})}


def paths(root, a: str, b: str, max_hops: int = 4, edges=None) -> dict:
    g = _Graph(root)
    ba, bb = g.resolve(a), g.resolve(b)
    if not isinstance(max_hops, int) or isinstance(max_hops, bool) or not 1 <= max_hops <= MAX_HOPS:
        raise GraphError("bad max_hops", f"max_hops is {max_hops!r}", f"use a whole number from 1 to {MAX_HOPS}")
    if ba == bb:
        raise GraphError("one entity", "`a` and `b` are the same entry", "name two different entries")
    adj = g.adjacency(_types(g, edges), None)
    dist, todo = {bb: 0}, deque([bb])                     # distance to b: prunes the search to walks that can still arrive
    while todo:
        x = todo.popleft()
        for y in adj.get(x, ()):
            if y not in dist:
                dist[y] = dist[x] + 1
                todo.append(y)
    out, steps = [], [0]

    def walk(x: str, left: int, trail: list[str]) -> None:
        if len(out) >= PATH_CAP or steps[0] > STEP_CAP:
            return
        steps[0] += 1
        if left == 0:
            if x == bb:
                out.append(list(trail))
            return
        for y in sorted(adj.get(x, ())):
            if y not in trail and dist.get(y, 10 ** 9) <= left - 1:
                trail.append(y)
                walk(y, left - 1, trail)
                trail.pop()
    for hops in range(dist.get(ba, 10 ** 9), max_hops + 1):
        walk(ba, hops, [ba])
        if len(out) >= PATH_CAP:
            break
    result = [{"hops": len(t) - 1, "nodes": [g.node(x) for x in t],
               "steps": [{"from": g.pages[x]["h"], "to": g.pages[y]["h"], "links": [g.out(e) for e in adj[x][y]]}
                         for x, y in zip(t, t[1:])]} for t in out]
    out_d = {"from": g.node(ba), "to": g.node(bb), "max_hops": max_hops, "paths": result}
    if not result:
        out_d["note"] = f"no chain of up to {max_hops} links joins them over " + ("those link types" if edges else "the drawn links")
    if len(out) >= PATH_CAP:
        out_d["truncated"] = f"the first {PATH_CAP} paths, shortest first"
    elif steps[0] > STEP_CAP:
        out_d["truncated"] = "the search was cut short (many links); narrow with `edges`"
    return out_d


def tags(root, entity: str) -> dict:
    """Each archetype (tag) the entry scores against: its fit, what it shows and lacks, and the person's decision."""
    g = _Graph(root)
    b = g.resolve(entity)
    try:
        defs = archetypes.definitions(root)
    except archetypes.ArchetypeError as e:
        raise GraphError("bad archetype file", str(e), "fix that file (`check`)") from None
    got = archetypes.measure(root, {x: g.pages[x] for x in g.pages}, defs).get(b, {})
    fitting = set(archetypes.fits({b: got}, defs).get(b, ())) if got else set()
    rows = []
    for aid, x in sorted(got.items(), key=lambda kv: -kv[1]["score"]):
        d = defs[aid]
        rows.append({"id": aid, "label": d["label"], "score": x["score"], "fit": d["fit"], "fits": aid in fitting,
                     "decision": {"yes": "confirmed", "no": "rejected"}.get(x["said"], "undecided"),
                     "shows": [archetypes.explain(d, i, defs) for i in x["met"]],
                     "lacks": [archetypes.explain(d, i, defs) for i in range(len(d["signs"]))
                               if i not in x["met"] and i not in x["unknown"]],
                     **({"unknown": [archetypes.explain(d, i, defs) for i in x["unknown"]]} if x["unknown"] else {})})
    return {"entity": g.node(b), "tags": rows,
            **({} if rows else {"note": "no tag scores above zero for this entry's type"})}
