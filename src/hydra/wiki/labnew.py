"""labnew.py: the Labels New entity panel (LV5-N, docs/plans/labels-v5.md): GET /labelling/types.json and
POST /labelling/new.

    types(wiki)          {types: [{name, label, group, icon, start, props, common, links}], common: [names], groups, sources: [{id, title}], icons}
    create(root, data)   {name, schema, props: {prop: [values]}, links: [{edge, side, other: H}], source: id|null, shown: 'wiki'|'bg'}
                         -> {body, h, title}

A new entity is a fact or a decision, never a guess. With a kept source it is a record (its name and properties, citing the source)
plus one relationship record per link. With no source (owner, 2026-11-19: "not ideal, but reasonable") it is a record of its
name and type only, citing nothing, so the Sources page lists it under Zero Citations; properties and links need a source.
Shown `bg` puts its H in scope.yaml `exclude`; `wiki` adds it to `include` when the scope has seeds. One history step; the
caller holds the write lock and reloads the wiki after."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from hydra import layout, propgroups

WHO = "labelling"


def types(wiki) -> dict:
    from hydra import labels
    from hydra.wiki import icons
    root = wiki.root
    ts = propgroups.types(root)
    for t in ts:
        t["links"] = propgroups.relations(t["name"], root)
    pages = list(labels._pages(root).values())
    ends = {r[2] for t in ts for r in t["links"]} | {p[5] for t in ts for p in t["props"] if p[5]}
    from hydra import schema
    ranges = {e: [n for n in schema.SCHEMA if schema.is_a(n, e)] for e in sorted(ends)}      # what each end may be: its schemas
    return {"types": ts, "ranges": ranges, "common": [n for n in propgroups.COMMON_TYPES if any(t["name"] == n for t in ts)],
            "groups": propgroups.TYPE_GROUPS, "prop_groups": propgroups.GROUPS,
            "sources": [{k: v for k, v in s.items() if k != "cited_by"} | {"n": len(s["cited_by"])} for s in labels.sources_of(root, pages)],
            "icons": {n: icons.svg(root, n, 16) for n in {t["icon"] for t in ts}}}


def _unique_id(taken, base: str) -> str:
    rid, n = base, 1
    while rid in taken:
        n += 1
        rid = f"{base}-{n}"
    return rid


def _clean(data: dict) -> dict:
    """The request, checked for shape: {name, schema, props, links, source, shown}."""
    from hydra import schema
    from hydra.labels import LabelError
    name = " ".join(str(data.get("name") or "").split())
    if not name:
        raise LabelError("Give it a name")
    kind = str(data.get("schema") or "")
    if kind not in propgroups.names():
        raise LabelError(f"{kind or 'That'} is not a type that can be made here")
    pdefs = schema.resolve(kind)["props"]
    props: dict[str, list[str]] = {}
    for p, vals in (data.get("props") or {}).items():
        vals = [" ".join(str(v).split()) for v in (vals if isinstance(vals, list) else [vals])]
        vals = [v for v in vals if v]
        if not vals:
            continue
        if p not in pdefs or pdefs[p].get("hidden") or p in propgroups.NOT_ENTRY:
            raise LabelError(f"{kind} has no property {p}")
        props[p] = vals
    links = []
    for l in data.get("links") or ():
        if not isinstance(l, dict) or not l.get("other"):
            continue
        links.append({"edge": str(l.get("edge") or ""), "side": "t" if l.get("side") == "t" else "s", "other": str(l["other"])})
    shown = str(data.get("shown") or "wiki")
    if shown not in ("wiki", "bg"):
        raise LabelError("Shown is on the wiki or background")
    from hydra.labels import STATES
    basis = {p: str(v) for p, v in (data.get("basis") or {}).items() if p in props and str(v) in STATES}   # W1
    return {"name": name, "schema": kind, "props": props, "links": links, "source": str(data.get("source") or "") or None, "shown": shown,
            "basis": basis}


def _entity_values(root, props: dict, pages: dict, recs: dict, kind: str) -> dict:
    """An entity-typed property takes the record id of the entry picked (an H), or the text as typed."""
    from hydra import labels, schema
    pdefs = schema.resolve(kind)["props"]
    out = {}
    for p, vals in props.items():
        if pdefs[p]["type"] != "entity":
            out[p] = vals
            continue
        got = []
        for v in vals:
            page = next((x for x in pages.values() if x.get("h") == v or x["body"] == v), None)
            own = labels._own(page, recs) if page else []
            got.append(own[0][0] if own else v)
        out[p] = got
    return out


def _link_record(root, d: dict, link: dict, rid: str, pages: dict, recs: dict) -> dict:
    from hydra import labels, schema, wdprops
    from hydra.labels import LabelError
    s = schema.SCHEMA.get(link["edge"])
    e = s and s.get("edge")
    if not e:
        raise LabelError(f"{link['edge'] or 'That'} is not a kind of link")
    mine, other = (e["source"], e["target"]) if link["side"] == "s" else (e["target"], e["source"])
    pdefs = schema.resolve(link["edge"])["props"]
    page = next((x for x in pages.values() if x.get("h") == link["other"] or x["body"] == link["other"]), None)
    if not page:
        raise LabelError("One of the links names an entry that is not here")
    own = labels._own(page, recs)
    if not own:
        raise LabelError(f"{page['title']} has no record of its own in this archive")
    if not schema.is_a(d["schema"], pdefs[mine]["range"]):
        raise LabelError(f"{schema.SCHEMA[d['schema']]['label']} cannot be that end of {s['label']}")
    if not schema.is_a(page["schema"], pdefs[other]["range"]):
        raise LabelError(f"{page['title']} cannot be the other end of {s['label']}")
    rec = {"schema": link["edge"], "properties": {mine: [rid], other: [own[0][0]]}}
    wdprops.stamp(rec, other, link["edge"], root)
    return rec


def _page_of(root, rid: str):
    """The page that holds record `rid` as its own, in scope or not (a new entity is out of scope until `include` names it)."""
    from hydra import resources
    want = rid.split(":", 1)[-1]
    for p in resources.read_jsonl_kept(Path(root) / layout.UNIVERSE_PARSED / "pages.jsonl"):
        if any(m.startswith("self/") and m.split("/", 1)[1].split(":", 1)[-1] == want for m in p.get("members") or ()):
            return p
    return None


def _scope(root, h: str, shown: str) -> bool:
    """Background: the H goes to scope.yaml `exclude`. On the wiki: to `include`, only when the scope has seeds (else everything shows).
    The file's comments stay: one line is added to the key's list (or the key to the end)."""
    from hydra import scope as sc
    conf = sc.load(root)
    key = "exclude" if shown == "bg" else "include"
    if shown == "wiki" and not (conf["seeds"]["collections"] or conf["seeds"]["entities"]):
        return False
    if h in conf[key]:
        return False
    f = Path(root) / layout.SCOPE
    text = f.read_text(encoding="utf-8") if f.is_file() else sc.path(root).read_text(encoding="utf-8") if sc.path(root).is_file() else ""
    lines = text.splitlines()
    at = next((i for i, l in enumerate(lines) if re.match(rf"{key}\s*:", l)), None)
    if at is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += [f"{key}:", f"  - {h}"]
    elif lines[at].split(":", 1)[1].strip().startswith("["):         # `exclude: [a, b]` on one line
        lines[at:at + 1] = [f"{key}:", *(f"  - {x}" for x in [*conf[key], h])]
    else:
        end = at
        for i in range(at + 1, len(lines)):
            if re.match(r"\s*-\s", lines[i]):
                end = i
            elif lines[i].strip() and not lines[i].lstrip().startswith("#"):
                break
        lines.insert(end + 1, f"  - {h}")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return True


def create(root, data: dict) -> dict:
    from hydra import build, history, labels, schema, stubs
    from hydra.cli.answer import set_verdict
    from hydra.labels import LabelError
    from hydra.universe import build as ubuild, review
    root = Path(root)
    d = _clean(data)
    schema.ensure_for(root)
    basis = (labels.BASES.get(d["source"] or "~sourceless") or "").lower()       # V3: "sourceless" or "assumed", kept with the step
    if d["source"] in labels.BASES:
        d["source"] = None
    if not d["source"]:
        bare = [p for p in d["props"] if p not in d["basis"]]
        if bare:
            raise LabelError("Properties need a source, or a state (Assumed, Estimated…)")
        if d["links"]:
            raise LabelError("Links need a source")
    pages, recs = labels._pages(root), labels._records(root)
    msg = f"labelling: new {schema.SCHEMA[d['schema']]['label'].lower()} {d['name']}" + ("" if d["source"] else f" [{basis}]")
    with history.hold(root, msg, WHO) as held:
        if not d["source"]:
            # owner (2026-11-19): an entity may be made without a source. It holds its name and type only, cites
            # nothing, and so stands on the Sources page under Zero Citations until a source is given. (A graduated
            # stub would be a red link in a universe, not an entity.)
            from hydra import manifest
            from hydra_mcp import core
            rid = _unique_id(recs, f"{d['schema'].lower()}-{stubs.slug(d['name']) or 'new'}")
            from hydra import wdprops
            rec = {"id": rid, "schema": d["schema"],
                   "properties": {"name": [d["name"]], **_entity_values(root, d["props"], pages, recs, d["schema"])}}
            for p in d["props"]:
                wdprops.stamp(rec, p, d["schema"], root)
            if d["basis"]:
                rec.setdefault("_meta", {})["basis"] = dict(d["basis"])
            report = core.check_records(root, [rec])
            if not report["ok"]:
                raise LabelError("; ".join(report["errors"])[:300])
            stem = f"labelling-{basis}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
            name, n = stem, 1
            while (root / layout.COLLECTIONS_DIR / f"{name}.json").exists():
                n += 1
                name = f"{stem}-{n}"
            cfile = root / layout.COLLECTIONS_DIR / f"{name}.json"
            cfile.parent.mkdir(parents=True, exist_ok=True)
            core.storable(report["records"])
            cfile.write_text(json.dumps(report["records"], indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            manifest.pin_prefix(root, name)
        else:
            if d["source"] not in labels._titles(root):
                raise LabelError("That source is not kept in this archive")
            from hydra import wdprops
            rid = _unique_id(recs, f"{d['schema'].lower()}-{stubs.slug(d['name']) or 'new'}")
            rec = {"id": rid, "schema": d["schema"],
                   "properties": {"name": [d["name"]], **_entity_values(root, d["props"], pages, recs, d["schema"])}}
            for p in d["props"]:
                wdprops.stamp(rec, p, d["schema"], root)
            if d["basis"]:                              # W1: a value the source does not state outright says so
                rec.setdefault("_meta", {})["basis"] = dict(d["basis"])
            batch = [rec, *(_link_record(root, d, l, rid, pages, recs) for l in d["links"])]
            from hydra_mcp import core
            stem = f"labelling-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
            name, n = stem, 1
            while (root / layout.COLLECTIONS_DIR / f"{name}.json").exists():
                n += 1
                name = f"{stem}-{n}"
            out = core.ingest(root, batch, {"id": d["source"]}, name)
            if not out.get("saved"):
                raise LabelError("; ".join(out.get("errors") or ["not saved"])[:300])
        if not d["source"]:
            build.build_archive(root)
        ubuild.build(root)                              # its page, so the next step (and the caller) can find it
        page = _page_of(root, rid)
        if not page:
            raise LabelError("It was saved, but its page is not built yet: reload the wiki")
        review.publish_one(root, page["body"], by=WHO)
        page = _page_of(root, rid) or page
        if _scope(root, page.get("h") or page["body"], d["shown"]):
            build.build_archive(root)
            ubuild.build(root)
            page = _page_of(root, rid) or page
    return {"body": page["body"], "h": page.get("h") or page["body"], "title": page["title"], "snapshot": held.snapshot}
