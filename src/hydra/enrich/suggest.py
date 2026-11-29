"""suggest.py — what could be done for one entry: casts, probes and links (design D2, hydra-docs/docs/session/designs.md).

One module computes the list for the wiki's Suggestions drawer and for the MCP, so an agent sees what a
person sees. `suggestions()` reads only the last build (`.hydra/parsed`, `universe/.parsed`), once per build
stamp, and never touches the network. Everything is declared:

    .hydra/rules/casts.yaml       Transform: a value in the entry becomes a typed entity (rule id = label)
    .hydra/rules/enrichers.yaml   Enrich: ask an outside source, map the answer onto fields (`label` = label)
    (an archive's own file replaces the one hydra ships in .hydra/rules/defaults/)

A cast is offered only when a rule exists for the field AND its lookup returns something; a bare name is never
cast. Link is Merge (the pairs Review asks about) and Resolve (a linked name with no record, searched in the
archive and universe; "new" is the last candidate).

    suggestions(root, body)            -> [{tab, kind, rule, id, icon, label, tip, preview, apply}]
    cast(root, body, rule, value)      -> the cast with its candidates, for any value (local lookups only)
    probe(root, body, enricher, fetchers=None) -> {raw, mapped, ...}: the one call that may use the network
    enrichers(root)                    -> [{id, label, tip, needs, source}]
    apply(root, body, id, picks)       -> {tool, args}: the existing operation that writes it (writes nothing)
    dismiss(root, body, id)            -> a Merge is Review's "Different", a Classify the archetype's "No", else `sug-<body>.<id>: rejected` (one history step)

    run(root, tool, args)              -> what the operation wrote, for the tools in LOCAL (below)

`apply` names an operation: a hydra-mcp tool, or one of LOCAL, which `run` performs; None when no operation writes
that yet. Compare imports the ticked properties into the archive's one `wikidata` collection (`wikidata_import`),
Lead keeps the article as a source and writes its first paragraph as an imported article section (`article_import`),
Resource keeps each cited reference as a source and swaps it in (`swap_wikipedia_refs`).
"""
from __future__ import annotations

import contextvars
import difflib
import json
import os
import threading
from hydra.text import a as article
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

from hydra import media
from hydra.shape import archetypes
from hydra.enrich import enrichlog, labels
from hydra.build import gencache
from hydra.records import articles, entities
from hydra.sources import citations, provenance
from hydra.schema import loader as schema
from hydra.archive import collections_io, layout, resources, writelock
from hydra.archive.history import store as history
from hydra import text as text_mod
from hydra.api import edits, sources
from hydra.api.errors import IngestError
from hydra.schema import keys as hkeys
from hydra.records import stubs as st
from hydra.identity import coref, types
from hydra.review import decide, verdicts as vd
from hydra.geo import register as geo_register, worker as gworker
from hydra.records.ingest import schema_name  # a page built before a type was renamed still says the old name
from hydra.universe import build as ubuild, hid, review
from hydra.wikidata import api, collect, mapping, read
from hydra.wikidata.api import UA

from hydra.enrich.suggeststate import (KEY, MADE, PROBES, _CACHE, _keep_made, _made, _qid, rule_of, suggestion_id,  # noqa: F401  (moved down; names kept)
                                decisions_made, dismissal_key, dismissed)
from hydra.enrich.castrules import CASTS, ENRICHERS, SHIPPED, _enrichers, _rules, casts, enrichers  # noqa: F401  (moved down; names kept)

TABS = ("graduate", "enrich", "link")
ICONS = {"locate": "place", "appoint": "post", "affiliate": "member", "identify": "key", "classify": "tag",
         "wikidata": "wikidata", "wikidata-find": "search", "wikipedia": "wikipedia", "commons": "image",
         "footnotes": "source", "places": "place", "merge": "same", "coref": "same", "resolve": "link"}
LOCAL = ("wikidata_import", "article_import", "swap_wikipedia_refs", "portrait_import")
_PLACES: dict[tuple, list[dict]] = {}              # the register is slow to scan for a town: asked once per text
_PENDING: set = set()                                # texts the place worker is matching now
_PLOCK = threading.Lock()
_DEFER = contextvars.ContextVar("hydra_suggest_defer", default=False)    # True: a place not matched yet is pending, not waited for


# ---- the build, read once per stamp -------------------------------------------------------------------

def _stamp(root: Path, cat: entities.Catalog) -> tuple:
    """What the context was read from: the pages (the catalog's build), the archive build's files and the rules a person
    edits. Under a live wiki the archive build's part is its generation and the rules are compared once per request
    (gencache), not on every call."""
    gen = gencache.generation(root)
    if gen is not None:
        rules = lambda: _files(root, (CASTS, ENRICHERS, layout.KEYS))
        return ("gen", gen, cat.build_id, gencache.kept(root, "suggest.rules", rules, authored=rules))
    return (cat.build_id, *_files(root, (layout.BUILD_YAML, layout.LEDGER_JSONL, layout.IDENTICAL_JSONL, CASTS,
                                         ENRICHERS, layout.KEYS)))


def _files(root: Path, rels) -> tuple:
    out = []
    for rel in rels:
        p = root / rel
        out.append((p.stat().st_mtime_ns, p.stat().st_size) if p.is_file() else None)
    return tuple(out)


def _norm(text) -> str:
    return " ".join(types.norm_text(str(text)).split())


def _slugify(text) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _norm(text)).strip("-")[:48] or "x"



def _schema(root) -> None:
    schema.ensure_for(root)                    # loaded once before serving; a page render must not load again

def _ctx(root) -> dict:
    root = Path(root)
    cat = entities.catalog(root)                # current: an archive build of a universe of one writes the canon alone, and its old pages hold the old record ids
    stamp = _stamp(root, cat)
    hit = _CACHE.get(str(root.resolve()))
    if hit and hit[0] == stamp:
        return hit[1]
    if not cat.report.get("pages_built"):
        raise SystemExit(f"hydra: {root} has no universe pages; build the universe first: hydra-ctl universe build {root}")
    _schema(root)
    pages = dict(cat.pages)                     # the catalog's pages: read only
    by_title: dict[str, list[str]] = defaultdict(list)
    by_record: dict[str, str] = {}
    countries: Counter = Counter()
    kinds: dict[str, list] = {"Position": [], "Organization": []}
    for b, p in pages.items():
        k = "Position" if p["schema"] == "Position" else "Organization" if _is(p, "Organization") else None
        for n in [p["title"], *(p.get("aliases") or [])]:
            if b not in by_title[_norm(n)]:
                by_title[_norm(n)].append(b)
            if k and _norm(n):
                kinds[k].append((_norm(n), b))
        for m in p.get("members") or ():
            by_record[m.split("/", 1)[-1]] = b
        for box in p.get("infobox") or ():
            if box["type"] == "country":
                countries.update(str(v["value"]).upper() for v in box["values"])
    ctx = {"root": root, "pages": pages, "by_title": by_title, "by_record": by_record, "kinds": kinds,
           "countries": [c for c, _ in countries.most_common(5)], "built": {}, "keys": hkeys.load(root)}
    ctx["stubs"] = _stub_rows(root, pages, by_record)
    ctx["merges"] = _merge_rows(root)
    ctx["wiki"] = _wiki_only(root, pages)
    ctx["archetypes"] = None                              # measured on first use (the slow one)
    _CACHE[str(root.resolve())] = (stamp, ctx)
    return ctx


def _stub_rows(root: Path, pages: dict, by_record: dict) -> dict[str, list[dict]]:
    """{body: [{slug, name, links, fields, fits, ids}]}: each stub, under the pages whose records link to it."""
    try:
        found = {s["slug"]: s for s in st.found(root)}
    except (OSError, ValueError):
        return {}
    if not found:
        return {}
    rows = [r for r in resources.read_jsonl_kept(root / layout.LEDGER_JSONL)
            if r.get("rel") == "references" and r.get("status") == "unresolved" and not r.get("candidates")]
    mine = {r["record"] for r in rows if r.get("record")}
    titles = {_norm(p["title"]): b for b, p in pages.items()}
    claims: dict[str, set] = defaultdict(set)
    for c in resources.read_jsonl_kept(root / layout.CLAIMS_JSONL):
        if c.get("record") in mine and isinstance(c.get("value"), str):
            claims[c["record"]].add(_norm(c["value"]))
    out: dict[str, dict] = defaultdict(dict)
    for r in rows:
        s = st.slug(r.get("value") or "")
        if s not in found:
            continue
        owners = {by_record[r["record"]]} if r.get("record") in by_record else set()
        owners |= {titles[n] for n in claims.get(r.get("record"), ()) if n in titles and n != _norm(r.get("value"))}
        for b in owners:
            out[b].setdefault(s, {**found[s], "ids": []})["ids"].append(r["id"])
    return {b: list(v.values()) for b, v in out.items()}


def _merge_rows(root: Path) -> dict[str, list[dict]]:
    from hydra.cli import todo  # lazy: upward
    try:
        rows = todo.collect(root)["merges"]
    except SystemExit:
        return {}
    out: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("status") in ("proposed", "confirmed-stale"):
            out[r["a"]].append(r)
            out[r["b"]].append(r)
    return out


def _wiki_only(root: Path, pages: dict) -> dict[str, dict]:
    try:
        return {e["body"]: e for e in provenance.report(pages, top=0)["entries"] if e["wikipedia_only"]}
    except (OSError, KeyError, ValueError, SystemExit):
        return {}


def _pending_archetypes(ctx: dict) -> dict[str, list[dict]]:
    """{body: [{id, label, score, met}]}: the archetypes an entry fits that nobody has said yes or no to."""
    if ctx["archetypes"] is None:
        out: dict = {}
        try:
            defs = archetypes.definitions(ctx["root"])
            for b, by in archetypes.measure(ctx["root"], ctx["pages"], defs).items():
                for aid, x in by.items():
                    if not x["said"] and x["score"] >= defs[aid]["fit"]:
                        out.setdefault(b, []).append({"id": aid, "label": defs[aid].get("label") or aid, "score": x["score"],
                                                      "met": [archetypes.explain(defs[aid], i, defs) for i in x["met"]]})
        except (OSError, ValueError, KeyError, SystemExit):
            out = {}
        ctx["archetypes"] = out
    return ctx["archetypes"]


# ---- reading a page ---------------------------------------------------------------------------------

def _values(page: dict, prop: str) -> list[str]:
    return [str(v["value"]) for b in page.get("infobox") or () if b["prop"] == prop for v in b["values"] if v.get("value")]


def _is(page: dict, parent: str) -> bool:
    return page.get("schema") in schema.SCHEMA and parent in schema.SCHEMA and schema.is_a(page["schema"], parent)


def _urls(page: dict, site: str = "wikipedia.org") -> list[str]:
    urls = _values(page, "sourceUrl")
    for c in page.get("citations") or ():
        urls += list(c.get("urls") or [])
    return list(dict.fromkeys(u for u in urls if provenance.origin(u) == site and (site != "wikipedia.org" or "/wiki/" in u)))


def _record_id(page: dict) -> str | None:
    """The page's own record in this archive (what a ref pin names), if it has one."""
    m = next((m for m in page.get("members") or () if m.startswith("self/")), None)
    return m.split("/", 1)[1] if m else None


def _where(page: dict) -> str:
    return "archive" if _record_id(page) else "universe"


def _cand(page: dict) -> dict:
    return {"source": _where(page), "body": page["body"], "h": page["h"], "title": page["title"],
            "schema": page["schema"], "record": _record_id(page)}


def _s(tab, kind, rule, key, label, tip, preview, apply) -> dict:
    return {"tab": tab, "kind": kind, "rule": rule, "id": suggestion_id(rule, key), "icon": ICONS.get(rule, "tag"),
            "label": label, "tip": tip, "preview": preview, "apply": apply}


# ---- lookups (local only) -----------------------------------------------------------------------------

def _register():
    return geo_register, geo_register.store()


def places_for(root, text: str, countries: list[str]) -> list[dict]:
    """The local register's candidates for a place written as text ("Galveston, Texas"): at most three, best
    first. A qualifier after a comma narrows the search (a country, else a region of a country the entry or
    the archive already names). No network: the register is data kept on this machine."""
    memo = (str(text), tuple(countries))
    if memo in _PLACES:
        return _PLACES[memo]
    w = gworker.active()
    if w is None:                                           # no live wiki here: matched in place
        _PLACES[memo] = _places_for(text, countries)
        return _PLACES[memo]
    args = {"text": str(text), "countries": list(countries)}
    if _DEFER.get():                                        # the entry on screen: the worker matches it, the band asks again
        with _PLOCK:
            if memo not in _PENDING:
                _PENDING.add(memo)

                def done(got, error):
                    if error is None:
                        _PLACES[memo] = got
                    else:                                   # matched in place instead, as without a worker
                        _PLACES[memo] = _places_for(text, countries)
                    _PENDING.discard(memo)
                w.submit("places", args, done)
        return None
    try:
        got = w.call("places", args, timeout=300)
    except Exception:
        got = _places_for(text, countries)
    _PLACES[memo] = got
    return got


def _places_for(text: str, countries: list[str]) -> list[dict]:
    try:
        register, reg = _register()
    except Exception:
        return []
    parts = [p.strip() for p in str(text).split(",") if p.strip()]
    if not parts:
        return []
    name, quals = parts[0], parts[1:]
    scopes: list[str | None] = []
    try:
        if not quals:
            scopes = [f"iso3166:{c}" for c in countries] or [None]
        else:
            adm0 = reg.match(quals[-1])
            if adm0:
                scopes = [adm0[0]["key"]]
            else:
                for c in countries:
                    scopes += [r["key"] for r in reg.match(quals[-1], f"iso3166:{c}", "adm1")[:1]]
        found = []
        for sc in scopes:
            found += reg.match(name) if sc is None else reg.match(name, sc)
    except register.RegisterError:
        return []
    keep = {}
    for c in sorted(found, key=lambda c: -c["score"]):
        keep.setdefault(c["key"], {k: c.get(k) for k in ("key", "name", "level", "placeType", "within", "score")})
    return list(keep.values())[:3]


def _by_name(ctx: dict, text: str, to: str, loose: bool = False) -> list[dict]:
    """Pages of schema `to` (or a subtype) whose title or alias is the text; with `loose`, whose name the text
    begins with (`Minister of Energy, 2020`)."""
    t = _norm(text)
    hits: dict[str, int] = {}
    for b in ctx["by_title"].get(t, ()):
        hits[b] = len(t)
    if loose:
        for nn, b in ctx["kinds"].get("Position" if to == "Position" else "Organization", ()):
            if len(nn) >= 8 and t.startswith(nn + " ") and b not in hits:
                hits[b] = len(nn)
    out = [ctx["pages"][b] for b, _ in sorted(hits.items(), key=lambda x: -x[1])]
    return [p for p in out if p["schema"] == to or _is(p, to)]


def _held(page: dict, ctx: dict, edge: str, body: str | None = None, role: str | None = None) -> bool:
    return any(schema_name(r.get("edge")) == edge and (body is None or r.get("other") == body) and (role is None or r.get("role") == role)
               for r in page.get("relations") or ())


def _lookup(ctx: dict, page: dict, rule: dict, field: str, value: str) -> list[dict]:
    """The candidates the rule's lookups return for one value, local data only; [] when none."""
    to, out = rule.get("to"), []
    for where in rule.get("lookup") or ():
        if where in ("archive", "universe") and to in schema.SCHEMA:
            out += [c for c in map(_cand, _by_name(ctx, value, to, loose=to == "Position")) if c["source"] == where
                    and c["body"] != page["body"]]
        elif where == "register":
            countries = [str(c).upper() for c in _values(page, "country") + _values(page, "nationality")] + ctx["countries"]
            got = places_for(ctx["root"], value, list(dict.fromkeys(countries)))
            if got is None:                                 # being matched (the place worker): asked again when ready
                ctx.setdefault("cold", set()).add(page["body"])
                got = []
            out += [{"source": "register", "key": c["key"], "title": c["name"], "level": c["level"],
                     "within": c["within"], "score": c["score"], "schema": to} for c in got]
        elif where == "keys":
            ns = hkeys.by_property(ctx["keys"]).get(field.split(".")[-1])
            ns = ns.get("ns") if isinstance(ns, dict) else ns
            if ns and not any(k.get("ns") == ns for k in page.get("keys") or ()):
                out.append({"source": "keys", "key": f"{ns}:{hkeys.norm(ctx['keys'], ns, value)}", "title": value})
    return out


def _link_role(rule: dict, prop: str) -> str | None:
    link = rule.get("link")
    if isinstance(link, dict):
        roles = next(iter(link.values()))
        return (roles or {}).get(prop) or (roles or {}).get("default") if isinstance(roles, dict) else str(roles)
    return None


def _field_provenance(root, page: dict, prop: str, value: str) -> dict:
    """`sources` (and `notes`, the quote) of the records that state a field's value, for a relationship made from it:
    what the new record rests on is what the field rested on. {} when none of those records is this archive's."""
    if root is None:
        return {}
    cites = {n for b in page.get("infobox") or () if b["prop"] == prop for v in b["values"]
             if str(v.get("value") or "").strip() == value for n in v.get("cites") or ()}
    rows = [page["citations"][n - 1] for n in sorted(cites) if 0 < n <= len(page.get("citations") or ())]
    if not rows:
        return {}
    pins = citations.load(root)
    srcs: list[str] = []
    quotes: list[str] = []
    for c in rows:
        coll, rid = c.get("collection"), str(c.get("record") or "")
        f = collections_io.path(root, coll) if coll else None
        if f is None or not f.is_file():
            continue
        plain = rid.split(":", 1)[-1]
        rec = next((r for r in collections_io.read(f)[0] if r.get("id") in (rid, plain)), None)
        if rec is None:
            continue
        srcs += [str(s) for s in (rec.get("properties") or {}).get("sources") or ()]
        srcs += [s for (r, s) in pins if r in (rid, plain, f"{rid.split(':', 1)[0]}:{plain}")]
        if citations.shown_quote(c.get("quote")):
            quotes.append(citations.shown_quote(c["quote"]))
    out: dict = {}
    if srcs:
        out["sources"] = list(dict.fromkeys(srcs))
    if quotes and srcs:
        out["notes"] = list(dict.fromkeys(quotes))
    return out


def _cast_apply(page: dict, rule_id: str, rule: dict, prop: str, value: str, cand: dict, root=None) -> dict | None:
    """The existing operation that writes this cast, for one candidate."""
    if rule_id == "locate":
        loc = {"register": cand["key"]} if cand["source"] == "register" else {"place": cand["h"]}
        return {"tool": "site", "args": {"geolinks": [{"entity": page["h"], "role": _link_role(rule, prop) or "held",
                                                       "location": loc}]}}
    if rule_id in ("appoint", "affiliate"):
        # the ends are the record ids of the two entries the person picked, never their titles: a title is
        # resolved again by name on save, and lands on a namesake or becomes a review question
        mine, theirs = _record_id(page), cand.get("record")
        if not mine or not theirs:
            return {"tool": None, "args": {}, "note": "that entry is in the universe, not this archive: "
                    "no record of this archive can name it yet" if not theirs else
                    "this entry has no record in this archive to link from"}
        schema_, ends = ("Occupancy", ("holder", "post")) if rule_id == "appoint" else ("Employment", ("employee", "employer"))
        props = {ends[0]: [mine], ends[1]: [theirs], **_field_provenance(root, page, prop, value)}
        return {"tool": "save", "args": {"records": [{"schema": schema_, "properties": props}]}}
    return None                                         # identify: no operation adds a key to a record yet


def _graduate(page: dict, ctx: dict):
    for rid, rule in casts(ctx["root"]).items():
        label = rid.title()
        fields = rule.get("from")
        if fields == "archetype":
            for a in _pending_archetypes(ctx).get(page["body"], ()):
                yield _s("graduate", "cast", rid, _slugify(a["id"]), label,
                         f"{page['schema']} → {a['label']} (archetype), awaiting yes or no; {len(a['met'])} sign(s) met.",
                         {"field": None, "value": page["schema"], "candidates": [{"source": "archetypes", **a}]},
                         {"tool": "archetypes.decide", "args": {"body": page["body"], "archetype": a["id"], "choice": "yes"}})
            continue
        for f in fields if isinstance(fields, list) else []:
            sname, _, prop = str(f).partition(".")
            if not _is(page, sname):
                continue
            for b in page.get("infobox") or ():
                if b["prop"] != prop or b["type"] not in ("string", "name"):
                    continue
                for v in b["values"]:
                    value = str(v.get("value") or "").strip()
                    if len(value) < 3 or (value.endswith(".") and " " not in value):
                        continue
                    cands = _lookup(ctx, page, rule, f, value)
                    if rid == "locate":
                        role = _link_role(rule, prop)
                        if _held(page, ctx, "GeoLink", role=role):
                            continue
                    if rid in ("appoint", "affiliate") and any(c.get("body") and any(
                            r.get("other") == c["body"] for r in page.get("relations") or ()) for c in cands):
                        continue
                    if not cands:
                        continue
                    top = cands[0]
                    src = {"archive": "the archive", "universe": "the universe", "register": "the local register",
                           "keys": "the key rules"}[top["source"]]
                    yield _s("graduate", "cast", rid, f"{prop}.{_slugify(value)}", label,
                             f"{_field_words(page, prop)} “{value}” → {article(rule.get('to') if rule.get('to') != 'key' else 'key')}, from {src}.",
                             {"field": f, "value": value, "candidates": cands[:5], "link": rule.get("link")},
                             _cast_apply(page, rid, rule, prop, value, top, ctx["root"]))


def _field_words(page: dict, prop: str) -> str:
    """A field as a reader says it: its schema label (`birthPlace` -> Place of birth), else its name in words."""
    pdefs = schema.resolve(page["schema"])["props"] if page.get("schema") in schema.SCHEMA else {}
    return (pdefs.get(prop) or {}).get("label") or text_mod.words(prop)


def _families(root: Path) -> dict[str, str]:
    """{record id: its run's collection family}: a page-flow run writes `<run>-actors`, `<run>-bodies`, ...; the part
    of the source one run read is what a short form falls back to when its page names no candidate (its chapter)."""
    out = {}
    try:
        for name in collections_io.names(root):
            fam = name.rsplit("-", 1)[0] if "-" in name else name
            for r in collections_io.read(collections_io.path(root, name))[0] or []:
                if isinstance(r, dict) and r.get("id"):
                    out.setdefault(str(r["id"]).split(":", 1)[-1], fam)
    except (OSError, ValueError):
        return out
    return out


def _coref_index(ctx: dict) -> dict[str, list[dict]]:
    """{body: [{source, page, quote, family}]}: where each entry's records are cited (citations.jsonl), read once per
    build."""
    if ctx.get("coref") is None:
        at: dict[str, list[dict]] = defaultdict(list)
        try:
            cites = citations.load(ctx["root"])
        except (OSError, ValueError):
            cites = {}
        fam = _families(ctx["root"]) if cites else {}
        for (rec, src), d in cites.items():
            b = ctx["by_record"].get(rec)
            if not b:
                continue
            at[b].append({"source": src, "page": str(d.get("pdfPages") or d.get("pages") or "").strip(),
                          "quote": citations.shown_quote(d.get("quote")), "family": fam.get(rec.split(":", 1)[-1])})
        ctx["coref"] = dict(at)
    return ctx["coref"]


def coreference(ctx: dict, page: dict) -> dict:
    """Which entry this one's name is a short form of, inside the sources it is cited from (hydra.identity.coref): the
    cited page, else the part of the source the same run read, names exactly one entry whose full name contains it
    -> `same`; two or more -> `question`; none -> `none`. With the source, the page and both sentences."""
    idx = _coref_index(ctx)
    mine = idx.get(page["body"]) or []
    kind = page.get("schema") or ""
    found, quotes, at = [], [], None
    for c in mine:
        on_page, in_part = [], []
        for b, rows in idx.items():
            if b == page["body"] or b not in ctx["pages"]:
                continue
            q = ctx["pages"][b]
            cand = {"id": b, "name": q["title"], "kind": q.get("schema") or "", "names": list(q.get("aliases") or [])}
            if any(r["source"] == c["source"] and c["page"] and r["page"] == c["page"] for r in rows):
                on_page.append(cand)
            elif any(r["source"] == c["source"] and c["family"] and r["family"] == c["family"] for r in rows):
                in_part.append(cand)
        got = coref.pick(page["title"], kind, on_page, in_part)
        if got["verdict"] != "none":
            found.append((c, got))
    if not found:
        return {"verdict": "none", "candidates": []}
    bodies = list(dict.fromkeys(x["id"] for _c, g in found for x in g["candidates"]))
    c, g = found[0]
    verdict = "same" if len(bodies) == 1 and all(gg["verdict"] == "same" for _c, gg in found) else "question"
    quotes = [c["quote"]] if c.get("quote") else []          # the short form's own sentence; a merge adds the other's
    if verdict == "same":
        theirs = idx.get(bodies[0]) or []
        hit = next((r for r in theirs if r["source"] == c["source"] and r["page"] == c["page"]), None) or \
            next((r for r in theirs if r["source"] == c["source"]), None)
        quotes = [q for q in (c["quote"], (hit or {}).get("quote")) if q]
        at = (hit or {}).get("page")
    return {"verdict": verdict, "where": g["where"], "short": page["title"], "candidates": bodies,
            "names": [ctx["pages"][b]["title"] for b in bodies], "source": c["source"], "page": c["page"],
            "other_page": at, "quotes": list(dict.fromkeys(quotes))}


def _coref_tip(ev: dict) -> str:
    where = f"p. {ev['page']}" if ev.get("where") == "page" else "the part of the source this run read"
    if ev["verdict"] == "same":
        return (f"Inside {ev['source']}, {where} names one entry whose full name contains “{ev['short']}”: "
                f"{ev['names'][0]}. The passage settles it.")
    return (f"“{ev['short']}” could be {', '.join(ev['names'][:-1])} or {ev['names'][-1]}: {where} names each. "
            "Ask the person which one.")


def _link(page: dict, ctx: dict):
    seen, paired = set(), set()
    ev = coreference(ctx, page) if _record_id(page) else {"verdict": "none", "candidates": []}
    for m in page.get("members") or ():
        rid = m.split("/", 1)[-1]
        for r in ctx["merges"].get(rid, ()):
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            other = "b" if r["a"] == rid else "a"
            name = r.get(other + "cap") or r[other]
            ob = ctx["by_record"].get(r[other])
            paired.add(ob)
            # the pair's evidence: whichever end is the short form, and what its passage says
            pev, opage = None, ctx["pages"].get(ob)
            if opage is not None and coref.contains(page["title"], opage["title"], page.get("schema") or ""):
                pev = ev
            elif opage is not None and coref.contains(opage["title"], page["title"], opage.get("schema") or ""):
                pev = coreference(ctx, opage)
            settled = bool(pev and pev["verdict"] == "same" and pev["candidates"] and
                           pev["candidates"][0] in (ob, page["body"]))
            pv = {"other": {"name": name, "record": r[other], "body": ob},
                  "criteria": r.get("criteria"), "conflicts": r.get("conflicts") or []}
            if pev and pev["verdict"] != "none":
                pv["evidence"] = {"rule": "coreference", **pev}
            s = _s("enrich", "merge", "merge", r["id"], "Merge",
                   _coref_tip(pev) if settled else
                   f"{name} looks like this entry ({r.get('criteria') or 'similar'}); confirm to merge, reject to keep them apart.",
                   pv, {"tool": "answer", "args": {"id": r["id"], "choice": "confirm",
                                                   **({"quote": " / ".join(pev["quotes"]), "source": pev["source"]}
                                                      if settled and pev.get("quotes") else {})}})
            s["auto"] = settled
            yield s
    if ev["verdict"] == "same" and ev["candidates"][0] not in paired:
        q = ctx["pages"][ev["candidates"][0]]
        home = _record_home(ctx["root"], page)
        s = _s("enrich", "merge", "coref", _slugify(q["title"]), "Merge", _coref_tip(ev),
               {"other": {"name": q["title"], "record": q.get("members") and _record_id(q), "body": q["body"]},
                "criteria": "coreference inside one source", "conflicts": [], "evidence": {"rule": "coreference", **ev}},
               {"tool": "pin_upstream", "args": {"collection": home[0], "record": home[1], "h": q["h"]}} if home else None)
        s["auto"] = bool(home)
        yield s
    elif ev["verdict"] == "question":                        # never a merge: one question listing every candidate
        s = _s("enrich", "merge", "coref", "ask", "Merge", _coref_tip(ev),
               {"other": None, "criteria": "coreference inside one source", "conflicts": [],
                "candidates": [{"title": ctx["pages"][b]["title"], "body": b, "h": ctx["pages"][b]["h"],
                                "record": _record_id(ctx["pages"][b])} for b in ev["candidates"]],
                "evidence": {"rule": "coreference", **ev}}, None)
        s["auto"] = False
        yield s
    for s in ctx["stubs"].get(page["body"], ()):
        yield _s("enrich", "resolve", "resolve", s["slug"], "Resolve",
                 f"“{s['name']}” is linked from {', '.join(s['fields'][:2])} but has no record; pick the entry it means.",
                 {"name": s["name"], "ids": s["ids"], "fits": s["fits"], "candidates": resolve_candidates(ctx, s)}, None)


def resolve_candidates(ctx: dict, stub: dict) -> list[dict]:
    """The entries a stub name may mean, from the archive and universe, best first; `new` is always last."""
    want = _norm(stub["name"])
    scored = []
    for t, bodies in ctx["by_title"].items():
        r = difflib.SequenceMatcher(None, want, t).ratio() if abs(len(want) - len(t)) < 12 else 0
        if r >= 0.85 or (len(want) >= 6 and (want in t or t in want) and min(len(t), len(want)) >= 6):
            scored += [(r, b) for b in bodies]
    out = []
    for r, b in sorted(scored, key=lambda x: -x[0])[:5]:
        p = ctx["pages"][b]
        if not stub["fits"] or p["schema"] == stub["fits"] or _is(p, stub["fits"]):
            out.append({**_cand(p), "score": round(r, 2)})
    return out + [{"source": "new", "title": stub["name"], "schema": stub["fits"]}]


def _needs(page: dict, ctx: dict, needs: dict) -> bool:
    for k, v in needs.items():
        k = "no" if k is False else k                      # YAML reads a bare `no:` as False
        if k == "key" and not any(x.get("ns") == v for x in page.get("keys") or ()):
            return False
        if k == "no_key" and any(x.get("ns") == v for x in page.get("keys") or ()):
            return False
        if k == "url" and not _urls(page, str(v)):
            return False
        if k == "no" and v == "image" and page.get("images"):
            return False
        if k == "only_source" and not (str(v) == "wikipedia.org" and page["body"] in ctx["wiki"]):
            return False
    return True


def _sentence(tip: str, source) -> str:
    tip = str(tip).strip().rstrip(".")
    return f"{tip[:1].upper()}{tip[1:]} (from {source})."


def _enrich(page: dict, ctx: dict):
    for eid, e in _enrichers(ctx["root"]).items():
        needs = e.get("needs") or {}
        if not _needs(page, ctx, needs):
            continue
        if eid == "wikidata-find" and not (_is(page, "LegalEntity") or page.get("schema") == "Place"):
            continue
        if eid == "commons" and not _is(page, "Person"):
            continue
        yield _s("enrich", "probe", eid, None, e.get("label") or eid.title(),
                 _sentence(e.get("tip") or f"Ask {e.get('source')} about this entry", e.get("source")), {"source": e.get("source"), "needs": needs,
                                                                               "cached": _cache_file(ctx["root"], eid, page["body"]).is_file()},
                 None)
    if ctx.get("places"):
        yield from _places(page, ctx)


class _Wiki:
    """What labgeo's detection reads of a Wiki: the root, the pages (those in a state the wiki shows) and a title."""
    def __init__(self, ctx: dict):
        self.root = ctx["root"]
        self.pages = {b: p for b, p in ctx["pages"].items() if p.get("state", "c") in ("c", "p", "d")}

    def title(self, body: str) -> str:
        return (self.pages.get(body) or {}).get("title", body)


MAX_PLACES = 5


def _places(page: dict, ctx: dict):
    """Local Enrich: the places the Labels Geography tab detects in this entry's kept sources (labgeo), one row each, the
    most mentioned first. Nothing while the detection is still reading (it is asked again on the next build)."""
    from hydra.wiki.labels import labgeo  # lazy: upward
    body = page["body"]
    try:
        got = labgeo.detected(_Wiki(ctx), body)
    except Exception:
        return
    if got["pending"]:
        ctx.setdefault("cold", set()).add(body)
        return
    located = any(got["filled"].values())                                      # a GeoLink, or a country-typed property
    if page.get("schema") != "Place" and not located:                         # B148: offered only to a place, or an entry with a location property or GeoLink
        return
    fields = [d for d in got["catalog"] if not (d["one"] and got["filled"].get(d["k"]))]
    n = 0
    for lead in got["sources"]:
        lv = (lead.get("levels") or [None])[0]
        if not lv or not lead.get("src"):
            continue                                                      # a fact needs a kept source it was found in
        opts = [{"k": d["k"], "label": d["label"], "code": d.get("code") or "", "group": d["group"]}
                for d in fields if lv["level"] in d["fits"] and (d["kind"] == "role" or lv.get("cc"))]
        if not opts:
            continue
        sid = re.sub(r"[^A-Za-z0-9]+", "-", lv["key"]).strip("-").lower()
        yield _s("enrich", "place", "places", sid, lead["name"],
                 f"{lead['name']} is named {lead['count']} time{'s' if lead['count'] != 1 else ''} in {lead.get('srcTitle') or 'its sources'}",
                 {"name": lead["name"], "level": lv["level"], "key": lv["key"], "cc": lv.get("cc") or "", "quote": lead.get("quote") or "",
                  "src": lead["src"], "srcTitle": lead.get("srcTitle") or "", "count": lead["count"], "fields": opts}, None)
        n += 1
        if n >= MAX_PLACES:
            return


def _place_apply(page: dict, pv: dict, picks: dict) -> dict:
    """The token Labels would write for the place in the field picked: place:<role>@<key>, country:<prop>@<CC>."""
    k = str(picks.get("field") or pv["fields"][0]["k"])
    if k not in {f["k"] for f in pv["fields"]}:
        raise SystemExit(f"hydra: {pv['name']} does not go in {k}")
    kind, _, fid = k.partition(":")
    tok = f"country:{fid}@{pv['cc'].upper()}" if kind == "prop" else f"place:{fid}@{labels.quote(pv['key'])}"
    return {"tool": "labels.apply", "args": {"body": page["body"], "tokens": [tok], "source": pv["src"]}}


# ---- the public calls --------------------------------------------------------------------------------

def _page(root, body: str) -> tuple[dict, dict]:
    ctx = _ctx(root)
    try:
        body = hid.body(body)
    except ValueError:
        pass
    page = ctx["pages"].get(body)
    if page is None:
        raise SystemExit(f"hydra: no page '{body}' in the last universe build (give a page body or an H)")
    return ctx, page


def _all(root, body: str, places: bool = False, state: dict | None = None) -> tuple[dict, list[dict]]:
    """Every suggestion for one entry. `places` adds the detected places (labgeo reads the register on a thread: only
    the wiki, for the entry on screen, asks for it; a bulk walk of the entries does not)."""
    ctx, page = _page(root, body)
    key = (page["body"], True) if places else page["body"]
    if key not in ctx["built"]:
        ctx["places"] = places
        out, seen = [], set()
        for s in (*_graduate(page, ctx), *_enrich(page, ctx), *_link(page, ctx)):
            if s["id"] not in seen:
                seen.add(s["id"])
                out.append(s)
        out.sort(key=lambda s: TABS.index(s["tab"]))
        if page["body"] in ctx.get("cold", ()):              # the places are still being read: build again next time
            ctx["cold"].discard(page["body"])
            if state is not None:
                state["pending"] = True
            return page, out
        ctx["built"][key] = out
    return page, ctx["built"][key]


def suggestions(root, body: str, places: bool = False) -> list[dict]:
    """The suggestions for one entry, tab by tab: {tab, kind, rule, id, icon, label, tip, preview, apply}.
    Local data only, from the last build; those already dismissed are left out."""
    return suggestions_state(root, body, places)[0]


def suggestions_state(root, body: str, places: bool = False, defer: bool = False) -> tuple[list[dict], bool]:
    """(suggestions(), pending). `defer`: under a live wiki with a place worker, a place not matched yet is left out
    and `pending` is True (the entry's band asks again), instead of waited for."""
    token = _DEFER.set(defer)
    try:
        state: dict = {}
        page, found = _all(root, body, places, state)
    finally:
        _DEFER.reset(token)
    gone = dismissed(root, page["body"])
    return [dict(s) for s in found if s["id"] not in gone], bool(state.get("pending"))


def cast(root, body: str, rule: str, value: str) -> dict:
    """One cast with its candidates, for a value (the entry's own, or one a person types): local lookups only."""
    ctx, page = _page(root, body)
    r = casts(root).get(rule)
    if r is None:
        raise SystemExit(f"hydra: no cast rule '{rule}' ({', '.join(casts(root))})")
    f = next((x for x in r.get("from") or [] if isinstance(r.get("from"), list)), None)
    prop = next((str(x).partition(".")[2] for x in r["from"] if _is(page, str(x).partition(".")[0])), "") \
        if isinstance(r.get("from"), list) else ""
    cands = _lookup(ctx, page, r, f"{page['schema']}.{prop}", value) if rule != "classify" else []
    return {"rule": rule, "label": rule.title(), "value": value, "candidates": cands,
            "apply": _cast_apply(page, rule, r, prop, value, cands[0], root) if cands else None}


def dismiss(root, body: str, sid: str) -> dict:
    """Say no to a suggestion, in the one place the question is kept. A Merge is recorded as Review's "Different
    entities" (`review.decide.answer` reject), a Classify as the archetype's "No" (`archetypes.decide`); a note
    in MADE tells Reset which decisions came from here. Any other suggestion is `sug-<body>.<id>: rejected` in
    verdicts.yaml, so it is not offered again. One history step; Reset brings it back."""
    root = Path(root)
    page, found = _all(root, body, sid.startswith(suggestion_id("places") + "."))
    s = next((x for x in found if x["id"] == sid), None)
    if s is None:
        raise SystemExit(f"hydra: '{sid}' is not a suggestion for {page['title']} ({', '.join(x['id'] for x in found) or 'none'})")
    args = (s.get("apply") or {}).get("args") or {}
    if s["kind"] == "merge" and args.get("id"):
        _keep_made(root, page["body"], sid, {"kind": "merge", "key": args["id"]})
        decide.answer(root, args["id"], "reject")           # rebuilds, and takes the history step
        return {"dismissed": sid, "key": args["id"], "written": "rejected"}
    if (s.get("apply") or {}).get("tool") == "archetypes.decide":
        entities.keep(root, page["body"], by="dismiss")
        archetypes.decide(root, page["body"], args["archetype"], "no")
        _keep_made(root, page["body"], sid, {"kind": "archetype", "archetype": args["archetype"]})
        history.auto(root, f"dismiss suggestion {sid} on {page['title']}")
        _CACHE.clear()
        return {"dismissed": sid, "key": KEY + archetypes.KEY + page["body"], "written": f"{args['archetype']}: no"}
    entities.keep(root, page["body"], by="dismiss")
    key = dismissal_key(page["body"], sid)
    line = vd.set_verdict(root / layout.VERDICTS, key, "rejected")
    history.auto(root, f"dismiss suggestion {sid} on {page['title']}")
    return {"dismissed": sid, "key": key, "written": line}


def apply(root, body: str, sid: str, picks: dict | None = None) -> dict:
    """The operation that writes one suggestion, its arguments filled from `picks` ({"candidate": n} for a cast
    or Resolve, {"rows": [{property, value}]} to keep some of a Compare, {"qid": Q} for a Match). Writes
    nothing: the MCP runs the named tool, previewing first."""
    picks = picks or {}
    page, found = _all(root, body, sid.startswith(suggestion_id("places") + "."))
    s = next((x for x in found if x["id"] == sid), None)
    if s is None:
        raise SystemExit(f"hydra: '{sid}' is not a suggestion for {page['title']}")
    ctx = _ctx(root)
    pv = s["preview"]
    n = int(picks.get("candidate", 0))
    if s["kind"] == "cast" and s["apply"] and pv.get("candidates") and pv.get("field"):
        c = pv["candidates"][n]
        r = casts(root)[s["rule"]]
        return _cast_apply(page, s["rule"], r, pv["field"].partition(".")[2], pv["value"], c, root) or {"tool": None, "args": {}}
    if s["kind"] == "resolve":
        c = pv["candidates"][n]
        if c["source"] == "new":
            return {"tool": "graduate_stub", "args": {"name": pv["name"], "as_schema": pv["fits"] or ""}}
        if not c.get("record"):
            return {"tool": None, "args": {}, "note": "that entry is in the universe, not this archive: nothing pins a name to it yet"}
        return {"tool": "answer", "args": {"id": pv["ids"][0], "choice": c["record"]}}
    if s["kind"] == "place":
        return _place_apply(page, pv, picks)
    if s["kind"] == "probe":
        return _probe_apply(root, page, ctx, s, picks)
    return s["apply"] or {"tool": None, "args": {}}


def _probe_apply(root, page: dict, ctx: dict, s: dict, picks: dict) -> dict:
    eid = s["rule"]
    got = _read_probe(root, eid, page["body"])
    if got is None:
        raise SystemExit(f"hydra: probe {eid} first (nothing kept for this entry)")
    m = got["mapped"]
    if eid == "wikidata":
        diff = m["diff"]
        pick = picks.get("rows")
        rows = diff if pick is None else [diff[r] if isinstance(r, int) else r for r in pick
                                          if not isinstance(r, int) or 0 <= r < len(diff)]
        return {"tool": "wikidata_import", "args": {"qid": m["qid"], "properties": sorted({r["property"] for r in rows})}}
    if eid == "wikipedia":
        if not m.get("lead"):
            return {"tool": None, "args": {}, "note": "the article gave no lead paragraph"}
        return {"tool": "article_import", "args": {"body": page["body"], "url": m["url"], "title": m["title"],
                                                   "rev": m["rev"], "text": m["lead"]}}
    if eid == "commons":
        rid = _record_id(page)
        if not m.get("file") or not rid:
            return {"tool": None, "args": {}, "note": "this entry has no record in the archive to hold a portrait" if m.get("file")
                    else "Wikidata names no image for this entry"}
        keep = ("file", "role", "download", "commons", "licence", "licence_url", "artist")
        return {"tool": "portrait_import", "args": {"body": page["body"], "record": rid, "title": page["title"],
                                                    **{k: m[k] for k in keep if m.get(k)}}}
    if eid == "footnotes":
        recs = m.get("records") or []
        pick = picks.get("rows")
        swaps = [{"collection": r.get("collection"), "record": r.get("record"), "url": ref["url"], "quote": r.get("quote")}
                 for i, r in enumerate(recs) if pick is None or i in pick
                 for ref in [next((x for x in r.get("refs") or [] if x.get("url")), None)] if ref]
        if not swaps:
            raise SystemExit("hydra: Wikipedia cites no reference with an address for these facts")
        return {"tool": "swap_wikipedia_refs", "args": {"swaps": swaps}}
    if eid == "wikidata-find":
        cands = m.get("candidates") or []
        n = int(picks.get("candidate", 0))
        if not 0 <= n < len(cands):
            return {"tool": None, "args": {}, "note": "Wikidata gave no candidate to key this entry by"}
        home = _record_home(root, page)
        if home is None:
            return {"tool": None, "args": {}, "note": "this entry has no record in the archive to hold a key"}
        return {"tool": "pin_upstream", "args": {"collection": home[0], "record": home[1], "h": f"wikidata:{cands[n]['qid']}"}}
    return {"tool": None, "args": {}, "note": "no operation writes this yet"}


def _record_home(root, page: dict) -> tuple[str, str] | None:
    """(collection, record id as the collection file holds it) of the entry's own record: the page names it with the
    archive's prefix (`archive:person-x`), the file without."""
    rid = _record_id(page)
    if not rid:
        return None
    plain = rid.split(":", 1)[-1]
    for f in sorted((Path(root) / layout.COLLECTIONS_DIR).glob("*.json")):
        recs, _ = collections_io.read(f)
        if any(r.get("id") in (rid, plain) for r in recs or ()):
            return f.stem, next(r["id"] for r in recs if r.get("id") in (rid, plain))
    return None


def _source(eid: str, m: dict, args: dict) -> dict:
    """Where an enrichment's data came from, for the ledger: the item, the file page, the article revision."""
    if eid == "wikidata":
        return {"name": "Wikidata", "qid": m.get("qid")}
    if eid == "wikidata-find":
        return {"name": "Wikidata", "qid": str(args.get("h") or "").rpartition(":")[2]}
    if eid == "wikipedia":
        return {"name": "Wikipedia", "title": m.get("title"), "rev": m.get("rev"), "url": m.get("url")}
    if eid == "commons":
        return {"name": "Commons", "file": m.get("file"), "page": m.get("commons")}
    return {"name": "Wikipedia", "url": (args.get("swaps") or [{}])[0].get("url")}


def perform(root, body: str, sid: str, tool: str, args: dict, runner, by: str = "wiki"):
    """Run `runner()` (the write a probe suggestion names) and put one line in the entry's ledger for what it wrote:
    the collection records and values that changed, the files, rules and sections the tool reports. Other kinds of
    suggestion (Transform, Link) are run as they are."""
    root = Path(root)
    page, found = _all(root, body)
    s = next((x for x in found if x["id"] == sid), None)
    if s is None or s["kind"] != "probe":
        return runner()
    before = enrichlog.snapshot(root)
    out = runner()
    wrote = enrichlog.diff(before, enrichlog.snapshot(root))
    if isinstance(out, dict):
        wrote["files"] = [f for f in out.get("files") or ()]
        wrote["rules"] = [out["rule"]] if out.get("rule") else []
        sec = out.get("section") if isinstance(out.get("section"), dict) else None
        wrote["sections"] = [sec["id"]] if sec and out.get("created") else []       # a section an earlier apply wrote is replaced, not added
    if enrichlog.empty(wrote):
        return out
    got = _read_probe(root, s["rule"], page["body"]) or {}
    row = enrichlog.append(root, page["body"], s["rule"], s["label"], _source(s["rule"], got.get("mapped") or {}, args), wrote, who=by)
    history.auto(root, f"{s['label']} added to {page['title']}", who="enrich")
    _CACHE.clear()
    return out


# ---- probes: the network, only here ---------------------------------------------------------------------

def _cache_file(root, eid: str, body: str) -> Path:
    return Path(root) / PROBES / eid / f"{body}.json"


def _read_probe(root, eid: str, body: str) -> dict | None:
    f = _cache_file(root, eid, body)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def probe(root, body: str, enricher: str, fetchers: dict | None = None, refresh: bool = False,
          query: str | None = None) -> dict:
    """Run one enricher on one entry: {enricher, request, at, raw, mapped}. The raw answer is kept in
    .hydra/cache/probes/<enricher>/<body>.json and read back (no network) until `refresh`. `fetchers` replaces a
    source's reader: {source: fn(page, request) -> raw}, as tests do. `query` (Match) asks for those words instead of
    the entry's own, and always asks afresh; the kept request then names it."""
    root = Path(root)
    ctx, page = _page(root, body)
    e = _enrichers(root).get(enricher)
    if e is None:
        raise SystemExit(f"hydra: no enricher '{enricher}' ({', '.join(_enrichers(root))})")
    if not _needs(page, ctx, e.get("needs") or {}):
        raise SystemExit(f"hydra: {page['title']} does not meet what {enricher} needs: {e.get('needs')}")
    query = " ".join(str(query or "").split()) or None
    kept = None if refresh or query else _read_probe(root, enricher, page["body"])
    fresh = kept is None
    if fresh:
        src = (fetchers or {}).get(e["source"]) or SOURCES.get(e["source"])
        if src is None:
            raise SystemExit(f"hydra: no reader for source '{e['source']}'")
        request = {"source": e["source"], "entry": page["h"], "title": page["title"], **({"query": query} if query else {})}
        kept = {"enricher": enricher, "request": request, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "raw": src(page, {**request, "root": str(root)})}       # the network call: outside the write lock
    if fresh:
        with writelock.hold(root), history.hold(root, f"probe {enricher} on {page['title']}", "probe"):   # H table: a write, one step
            entities.keep(root, page["body"], by="probe")
    old_mapped = kept.get("mapped")
    kept["mapped"] = MAPPERS[e["source"]](root, page, kept["raw"])
    if fresh or kept["mapped"] != old_mapped:                           # the write part only, under the lock
        with writelock.hold(root):
            f = _cache_file(root, enricher, page["body"])
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
    return kept


def _src_wikidata(page: dict, req: dict) -> dict:
    q = _qid(page)
    return {"qid": q, "items": api.fetch([q], Path(req["root"]) / layout.CACHE_DIR / "wikidata")}


def _p31(*classes: str) -> str:
    """Wikidata's own statement filter (CirrusSearch `haswbstatement`; `|` separates alternatives). It matches the
    item's direct `instance of` only, so each kind names the classes its items are usually filed under."""
    return "haswbstatement:" + "|".join(f"P31={c}" for c in classes)


# The kinds searched through a type filter, most specific first (a Company is an Organization): a type matches the
# first row it is, or descends from. A kind with no row is searched unfiltered.
SEARCH_TYPE = {
    "Person": _p31("Q5"),
    "Company": _p31("Q4830453", "Q783794", "Q891723", "Q6881511"),                    # business, company, public company, enterprise
    "PublicBody": _p31("Q327333", "Q2659904", "Q192350"),                              # government agency, government organization, ministry
    "Organization": _p31("Q43229", "Q4830453", "Q783794", "Q163740", "Q484652"),      # organization, business, company, nonprofit, international organization
    "Place": _p31("Q2221906", "Q486972", "Q515", "Q3957", "Q532", "Q6256", "Q15284", "Q82794"),   # geographic location, settlement, city, town, village, country, municipality, region
    "Address": _p31("Q2221906", "Q41176", "Q811979"),                                  # geographic location, building, architectural structure
    "Vessel": _p31("Q11446", "Q2811"),                                                 # ship, submarine
    "Airplane": _p31("Q197", "Q11436"),                                                # airplane, aircraft
    "Event": _p31("Q1190554", "Q1656682", "Q178561", "Q198"),                          # occurrence, event, battle, war
}


def _search_filter(schema_name) -> str:
    for kind, flt in SEARCH_TYPE.items():
        if schema_name == kind or (bool(schema_name) and schema.is_a(schema_name, kind)):
            return flt
    return ""


# What Wikidata holds a picture under, by kind of entry, in the order one is offered: (property, role the wiki gives
# it). A logo stays a logo, a photo a portrait; a flag, coat of arms or locator map is a small mark (thumb).
IMAGE_PROPS = {
    "PublicBody": (("P154", "logo"), ("P94", "thumb"), ("P41", "thumb"), ("P18", "portrait")),
    "Place": (("P18", "portrait"), ("P242", "thumb"), ("P94", "thumb"), ("P41", "thumb")),
    "Address": (("P18", "portrait"), ("P242", "thumb")),
    "Organization": (("P154", "logo"), ("P18", "portrait")),
}
IMAGE_DEFAULT = (("P18", "portrait"),)


def _image_props(schema_name) -> tuple:
    for kind, props in IMAGE_PROPS.items():
        if schema_name == kind or (bool(schema_name) and schema.is_a(schema_name, kind)):
            return props
    return IMAGE_DEFAULT
SEARCH_LIMIT = 8


def _context(page: dict, ctx: dict) -> list[str]:
    """Words the archive itself states about this entry, to tell it from namesakes: the positions it holds and the
    organizations those belong to, then the country, jurisdiction or nationality it names."""
    pages, out = ctx["pages"], []
    for r in page.get("relations") or ():
        o = pages.get(r.get("other"))
        if o and o["schema"] == "Position":
            out.append(o["title"])
            for b in o.get("infobox") or ():
                for v in b["values"] if b["type"] == "entity" else ():
                    t = (pages.get(v.get("h")) or {}).get("title")
                    if t:
                        out.append(t)
    for b in page.get("infobox") or ():
        if b["prop"] in ("country", "jurisdiction", "nationality"):
            for v in b["values"]:
                t = (pages.get(v.get("h")) or {}).get("title") or v.get("value")
                if t:
                    out.append(str(t))
    return list(dict.fromkeys(w for w in out if w and w.lower() != page["title"].lower()))


def _src_search(page: dict, req: dict) -> dict:
    """Wikidata's candidates for the entry: its name searched as a label (`wbsearchentities`), and the full text of
    Wikidata searched for the name with the entry's own context (narrowed to humans for a Person). Merged by item,
    full text first; each row carries its label and description."""
    typed = req.get("query")
    text = typed or " ".join([page["title"], *_context(page, _ctx(req["root"]))])
    flt = _search_filter(page.get("schema"))
    full = api._get({"action": "query", "list": "search", "srsearch": f"{text} {flt}".strip(), "srnamespace": 0,
                     "srlimit": SEARCH_LIMIT, "format": "json"})
    ids = [h["title"] for h in (full.get("query") or {}).get("search") or [] if re.fullmatch(r"Q\d+", str(h.get("title")))]
    got = api._get({"action": "wbsearchentities", "search": typed or page["title"], "language": "en", "format": "json",
                    "limit": SEARCH_LIMIT})
    found = {h["id"]: h for h in got.get("search") or []}
    order = list(dict.fromkeys([*ids, *found]))[:SEARCH_LIMIT]
    shown = api._entities(order, "labels|descriptions|aliases") if order else {}
    target = typed or page["title"]
    merged = []
    for q in order:
        item, hit = shown.get(q) or {}, found.get(q) or {}
        names = [n for n in [(hit.get("match") or {}).get("text"), hit.get("label"), api.label(item),
                             ((item.get("labels") or {}).get("mul") or {}).get("value"),
                             *[a.get("value") for a in (item.get("aliases") or {}).get("en") or []],
                             *[a.get("value") for a in (item.get("aliases") or {}).get("mul") or []]] if n]
        names = list(dict.fromkeys(names))
        name = max(names, key=lambda n: (_norm(n) == _norm(target), difflib.SequenceMatcher(None, _norm(n), _norm(target)).ratio())) if names else q
        desc = (((item.get("descriptions") or {}).get("en") or {}).get("value")) or hit.get("description")
        merged.append({"qid": q, "label": name, "also": [n for n in names if n != name][:3], "description": desc})
    return {"query": text, "hits": merged}


def _src_lead(page: dict, req: dict) -> dict:
    """The article's own plain-text summary (Wikipedia's REST `page/summary`), with the revision it was read at."""
    import urllib.parse
    first = _urls(page)[0]
    u = urllib.parse.urlsplit(first)
    title = urllib.parse.unquote(u.path[len("/wiki/"):])
    data, _ = sources._get(f"{u.scheme}://{u.netloc}/api/rest_v1/page/summary/{urllib.parse.quote(title.replace(' ', '_'), safe='')}")
    got = json.loads(data.decode("utf-8", "replace"))
    canon = ((got.get("content_urls") or {}).get("desktop") or {}).get("page") or first
    return {"url": canon, "title": got.get("title") or title.replace("_", " "), "rev": str(got.get("revision") or ""),
            "extract": got.get("extract") or "", "type": got.get("type")}


def _src_p18(page: dict, req: dict) -> dict:
    """The entry's picture on Wikidata: the first of its kind's image properties (IMAGE_PROPS) that the item holds,
    with the role the wiki gives it and its Commons licence."""
    items = _src_wikidata(page, req)["items"]
    q = _qid(page)
    claims = (items.get(q) or {}).get("claims") or {}
    out = {"qid": q, "file": None, "prop": None, "role": None, "licence": None}
    for prop, role in _image_props(page.get("schema")):
        files = [c["mainsnak"]["datavalue"]["value"] for c in claims.get(prop, [])
                 if (c["mainsnak"].get("datavalue") or {}).get("value")]
        if files:
            out.update(file=files[0], prop=prop, role=role)
            break
    if out["file"]:
        import urllib.parse
        import urllib.request
        u = ("https://commons.wikimedia.org/w/api.php?action=query&prop=imageinfo&iiprop=extmetadata&format=json&titles="
             + urllib.parse.quote("File:" + out["file"]))
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30) as r:
            pg = next(iter((json.load(r).get("query") or {}).get("pages", {}).values()), {})
        meta = ((pg.get("imageinfo") or [{}])[0]).get("extmetadata") or {}
        out["licence"] = (meta.get("LicenseShortName") or {}).get("value")
        out["artist"] = (meta.get("Artist") or {}).get("value")
        out["licence_url"] = (meta.get("LicenseUrl") or {}).get("value")
    return out


def _src_footnotes(page: dict, req: dict) -> dict:
    w = _ctx(req["root"])["wiki"].get(page["body"]) or {}
    out = []
    for r in (w.get("records") or [])[:3]:
        if r.get("url") and r.get("quote"):
            out.append({**r, "refs": _footnote_refs(sources, r)})
        else:
            out.append({**r, "refs": []})
    return {"records": out}


def _footnote_refs(sources, r: dict) -> list:
    fn = getattr(sources, "wikipedia_footnotes", None)
    try:
        return (fn(r["url"], r["quote"]) or {}).get("references", []) if fn else []
    except Exception:
        return []


SOURCES = {"wikidata": _src_wikidata, "wikidata.search": _src_search, "wikipedia.lead": _src_lead,
           "wikidata.P18": _src_p18, "wikipedia.footnotes": _src_footnotes}


def _map_wikidata(root: Path, page: dict, raw: dict) -> dict:
    _schema(root)
    q = raw["qid"]
    records, _ = read.convert(raw["items"], [q], mapping.load(root))
    by_id = {r["id"]: r for r in records}
    have = {(b["prop"], _norm(v["value"])) for b in page.get("infobox") or () for v in b["values"]}
    label = lambda v: ((by_id.get(v) or {}).get("properties") or {}).get("name", [v])[0]
    diff = []
    for p, vals in ((by_id.get(q) or {}).get("properties") or {}).items():
        for v in vals:
            if p not in ("name", "alias", "notes", "sources", "proof", "upstream", "sourceUrl") and (p, _norm(v)) not in have:
                diff.append({"property": p, "now": ", ".join(_values(page, p)) or None, "value": label(v), "reference": None})
    return {"qid": q, "diff": diff}


def _map_find(root: Path, page: dict, raw: dict) -> dict:
    return {"candidates": raw["hits"]}


def _map_lead(root: Path, page: dict, raw: dict) -> dict:
    """The article's first paragraph exactly as Wikipedia's extract gives it (nothing stripped or rewritten here)."""
    paras = [p.strip() for p in str(raw.get("extract") or "").split("\n") if p.strip()]
    ok = raw.get("rev") and raw.get("type") != "disambiguation"
    return {"url": raw.get("url"), "title": raw.get("title"), "rev": raw.get("rev"), "licence": "CC BY-SA 4.0",
            "lead": paras[0] if paras and ok else None}


def _map_p18(root: Path, page: dict, raw: dict) -> dict:
    f = raw.get("file")
    if not f:
        return {"file": None}
    n = f.replace(" ", "_")
    import html
    artist = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(raw.get("artist") or ""))).split()) or None
    return {"file": f, "prop": raw.get("prop") or "P18", "role": raw.get("role") or "portrait", "licence": raw.get("licence"), "licence_url": raw.get("licence_url"), "artist": artist,
            "download": f"https://commons.wikimedia.org/wiki/Special:FilePath/{n}?width={PORTRAIT_WIDTH}",
            "commons": f"https://commons.wikimedia.org/wiki/File:{n}"}


def _map_footnotes(root: Path, page: dict, raw: dict) -> dict:
    return {"records": raw["records"]}


MAPPERS = {"wikidata": _map_wikidata, "wikidata.search": _map_find, "wikipedia.lead": _map_lead,
           "wikidata.P18": _map_p18, "wikipedia.footnotes": _map_footnotes}


# ---- the operations the suggestions name that are not hydra-mcp tools ----------------------------------------

def run(root, tool: str, args: dict) -> dict:
    """Perform one of LOCAL. Each writes through the existing paths (kept sources, articles, the wikidata collection)."""
    root = Path(root)
    if tool == "wikidata_import":
        held = next(((b, p["title"]) for b, p in _ctx(root)["pages"].items() if _qid(p) == args["qid"]), None)
        out = collect.import_properties(root, args["qid"], args["properties"])
        if held:
            _keep_title(root, *held)
        return out
    if tool == "article_import":
        return _article_import(root, args)
    if tool == "swap_wikipedia_refs":
        return _swap_refs(root, args["swaps"])
    if tool == "portrait_import":
        return _portrait_import(root, args)
    raise SystemExit(f"hydra: {tool} is not an operation suggest.run performs ({', '.join(LOCAL)})")


PORTRAIT_WIDTH = 800
PORTRAIT_MAX = 8 * 1024 * 1024
_IMAGE_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "image/svg+xml": ".svg"}


def _get_image(url: str) -> tuple[bytes, str]:
    """(bytes, content type) of an image address, redirects followed, refused when it is not an image or over the cap.
    The one network read of Portrait; tests replace it."""
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in _IMAGE_EXT:
            raise SystemExit(f"hydra: {url} did not answer with an image ({ctype or 'no content type'})")
        data = r.read(PORTRAIT_MAX + 1)
    if len(data) > PORTRAIT_MAX:
        raise SystemExit(f"hydra: the image is over {PORTRAIT_MAX // 1048576} MB; not downloaded")
    return data, ctype


def _portrait_import(root: Path, a: dict) -> dict:
    """Portrait: download the Commons file (kept raw in the probe cache, so a repeat apply asks nobody), put it in
    .hydra/resources/media/ (by its hash) with its credit beside it (`<image>.credit.json`, read into the page's media), and
    add a hints.yaml rule for this entry's record alone (a name is never proof of identity)."""
    from hydra.cli import hints  # lazy: upward
    root = Path(root)
    cdir = root / PROBES / "commons"
    got = next((f for f in sorted(cdir.glob(f"{a['body']}.*")) if f.suffix in _IMAGE_EXT.values()), None)
    if got is None:
        data, ctype = _get_image(a["download"])
        got = cdir / f"{a['body']}{_IMAGE_EXT[ctype]}"
        cdir.mkdir(parents=True, exist_ok=True)
        got.write_bytes(data)
    store = media.archive_store(root)
    fresh = store.head(media.sha256_of(got)) is None   # a file another entry already holds is not this apply's to delete
    credit = {k: a[k] for k in ("artist", "licence", "licence_url", "commons") if a.get(k)}
    dest = root / layout.RESOURCES_DIR / media.resource_path(store.put(got, credit=credit))
    entities.keep(root, a["body"], by="portrait")
    role = a.get("role") or "portrait"
    hints.set_rule(root, role, dest, {"record": a["record"]}, False, lambda *_: None)
    ubuild.build(root, keep_geo=True)                  # a picture moves no place: the located places stay as built
    _CACHE.clear()
    history.auto(root, f"portrait for {a['title']}", who="portrait")
    rel = dest.relative_to(root / layout.RESOURCES_DIR).as_posix()
    return {"image": rel, "record": a["record"], "credit": credit,
            "files": [rel] if fresh else [], "rule": {"match": {"record": a["record"]}, "set": {role: rel}}}


def _keep_title(root: Path, body: str, title: str) -> None:
    """The merged record's name can outrank the archive's own in the entry's caption (Wikidata's "Isaac Shamir" over
    "Shamir"): pin the entry's title as it was. Wikidata's label stays one of its names (an alias)."""
    if not ubuild.pages_current(root):
        ubuild.build(root)
    _CACHE.clear()
    now = (_ctx(root)["pages"].get(body) or {}).get("title")
    if now and now != title:
        review.caption(root, body, title)
    _CACHE.clear()


def _mcp():
    return edits, sources


def _article_import(root: Path, a: dict) -> dict:
    """Keep the article as a source, and write its lead as an imported article section (`from: enwiki:Title@rev`)."""
    _, sources = _mcp()
    kept = sources.fetch(root, a["url"])
    ref = f"enwiki:{str(a['title']).replace(' ', '_')}@{a['rev']}"
    sections = articles.load(root, a["body"])
    mine = next((s for s in sections if articles.is_imported(s)
                 and str(s.get("from", "")).startswith(ref.rsplit("@", 1)[0] + "@")), None)
    try:
        if mine:
            sec = articles.replace_import(root, a["body"], mine["id"], a["text"], ref)
        else:
            heading = "Wikipedia lead" if articles.heading_id(sections, "Lead") else "Lead"
            sec = articles.add(root, a["body"], heading, a["text"], ref)
    except articles.Refused as e:
        raise SystemExit(f"hydra: {e}") from None
    return {"source": kept.get("source_id"), "created": not mine,
            "section": {k: sec[k] for k in ("id", "heading", "from", "licence")}}


def _swap_refs(root: Path, swaps: list[dict]) -> dict:
    """For each fact: keep the cited reference as a source and swap it in, when it states the quote word for word."""
    agent, sources = _mcp()
    done, skipped = [], []
    for w in swaps:
        try:
            if not sources.verbatim(w["quote"], [sources.page(w["url"])["text"]]):
                skipped.append({"record": w["record"], "why": "the reference does not state it word for word", "url": w["url"]})
                continue
            kept = sources.fetch(root, w["url"])
            agent.swap_source(root, w["collection"], w["record"], kept["source_id"], w["quote"], True)
            done.append({"record": w["record"], "source": kept["source_id"]})
        except IngestError as e:
            skipped.append({"record": w["record"], "why": str(e), "url": w["url"]})
    return {"swapped": done, "skipped": skipped}
