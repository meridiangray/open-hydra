"""assemble.py — a run's entities put together into one graph (hydra-docs plans/assemble.md).

    run(root, collections, confirm=False, consolidate=False, ask=None, task=None) -> what was merged, and `report`
    report(root, collections)                                                     -> {open_ends, shape, rules, said, counted}

Code first, the model only for judgement:

1. The merges a kept source settles across pages: `hydra.enrich.links.sweep` over its ASSEMBLE kinds (Merge, Resolve
   and the casts), the same rules every pass uses: a short form the page, or the chapter, names one candidate for is
   merged with both sentences kept; two candidates are a question for the person; a merge no passage settles waits as
   the build's own Review question. A name alone settles nothing.
2. The ties whose end names no record: the build's unresolved references of the run's records (with candidates they
   are Resolve questions; without, red links).
3. The graph on the run's entities by H: `checks.graph.graph_metrics` scoped to the run's records (groups of tied
   entities, entities with no tie, the findings that carry a second signal) and `checks.rules.rule_check` on those
   records (ranges, direction, kinship, vocabularies, positions). Read only; never builds: stale pages say so.

Each part comes back in counts and in `said`: short plain sentences for the step's result.

Consolidate (plans/assemble.md §4): a merge someone judged, written into the collections as one record.

    fold(records, merges)          -> {changed, removed, refused, repointed, self_ties}: the records after the merges,
                                      in memory (no file read or written)
    join_hs(root, keep, absorb)    the absorbed record's H-table row redirects to the kept one's, and what is kept under
                                      it moves there (`entities.rekey`, S4); reads the H-table only, never builds

The engine flows (hydra-mcp-testing pageflow/engine.py) fold the merges a reader settled with a quote, write the changed
collections with `amend_records` and join the Hs. `run(consolidate=True)` still refuses: it has
no merges to fold (the build's pairs are names, never proof).
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from hydra.archive import collections_io, layout, resources, writelock
from hydra.checks import graph as cgraph, rules as crules
from hydra.checks.common import View, local_id
from hydra.enrich import links
from hydra.records import entities
from hydra.schema import loader as schema
from hydra.universe import build as ubuild, layer, table

NAME_CAP = 12                 # names one `said` line lists
OPEN_CAP = 50                 # open ends listed (all are counted)
FINDING_CAP = 20              # graph and rule findings listed (all are counted)


class AssembleError(ValueError):
    pass


def _names(xs: list[str]) -> str:
    xs = list(dict.fromkeys(xs))
    more = len(xs) - NAME_CAP
    return ", ".join(xs[:NAME_CAP]) + (f" and {more} more" if more > 0 else "")


def _collections(root: Path, collections) -> list[str]:
    colls = [str(c).strip() for c in collections or () if str(c or "").strip()]
    if not colls:
        raise AssembleError("name the run's collections: Assemble works on their entities only")
    missing = [c for c in colls if not collections_io.path(root, c).is_file()]
    if missing:
        raise AssembleError(f"no collection {', '.join(missing)} in this archive (`collections` lists them)")
    return colls


# ---- the ties whose end names no record ---------------------------------------------------------------------------------

def open_ends(root, collections) -> list[dict]:
    """[{record, field, name, candidates}] for each value of a run's record that the last build linked to no record."""
    root = Path(root)
    ids = links.record_ids(root, collections)
    out, seen = [], set()
    for r in resources.read_jsonl(root / layout.LEDGER_JSONL):
        if r.get("rel") != "references" or r.get("status") not in ("unresolved", "ambiguous"):
            continue
        rid = local_id(r.get("record"))
        key = (rid, r.get("prop"), r.get("value"))
        if rid in ids and key not in seen:
            seen.add(key)
            out.append({"record": rid, "field": r.get("group") or f"{r.get('schema')}.{r.get('prop')}",
                        "name": str(r.get("value") or ""), "candidates": len(r.get("candidates") or ())})
    return sorted(out, key=lambda x: (x["name"].lower(), x["record"], x["field"]))


# ---- the graph's shape on the run's entities ---------------------------------------------------------------------------

def _shape(root: Path, ids: set[str]) -> dict:
    view = View(root)
    if view.stale:
        return {"stale": True, "why": view.why}
    runs = {view.body[r] for r in ids if r in view.body and view.body[r] in view.graph.listed}
    is_event = lambda b: schema.is_a(view.graph.pages[b].get("schema") or "Thing", "Event")
    events = sorted(b for b in runs if is_event(b))
    ents = sorted(b for b in runs if not is_event(b))
    gm = cgraph.graph_metrics(root, scope=sorted(ids))
    nodes = (gm.get("snapshot") or {}).get("nodes") or {}
    title = lambda b: view.graph.pages[b]["title"]
    tied = [b for b in ents if (nodes.get(view.h(b)) or {}).get("degree")]
    alone = sorted((b for b in ents if b not in set(tied)), key=title)
    groups = Counter(nodes[view.h(b)]["component"] for b in tied)
    return {"stale": False, "entities": len(ents), "events": len(events), "tied": len(tied),
            "groups": sorted(groups.values(), reverse=True),
            "untied": [{"h": view.h(b), "title": title(b)} for b in alone],
            "findings": [{k: f.get(k) for k in ("measure", "what", "entities", "records")} for f in gm.get("findings") or ()]}


def _rules(root: Path, ids: set[str]) -> dict:
    got = crules.rule_check(root, records=sorted(ids))
    fs = got.get("findings") or []
    return {"count": len(fs), "by_rule": dict(Counter(f.get("rule") for f in fs)),
            "findings": [{k: f.get(k) for k in ("rule", "severity", "what", "records")} for f in fs[:FINDING_CAP]]}


def _said(ends: list[dict], shape: dict, rules: dict) -> list[str]:
    out = []
    red = [e for e in ends if not e["candidates"]]
    if ends:
        out.append(f"Open ends: {len(ends)} ties name no record that fits ({len(red)} red links, {len(ends) - len(red)} with "
                   f"candidates): " + _names([f"“{e['name']}” in {e['field']} ({e['record']})" for e in ends]) + ".")
    else:
        out.append("Open ends: every tie of the run names a record.")
    if shape.get("stale"):
        out.append(f"Shape: not read, the pages are older than the records ({shape.get('why')}); build, then ask again.")
    else:
        g = shape["groups"]
        head = f"Shape: the run's {shape['entities']} entities"
        if g:
            head += f" sit in {len(g)} group{'s' if len(g) != 1 else ''} of tied entities (" + ", ".join(map(str, g[:8])) + \
                (", …" if len(g) > 8 else "") + ")"
        out.append(head + (f"; {len(shape['untied'])} have no tie: " + _names([u["title"] for u in shape["untied"]])
                           if shape["untied"] else "; every one has a tie") + "."
                   + (f" {shape['events']} events tie their participants." if shape["events"] else ""))
        for f in shape["findings"][:FINDING_CAP]:
            out.append(f"Graph: {f['what']}")
    if rules["count"]:
        out.append(f"Rules: {rules['count']} finding{'s' if rules['count'] != 1 else ''} ("
                   + ", ".join(f"{n} {r}" for r, n in sorted(rules["by_rule"].items(), key=lambda kv: -kv[1])) + ").")
        out += [f"Rules: {f['what']}" for f in rules["findings"]]
    else:
        out.append("Rules: no finding on the run's records.")
    return out


def report(root, collections) -> dict:
    """The run's open ends, its graph's shape and the rule check, read only."""
    root = Path(root)
    colls = _collections(root, collections)
    ids = links.record_ids(root, colls)
    ends = open_ends(root, colls)
    shape = _shape(root, ids)
    rules = _rules(root, ids)
    counted = {"records": len(ids), "open_ends": len(ends), "red_links": sum(1 for e in ends if not e["candidates"]),
               "rule_findings": rules["count"]}
    if not shape.get("stale"):
        counted |= {"entities": shape["entities"], "groups": len(shape["groups"]), "untied": len(shape["untied"]),
                    "graph_findings": len(shape["findings"])}
    return {"collections": colls, "open_ends": ends[:OPEN_CAP], "shape": shape, "rules": rules, "counted": counted,
            "said": _said(ends, shape, rules)}


# ---- the pass -----------------------------------------------------------------------------------------------------------

def _merge_line(sw: dict) -> str:
    if sw.get("preview"):
        by = lambda a: [r["title"] for r in sw["rows"] if r["action"] == a]
        c = sw["counts"]
        return (f"Merges and links: {sw['total']} open; {c['apply']} to apply" + (f" ({_names(by('apply'))})" if c["apply"] else "")
                + f", {c['ask']} to ask" + (f" ({_names(by('ask'))})" if c["ask"] else "")
                + f", {c['wait']} waiting in Review.")
    c = sw["counts"]
    titles = [a.get("title") or a.get("key") for a in sw.get("applied") or ()]
    return (f"Merges and links: {c['applied']} applied" + (f" ({_names(titles)})" if titles else "")
            + f", {c['asked']} asked, {c['waiting']} waiting in Review"
            + (f", {c['errors']} failed" if c["errors"] else "") + f"; {sw.get('left')} left unhandled.")


def refuse_consolidate() -> None:
    """`run(consolidate=True)` has no merges of its own to fold: the build's pairs are names, and a name is never proof.
    The fold takes merges a reader settled with a quote (`fold`, `join_hs`: the Assemble engine flow)."""
    raise AssembleError("consolidate is not run from here: it folds merges a reader settled with a quote, and this pass "
                        "has only the build's name pairs. Nothing was written; run the Assemble flow "
                        "(pageflow engine.py --flow assemble), which folds them with assemble.fold and join_hs")


# ---- the fold: a judged merge written as one record (plans/assemble.md §4) ---------------------------------------------

NAME_PROPS = ("name",)
ALIAS = "alias"
STATED = ("date", "country", "gender")     # a value both records state and disagree on refuses the merge


def _tail(x) -> str:
    return str(x).rpartition(":")[2]


def _schema_fits(keep: str, absorb: str) -> bool:
    """The kept record's schema is the absorbed one's or a narrower kind of it (a Company absorbs an Organization)."""
    return schema.is_a(keep, absorb)


def _conflict(keep: dict, absorb: dict) -> str | None:
    props = schema.resolve(keep["schema"])["props"]
    kp, ap = keep.get("properties") or {}, absorb.get("properties") or {}
    for p in sorted(set(kp) & set(ap)):
        if (props.get(p) or {}).get("type") in STATED and kp[p] and ap[p] and not set(map(str, kp[p])) & set(map(str, ap[p])):
            return f"they state different {p}: {', '.join(map(str, kp[p]))} / {', '.join(map(str, ap[p]))}"
    return None


def _union(a: list, b: list) -> list:
    return list(dict.fromkeys([*a, *b]))


def _folded(keep: dict, absorb: dict) -> dict:
    """`keep` with `absorb` folded in: its names become aliases, every other value joins (in order, once), notes kept
    word for word as their own values, its id and referents in `referents`, its basis where keep has none."""
    props = schema.resolve(keep["schema"])["props"]
    out = {**keep, "properties": {k: list(v) for k, v in (keep.get("properties") or {}).items()}}
    kp = out["properties"]
    names = set(map(str, kp.get("name") or ()))
    for p, vals in (absorb.get("properties") or {}).items():
        vals = list(vals or ())
        if p in NAME_PROPS:
            new = [v for v in vals if str(v) not in names]
            if new:
                kp[ALIAS] = _union(kp.get(ALIAS) or [], new)
        elif p in props:
            kp[p] = _union(kp.get(p) or [], vals)
    if kp.get(ALIAS):
        kp[ALIAS] = [a for a in kp[ALIAS] if str(a) not in names]
        if not kp[ALIAS]:
            del kp[ALIAS]
    out["referents"] = sorted({*(keep.get("referents") or ()), str(absorb["id"]), *(absorb.get("referents") or ())})
    if absorb.get("basis"):
        out["basis"] = {**absorb["basis"], **(keep.get("basis") or {})}
    return out


def fold(records: dict, merges) -> dict:
    """The records after `merges` ([(keep id, absorb id)], local ids), in memory. `records`: every record that may be
    folded or may link to one ({id: record}, as the collections write them). A chain (C into B, B into A) folds into its
    last survivor. Refused, and listed with why: an id no record has, a record into itself, a schema the kept one
    cannot hold, a stated date, country or gender the two disagree on. Every value that names an absorbed id names its
    survivor; a relationship whose two ends become one entity is removed (`self_ties`).
    -> {changed: {id: record}, removed: [ids], refused: [{keep, absorb, why}], repointed: n, self_ties: [ids]}"""
    recs = {str(k): v for k, v in records.items()}
    into: dict[str, str] = {}
    live = lambda x: live(into[x]) if x in into else x
    changed: dict[str, dict] = {}
    refused = []
    for keep, absorb in merges:
        k, a = live(str(keep)), live(str(absorb))
        why = ("no record " + (k if k not in recs else a)) if k not in recs or a not in recs else \
            "they are one record already" if k == a else \
            f"a {recs[k]['schema']} cannot hold a {recs[a]['schema']}" if not _schema_fits(recs[k]["schema"], recs[a]["schema"]) else \
            _conflict(recs[k], recs[a])
        if why:
            refused.append({"keep": str(keep), "absorb": str(absorb), "why": why})
            continue
        recs[k] = changed[k] = _folded(recs[k], recs[a])
        into[a] = k
        changed.pop(a, None)
    removed = sorted(into)
    gone = {a: live(a) for a in into}
    repointed, self_ties = 0, []
    for rid, r in list(recs.items()):
        if rid in gone:
            continue
        hit = False
        props = {}
        for p, vals in (r.get("properties") or {}).items():
            new = []
            for v in vals or ():
                t = _tail(v) if isinstance(v, str) else None
                if t in gone:
                    head = str(v)[:-len(t)]
                    v, hit = head + gone[t], True
                    repointed += 1
                new.append(v)
            props[p] = list(dict.fromkeys(new)) if hit else new
        if not hit:
            continue
        edge = (schema.SCHEMA.get(r["schema"]) or {}).get("edge") or {}
        a, b = (props.get(edge.get("source")) or [None])[0], (props.get(edge.get("target")) or [None])[0]
        if a and b and _tail(a) == _tail(b):                 # a tie of an entity to itself
            self_ties.append(rid)
            continue
        recs[rid] = changed[rid] = {**r, "properties": props}
    for rid in self_ties:
        changed.pop(rid, None)
    return {"changed": changed, "removed": removed + sorted(self_ties), "refused": refused, "repointed": repointed,
            "self_ties": sorted(self_ties), "into": gone}


def join_hs(root, keep: str, absorb: str, by: str = "assemble") -> dict | None:
    """After a fold: the H-table row that holds the absorbed record redirects to the kept record's row (as `universe
    merge` writes it: the survivor decided, holding both), and what the archive kept under the absorbed H moves to the
    survivor (`entities.rekey`). When only the absorbed record has a row, that row becomes the kept record's. Reads and
    writes the H-table only; no universe build. None when the absorbed record has no row (a computed H keeps nothing).
    Holds the archive write lock from load to save (B358)."""
    root = Path(root)
    with writelock.hold(root):
        return _join_hs(root, keep, absorb, by)


def _join_hs(root: Path, keep: str, absorb: str, by: str) -> dict | None:
    rows = table.load(root)
    held = lambda rid: next((b for b, r in rows.items() if not r.get("redirect")
                             and any(str(m).startswith(layer.SELF + "/") and _tail(m) == rid for m in r.get("members") or ())), None)
    gone, kb = held(absorb), held(keep)
    if gone is None or gone == kb:
        return None
    ref = next(m for m in rows[gone]["members"] if _tail(m) == absorb)
    keep_ref = ref[:-len(absorb)] + keep
    if kb is None:
        row = table.promote(rows, gone, "d", anchor=keep_ref, members=[keep_ref], by=by)
        row["anchor"] = keep_ref
        table.save(root, rows)
        return {"h": row["h"], "kept": True, "moved": []}
    members = sorted((set(rows[kb]["members"]) | set(rows[gone]["members"])) - {ref})
    row = table.promote(rows, kb, "d", anchor=rows[kb]["anchor"], members=members, by=by)
    row["not"] = [x for x in row.get("not") or [] if x != gone]
    rows[gone]["redirect"] = kb
    rows[gone]["not"] = [x for x in rows[gone].get("not") or [] if x != kb]
    table.save(root, rows, why={kb: ("merge", gone)})
    moved = entities.rekey(root, gone, kb, confirm=True, by=by)
    return {"h": row["h"], "from": rows[gone]["h"], "moved": [m.line() for m in moved]}


def run(root, collections, confirm: bool = False, consolidate: bool = False, ask=None, task: str | None = None,
        run_tool=None) -> dict:
    """Preview (no writes, no build) or, with `confirm`, the pass: apply what a passage settles, ask the rest, rebuild,
    then read the graph again. `consolidate` refuses until it can be done whole."""
    root = Path(root)
    colls = _collections(root, collections)
    if consolidate:
        refuse_consolidate()
    sw = links.sweep(root, colls, wikidata=False, confirm=confirm, ask=ask, task=task, run_tool=run_tool,
                     kinds=links.ASSEMBLE)
    if confirm and not ubuild.pages_current(root):
        ubuild.build(root)
    rep = report(root, colls)
    merges = {k: sw.get(k) for k in (("rows", "counts", "total") if not confirm else
                                     ("applied", "asked", "waiting", "errors", "counts", "left", "unhandled"))}
    out = {**({"preview": True} if not confirm else {}), "merges": merges, **rep,
           "said": [_merge_line(sw), *rep["said"]]}
    if not confirm:
        out["next"] = "call again with confirm=true: it applies the rows marked apply and asks the rows marked ask"
    return out
