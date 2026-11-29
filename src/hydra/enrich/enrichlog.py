"""enrichlog.py — the ledger of what Enrich wrote into one entry (design D18).

Every enrichment applied to an entry (Compare, Lead, Portrait, Match, Footnotes) adds one line to
`.hydra/enrich/<H body>.jsonl`, naming exactly what it wrote, so it can be hidden, deleted or listed later:

    {"id", "enricher", "label", "source": {...}, "at", "who",
     "wrote": {"claims":  [{"collection", "record", "property", "added": [...], "removed": [...], "as": {value: name}}],
               "records": [{"collection", "id"}],            # records this enrichment created
               "files":   ["portraits/x.jpg", ...],           # under .hydra/resources/
               "rules":   [{"match": {...}, "set": {...}}],    # lines of .hydra/rules/hints.yaml
               "sections": ["s1"]}}                           # article sections of the entry

    read(root, body)                        -> the ledger, oldest first
    entries(root, body)                     -> newest first, each with `hidden`
    hide(root, body, id, on=True)           -> the verdict `hdn-<body>.<id>` (reversible; the data stays)
    plan(root, body, id)                    -> what a delete would remove and restore (writes nothing)
    delete(root, body, id)                  -> removes exactly that, one history step
    reset_plan / reset(root, body)          -> forget the entry's dismissed suggestions and kept probe answers
    suppress(root, pages)                   -> the pages with the hidden values left out (the wiki reads pages through this)
    snapshot(root) / diff(before, after)    -> the collection files' records, and what changed between two reads
"""
from __future__ import annotations

import copy
import json
import re
import time
import uuid
from pathlib import Path

from hydra import media
from hydra.shape import archetypes
from hydra.enrich import suggeststate
from hydra.build import run as build
from hydra.records import articles, entities, keeping
from hydra.archive import collections_io, layout
from hydra.archive.history import store as history
from hydra.review import decide, verdicts as vd
from hydra.review.verdicts import set_verdict
from hydra.universe import hid, redirects, review, build as ubuild
from hydra.shape import rules
from hydra.wikidata import collect

DIR = layout.ENRICH_DIR
HIDE = vd.HIDE


def path(root, body: str) -> Path:
    return Path(root) / DIR / f"{body}.jsonl"


def read(root, body: str) -> list[dict]:
    """The entry's ledger, oldest first: its live body's lines and those kept under the bodies redirected to it (a
    merged entry, before `entities.rekey` moves them), each line once."""
    out, seen = [], set()
    for b in redirects.gathered(root, body):
        f = path(root, b)
        for line in f.read_text(encoding="utf-8").splitlines() if f.is_file() else ():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("id") and row["id"] not in seen:
                seen.add(row["id"])
                out.append(row)
    return sorted(out, key=lambda r: str(r.get("at") or ""))


def _write(root, body: str, rows: list[dict]) -> None:
    """The ledger `read` gave, changed, under the live body; the files of bodies redirected to it go (their lines are
    in `rows`)."""
    live, *olds = redirects.gathered(root, body)
    for b in olds:
        path(root, b).unlink(missing_ok=True)
    f = path(root, live)
    if not rows:
        if f.is_file():
            f.unlink()
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def empty(wrote: dict) -> bool:
    return not any(wrote.get(k) for k in ("claims", "records", "files", "rules", "sections"))


def append(root, body: str, enricher: str, label: str, source: dict, wrote: dict, who: str = "wiki") -> dict:
    """One line for what an apply wrote, in the ledger of the body `entities.keep` gives. Returns it."""
    body = keeping.keep(root, body, by="enrich")
    row = {"id": "e" + uuid.uuid4().hex[:6], "enricher": enricher, "label": label, "source": source,
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "who": who,
           "wrote": {k: wrote[k] for k in ("claims", "records", "files", "rules", "sections") if wrote.get(k)}}
    _write(root, body, [*read(root, body), row])
    return row


def hide_key(body: str, eid: str) -> str:
    return f"{HIDE}{body}.{eid}"


def hidden_ids(root, body: str) -> set[str]:
    pres = tuple(f"{HIDE}{b}." for b in redirects.gathered(root, body))
    return {k.split(".", 1)[1] for k in vd.load(root)[0] if isinstance(k, str) and k.startswith(pres)}


def entries(root, body: str) -> list[dict]:
    """The ledger, newest first, each with `hidden`."""
    gone = hidden_ids(root, body)
    return [{**r, "hidden": r["id"] in gone} for r in reversed(read(root, body))]


def _find(root, body: str, eid: str) -> dict:
    row = next((r for r in read(root, body) if r["id"] == eid), None)
    if row is None:
        raise SystemExit(f"hydra: nothing was added as '{eid}' to this entry ({', '.join(r['id'] for r in read(root, body)) or 'the ledger is empty'})")
    return row


def hide(root, body: str, eid: str, on: bool = True) -> dict:
    """Hide (or show again) what one enrichment added: the page leaves its values out; nothing is deleted."""
    root = Path(root)
    _find(root, body, eid)
    body = keeping.keep(root, body, by="hide")             # a key written by H body: the H table must hold it first
    key = hide_key(body, eid)
    for b in redirects.gathered(root, body)[1:]:           # one kept under a body merged into this one: moved here
        set_verdict(root / layout.VERDICTS, hide_key(b, eid), None)
    line = set_verdict(root / layout.VERDICTS, key, "rejected" if on else None)
    history.auto(root, f"{'hide' if on else 'show'} enrichment {eid} on {body}", who="enrich")
    return {"id": eid, "hidden": bool(on), "key": key, "written": line}


# ---- reading what changed in the collections -----------------------------------------------------------

def snapshot(root) -> dict[str, dict[str, dict]]:
    """{collection: {record id: record}} of every collection file, as kept."""
    out = {}
    for name in collections_io.names(root):
        recs, _ = collections_io.read(collections_io.path(root, name))
        out[name] = {r["id"]: copy.deepcopy(r) for r in recs or () if isinstance(r, dict) and r.get("id") is not None}
    return out


def _vals(rec: dict | None, prop: str) -> list:
    v = ((rec or {}).get("properties") or {}).get(prop) or []
    return list(v) if isinstance(v, list) else [v]


def diff(before: dict, after: dict) -> dict:
    """What a write added and removed: {"claims": [...], "records": [...]}, in the ledger's own shape."""
    claims, records = [], []
    for coll, recs in after.items():
        old = before.get(coll) or {}
        for rid, rec in recs.items():
            if rid not in old:
                records.append({"collection": coll, "id": rid})
            for prop in sorted(set((rec.get("properties") or {})) | set((old.get(rid) or {}).get("properties") or {})):
                had, now = _vals(old.get(rid), prop), _vals(rec, prop)
                add = [v for v in now if v not in had]
                rem = [v for v in had if v not in now]
                if not (add or rem):
                    continue
                c = {"collection": coll, "record": rid, "property": prop, "added": add}
                if rem:
                    c["removed"] = rem
                names = {v: (_vals(recs.get(v), "name") or [None])[0] for v in add if isinstance(v, str) and v in recs and v != rid}
                names = {k: v for k, v in names.items() if v}
                if names:
                    c["as"] = names
                claims.append(c)
    return {"claims": claims, "records": records}


def shown_claims(wrote: dict) -> list[dict]:
    """The claims that are about the entry itself: not the plumbing of a record the apply created (its name, its source
    link, the source document and the records it points at)."""
    made = {(r["collection"], r["id"]) for r in wrote.get("records") or ()}
    keyed = {(c["collection"], c["record"]) for c in wrote.get("claims") or () if c["property"] == "upstream"}
    return [c for c in wrote.get("claims") or ()
            if (c["collection"], c["record"]) not in made
            or ((c["collection"], c["record"]) in keyed and c["property"] not in ("name", "sources", "upstream", "sourceUrl", "alias"))]


# ---- delete -----------------------------------------------------------------------------------------------

def _others(root, body: str, eid: str) -> list[dict]:
    return [r for r in read(root, body) if r["id"] != eid]


def _claimed(others: list[dict], coll: str, rid: str, prop: str, v) -> bool:
    return any(c["collection"] == coll and c["record"] == rid and c["property"] == prop and v in (c.get("added") or ())
               for o in others for c in (o.get("wrote") or {}).get("claims") or ())


def plan(root, body: str, eid: str) -> dict:
    """What deleting one enrichment would do now: values to remove (not another enrichment's too), values it had
    replaced to put back, records it created to drop, files, rules and sections to remove. Writes nothing."""
    root = Path(root)
    row = _find(root, body, eid)
    wrote, others = row.get("wrote") or {}, _others(root, body, eid)
    snap = snapshot(root)
    claims, shown = [], shown_claims(wrote)
    for c in wrote.get("claims") or ():
        rec = (snap.get(c["collection"]) or {}).get(c["record"])
        if rec is None:
            continue
        have = _vals(rec, c["property"])
        rm = [v for v in c.get("added") or () if v in have and not _claimed(others, c["collection"], c["record"], c["property"], v)]
        back = [v for v in c.get("removed") or () if v not in have]
        if rm or back:
            claims.append({"collection": c["collection"], "record": c["record"], "property": c["property"], "remove": rm,
                           "restore": back, "as": c.get("as") or {}, "plumbing": c not in shown})
    touched = {(c["collection"], c["record"]) for o in others for c in (o.get("wrote") or {}).get("claims") or ()}
    touched |= {(r["collection"], r["id"]) for o in others for r in (o.get("wrote") or {}).get("records") or ()}
    records = [r for r in wrote.get("records") or () if r["id"] in (snap.get(r["collection"]) or {})
               and (r["collection"], r["id"]) not in touched]
    keep_f = {f for o in others for f in (o.get("wrote") or {}).get("files") or ()}
    files = [f for f in wrote.get("files") or () if f not in keep_f and (root / layout.RESOURCES_DIR / f).is_file()]
    keep_r = [r for o in others for r in (o.get("wrote") or {}).get("rules") or ()]
    rules = [r for r in wrote.get("rules") or () if r not in keep_r]
    have_s = {s["id"] for s in articles.load(root, body)}
    sections = [s for s in wrote.get("sections") or () if s in have_s]
    return {"id": eid, "label": row.get("label") or row.get("enricher"), "claims": claims, "records": records,
            "files": files, "rules": rules, "sections": sections}


def lines(p: dict) -> list[str]:
    """A plan as plain lines, for a preview."""
    out = []
    for c in p["claims"]:
        if c.get("plumbing"):
            continue
        nm = lambda v: str(c["as"].get(v) or v)
        for v in c["remove"]:
            out.append(f"Remove {c['property']}: {nm(v)}")
        for v in c["restore"]:
            out.append(f"Put back {c['property']}: {nm(v)}")
    out += [f"Remove record {r['id']}" for r in p["records"]]
    out += [f"Remove file {f}" for f in p["files"]]
    out += ["Remove the image rule" if r.get("set") else "Remove a rule" for r in p["rules"]]
    out += [f"Remove article section {s}" for s in p["sections"]]
    return out


def _drop_rule(root: Path, rule: dict) -> bool:
    """Remove one rule's two lines from hints.yaml, as `hints set` wrote them."""
    f = root / layout.HINTS
    if not f.is_file():
        return False
    text = f.read_text(encoding="utf-8")
    block = f"  - match: {rules.flow(rule['match'])}\n    set:   {rules.flow(rule['set'])}\n"
    crlf = block.replace("\n", "\r\n")
    for b in (block, crlf):
        if b in text:
            new = text.replace(b, "", 1)
            if not re.search(r"^\s*-\s", new, re.M) and re.fullmatch(r"(\s*#[^\n]*\n)*\s*hints:\s*", new):
                new = new.replace("hints:", "hints: []", 1)
            f.write_text(new, encoding="utf-8")
            return True
    return False


def delete(root, body: str, eid: str) -> dict:
    """Remove exactly what one enrichment wrote (see `plan`), forget its ledger line and any hide, rebuild, and take
    one history step. Undo with `history restore`."""
    root = Path(root)
    p = plan(root, body, eid)
    by_coll: dict[str, dict] = {}
    for c in p["claims"]:
        by_coll.setdefault(c["collection"], {}).setdefault(c["record"], []).append(c)
    drop = {(r["collection"], r["id"]) for r in p["records"]}
    for coll in {*by_coll, *(r["collection"] for r in p["records"])}:
        f = collections_io.path(root, coll)
        recs, lns = collections_io.read(f)
        out = []
        for rec in recs or ():
            if (coll, rec.get("id")) in drop:
                continue
            for c in by_coll.get(coll, {}).get(rec.get("id"), ()):
                props = rec.setdefault("properties", {})
                vals = [v for v in _vals(rec, c["property"]) if v not in c["remove"]]
                vals += [v for v in c["restore"] if v not in vals]
                if vals:
                    props[c["property"]] = vals
                else:
                    props.pop(c["property"], None)
            out.append(rec)
        if out:
            collections_io.write(f, out, lns)
        else:
            f.unlink(missing_ok=True)                     # a collection with no record is no collection
    store = media.archive_store(root)
    for rel in p["files"]:
        if not store.delete(rel):                         # a file the store does not hold: a named file in resources/
            for g in (root / layout.RESOURCES_DIR / rel, root / layout.RESOURCES_DIR / f"{rel}.credit.json"):
                if g.is_file():
                    g.unlink()
            d = (root / layout.RESOURCES_DIR / rel).parent
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
    for r in p["rules"]:
        _drop_rule(root, r)
    _write(root, body, _others(root, body, eid))
    for b in redirects.gathered(root, body):              # the hide may be kept under a body merged into this one
        set_verdict(root / layout.VERDICTS, hide_key(b, eid), None)
    if p["claims"] or p["records"]:
        build.build_archive(root)
    ubuild.build(root)
    suggeststate._CACHE.clear()
    msg = f"delete enrichment {p['label']} ({eid})"
    if p["sections"]:
        for sid in p["sections"][:-1]:
            articles.delete(root, body, sid)
        articles.delete(root, body, p["sections"][-1])        # saves, and takes the step
        ubuild.build(root)
    else:
        history.auto(root, msg, who="enrich")
    return {"deleted": eid, **{k: p[k] for k in ("claims", "records", "files", "rules", "sections")}}


# ---- reset ---------------------------------------------------------------------------------------------------

def reset_plan(root, body: str) -> dict:
    root = Path(root)
    probes = sorted(f for d in (root / suggeststate.PROBES).glob("*") if d.is_dir() for f in d.glob(f"{body}.*"))
    return {"dismissed": sorted(suggeststate.dismissed(root, body)), "probes": [f.relative_to(root).as_posix() for f in probes],
            "decided": suggeststate.decisions_made(root, body)}


def reset(root, body: str) -> dict:
    """Forget this entry's dismissed suggestions and kept probe answers, so every enricher asks again. Writes no
    records."""
    root = Path(root)
    p = reset_plan(root, body)
    if p["dismissed"] or p["decided"]:
        review.publish_one(root, body, by="reset")
    for sid in p["dismissed"]:
        for b in redirects.gathered(root, body):
            set_verdict(root / layout.VERDICTS, suggeststate.dismissal_key(b, sid), None)
    for rel in p["probes"]:
        (root / rel).unlink(missing_ok=True)
    merges = []
    for d in p["decided"]:                                   # what Dismiss decided in Review's name: Review's own answers stay
        suggeststate._keep_made(root, body, d["id"], None)
        if d["kind"] == "archetype":
            archetypes.decide(root, body, d["archetype"], "clear")
        else:
            merges.append(d["key"])
    suggeststate._CACHE.clear()
    if merges:
        for key in merges:
            decide.answer(root, key, "clear")          # rebuilds, and takes the history step
    elif p["dismissed"] or p["probes"] or p["decided"]:
        history.auto(root, f"reset suggestions on {body}", who="enrich")
    return p


# ---- purge: start over from Wikidata -------------------------------------------------------------------------

WD = "wikidata"                                          # the archive's one Wikidata collection
WD_LEDGER = ("wikidata", "wikidata-find")                # Compare, Match


def _holds(rec: dict, qs: set[str]) -> bool:
    return any(str(u).lower().startswith("wikidata:") and str(u).rsplit(":", 1)[-1].upper() in qs for u in _vals(rec, "upstream"))


def _bare(v) -> str:
    return str(v).rsplit(":", 1)[-1]


def _name(rec: dict) -> str:
    return str((_vals(rec, "name") or _vals(rec, "title") or [rec.get("id")])[0])


def purge_plan(root, body: str, forget_match: bool = True) -> dict:
    """What a purge would remove: the `wikidata` collection's records for this entry (by its key and its ledger, never
    by name), the values and records Compare and Match wrote elsewhere, the key pin (when `forget_match`), the source
    documents nothing else cites, the Wikidata probe cache, dismissals, ledger lines and hides. Anything an own source
    states, a Commons portrait and a Wikipedia lead are not in it. Writes nothing."""
    root = Path(root)
    kinds = WD_LEDGER if forget_match else WD_LEDGER[:1]
    ledger = [r for r in read(root, body) if r.get("enricher") in kinds]
    try:
        hbody = hid.body(body)
    except ValueError:
        hbody = body
    page = entities.catalog(root).pages.get(hbody)
    if page is None:
        raise SystemExit(f"hydra: no page '{body}' in the last universe build (give a page body or an H)")
    qs = {q for q in [suggeststate._qid(page), *(str((r.get("source") or {}).get("qid") or "").upper() for r in ledger)]
          if q and re.fullmatch(r"Q\d+", q)}
    snap = snapshot(root)
    wd = snap.get(WD) or {}
    outside = lambda gone: [rec for c, recs in snap.items() for rid, rec in recs.items() if (c, rid) not in gone]
    mains = {rid for rid, rec in wd.items() if str(rid).upper() in qs or _holds(rec, qs)}
    linked = set()
    for rid in mains:
        for prop, vals in (wd[rid].get("properties") or {}).items():
            if prop in collect.BASE:
                continue
            linked |= {v for v in vals if isinstance(v, str) and v in wd and v not in mains and wd[v].get("schema") != "Article"}
    for v in sorted(linked):                             # a record some other record points at is not this entry's to remove
        mine = {(WD, x) for x in mains | linked}
        if any(_bare(v) == _bare(x) for rec in outside(mine) for ps in (rec.get("properties") or {}).values()
               for x in (ps if isinstance(ps, list) else [ps]) if isinstance(x, str)):
            linked.discard(v)
    gone = {(WD, x) for x in mains | linked}
    docs = {_bare(d) for c, rid in gone for d in _vals(snap[c][rid], "sources")}
    cited = {_bare(d) for rec in outside(gone) for d in _vals(rec, "sources")}
    drop_docs = sorted(d for d in docs - cited if d in wd and wd[d].get("schema") == "Article"
                       and str((_vals(wd[d], "title") or [""])[0]).startswith("Wikidata:"))
    facts = []
    for c, rid in sorted(gone):
        for prop, vals in (snap[c][rid].get("properties") or {}).items():
            if prop not in collect.BASE:
                facts.append({"record": rid, "property": prop, "values": [_name(wd[v]) if v in wd else str(v) for v in vals]})
    others = [r for r in read(root, body) if r not in ledger]
    claims = []
    for row in ledger:
        for c in (row.get("wrote") or {}).get("claims") or ():
            rec = (snap.get(c["collection"]) or {}).get(c["record"])
            if c["collection"] == WD or c["property"] == "upstream" or rec is None:
                continue
            have = _vals(rec, c["property"])
            rm = [v for v in c.get("added") or () if v in have and not _claimed(others, c["collection"], c["record"], c["property"], v)]
            back = [v for v in c.get("removed") or () if v not in have]
            if rm or back:
                claims.append({"collection": c["collection"], "record": c["record"], "property": c["property"], "remove": rm,
                               "restore": back, "as": c.get("as") or {}})
    pins = []
    if forget_match:
        for c, recs in snap.items():
            for rid, rec in recs.items():
                if c != WD and _holds(rec, qs):
                    pins.append({"collection": c, "record": rid, "name": _name(rec),
                                 "values": [u for u in _vals(rec, "upstream") if str(u).lower().startswith("wikidata:") and _bare(u).upper() in qs]})
    probes = sorted(f.relative_to(root).as_posix() for k in kinds for f in (root / suggeststate.PROBES / k).glob(f"{body}.*"))
    hid_ = hidden_ids(root, body)
    return {"qids": sorted(qs), "forget_match": forget_match, "facts": facts,
            "records": [{"collection": c, "id": rid, "name": _name(wd[rid]), "main": rid in mains} for c, rid in sorted(gone)],
            "docs": [{"id": d, "title": _name(wd[d])} for d in drop_docs],
            "claims": claims, "pins": pins, "probes": probes,
            "dismissed": sorted(s for s in suggeststate.dismissed(root, body) if s.split(".")[0] in kinds),
            "ledger": [r["id"] for r in ledger], "hides": sorted(r["id"] for r in ledger if r["id"] in hid_)}


def purge_empty(p: dict) -> bool:
    return not any(p[k] for k in ("records", "docs", "claims", "pins", "probes", "dismissed", "ledger"))


def purge_lines(p: dict) -> list[str]:
    out = [f"Remove {f['property']}: {', '.join(f['values'])}" for f in p["facts"]]
    out += [f"Remove record {r['name']}" for r in p["records"]]
    out += [f"Remove source {d['title']}" for d in p["docs"]]
    out += [f"Remove key {v}" for k in p["pins"] for v in k["values"]]
    out += [f"Remove {c['property']}: {', '.join(map(str, c['remove']))}" for c in p["claims"] if c["remove"]]
    return out


def purge(root, body: str, forget_match: bool = True) -> dict:
    """Remove what `purge_plan` lists, in one history step (undo with `history restore`). The entry's H is published
    first, so it holds when the key goes."""
    root = Path(root)
    p = purge_plan(root, body, forget_match)
    if purge_empty(p):
        return p
    review.publish_one(root, body, by="purge")
    gone = {(r["collection"], r["id"]) for r in p["records"]} | {(WD, d["id"]) for d in p["docs"]}
    claims: dict[tuple, list] = {}
    for c in p["claims"]:
        claims.setdefault((c["collection"], c["record"]), []).append(c)
    pins = {(k["collection"], k["record"]): set(k["values"]) for k in p["pins"]}
    for coll in sorted({c for c, _ in gone} | {c for c, _ in claims} | {c for c, _ in pins}):
        f = collections_io.path(root, coll)
        recs, lns = collections_io.read(f)
        out = []
        for rec in recs or ():
            key = (coll, rec.get("id"))
            if key in gone:
                continue
            props = rec.setdefault("properties", {})
            for c in claims.get(key, ()):
                vals = [v for v in _vals(rec, c["property"]) if v not in c["remove"]]
                vals += [v for v in c["restore"] if v not in vals]
                props[c["property"]] = vals
                if not vals:
                    props.pop(c["property"])
            if key in pins:
                vals = [v for v in _vals(rec, "upstream") if v not in pins[key]]
                props["upstream"] = vals
                if not vals:
                    props.pop("upstream")
            out.append(rec)
        if out:
            collections_io.write(f, out, lns)
        else:
            f.unlink(missing_ok=True)
    ids = set(p["ledger"])
    _write(root, body, [r for r in read(root, body) if r["id"] not in ids])
    for eid in ids:
        for b in redirects.gathered(root, body):
            set_verdict(root / layout.VERDICTS, hide_key(b, eid), None)
    for sid in p["dismissed"]:
        for b in redirects.gathered(root, body):
            set_verdict(root / layout.VERDICTS, suggeststate.dismissal_key(b, sid), None)
    for rel in p["probes"]:
        (root / rel).unlink(missing_ok=True)
    build.build_archive(root)
    ubuild.build(root)
    suggeststate._CACHE.clear()
    history.auto(root, f"purge Wikidata from {body}", who="enrich")
    return p


# ---- the page reads through this -----------------------------------------------------------------------------

def suppress(root, pages: dict[str, dict]) -> dict[str, dict]:
    """`pages` with what hidden enrichments added left out: their infobox values, lead lines, aliases and images.
    Reads the ledger of an entry only when an `hdn-` verdict names it."""
    try:
        given = vd.load(root)[0]
    except (OSError, ValueError):
        return pages
    hid_by: dict[str, set[str]] = {}
    for k in given:
        if isinstance(k, str) and k.startswith(HIDE):
            body, _, eid = k[len(HIDE):].partition(".")
            hid_by.setdefault(redirects.live(root, body), set()).add(eid)     # a merged entry's hides hold on its page
    for body, ids in hid_by.items():
        p = pages.get(body)
        if p is None:
            continue
        gone: dict[str, set[str]] = {}                       # property -> the values the hidden lines added
        made: dict[str, set[tuple]] = {}                     # property -> the (collection, record) they were written to
        files: set[str] = set()
        for row in read(root, body):
            if row["id"] not in ids:
                continue
            w = row.get("wrote") or {}
            for c in shown_claims(w):
                s = gone.setdefault(c["property"], set())
                made.setdefault(c["property"], set()).add((c["collection"], str(c["record"])))
                for v in c.get("added") or ():
                    s.add(str(v).casefold())
                    if (c.get("as") or {}).get(v):
                        s.add(str(c["as"][v]).casefold())
            files |= {Path(f).name for f in w.get("files") or ()}
        pages[body] = _without(root, p, gone, made, files, pages)
    return pages


def _from_hidden(p: dict, v: dict, homes: set[tuple]) -> bool:
    """Is every record the page cites for this value one a hidden line wrote it to? A value another record also
    states (the archive's own) stays."""
    rows = {r["n"]: r for r in p.get("citations") or ()}
    src = [rows[n] for n in v.get("cites") or () if n in rows]
    return bool(src) and all((r.get("collection"), str(r.get("record")).rsplit(":", 1)[-1]) in homes for r in src)


def _stated_elsewhere(root, props: set[str], homes: set[tuple]) -> set[str]:
    out = set()
    for coll, recs in snapshot(root).items():
        for rid, rec in recs.items():
            if (coll, str(rid)) not in homes:
                for prop in props:
                    out |= {str(v).casefold() for v in _vals(rec, prop)}
    return out


def _without(root, p: dict, gone: dict[str, set[str]], made: dict[str, set[tuple]], files: set[str], pages: dict) -> dict:
    p = dict(p)
    title = lambda v: str((pages.get(v.get("h")) or {}).get("title") or "").casefold() if v.get("h") else ""
    box = []
    for b in p.get("infobox") or ():
        bad = gone.get(b["prop"])
        if bad:
            keep = [v for v in b["values"] if not ((str(v.get("value") or "").casefold() in bad or title(v) in bad)
                                                   and _from_hidden(p, v, made[b["prop"]]))]
            if not keep:
                continue
            b = {**b, "values": keep}
        box.append(b)
    p["infobox"] = box
    text = {k for k in ("summary", "description", "alias") if k in gone}
    if text:                                                 # a line or name has no citation of its own: keep it if another record says it
        homes = set().union(*(made[k] for k in text))
        other = _stated_elsewhere(root, text, homes)
        p["lead"] = [d for d in p.get("lead") or () if not (str(d).casefold() in (gone.get("summary", set()) | gone.get("description", set()))
                                                          and str(d).casefold() not in other)]
        p["aliases"] = [a for a in p.get("aliases") or () if not (str(a).casefold() in gone.get("alias", set())
                                                                and str(a).casefold() not in other)]
    if files:
        base = lambda s: str(s).rsplit("/", 1)[-1]
        p["media"] = [m for m in p.get("media") or () if base(m["path"]) not in files]
        p["images"] = [i for i in p.get("images") or () if base(i) not in files]
    return p
