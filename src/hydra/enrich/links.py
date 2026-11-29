"""links.py — Suggest links, whole: every open Link suggestion of a run's own entities, not a sample.

The wikidata and assemble workflows (workflows/wikidata.yaml, its old name `links`, and assemble.yaml) run this once
over the collections a run added, then check the count:

    sweep(root, collections, wikidata=True, confirm=False, kinds=KINDS) -> the plan (a preview), or what it applied and asked
    left(root, collections, task=None)                     -> {open, unhandled, swept, kinds}: what no sweep has handled yet

Each open suggestion of the run's entities — Merge (the build's pairs and the coreference ones), Resolve, the casts
(Appoint, Affiliate, Locate) and, for people, companies and places, Match (Wikidata) — is one row, and gets one of:

    apply   the evidence rule passes, so it is written now: a short form the page (or the part of the source the run
            read) names exactly one candidate for (hydra.identity.coref, both sentences kept with the merge); a cast with
            one candidate whose value a kept sentence states; a Resolve whose name is a short form of one entry only.
            Never on a name alone.
    ask     a question for the person on the Review page, its options one-click choices (review/actions.py): two
            Rockefellers on the page, several posts, and every Wikidata match (a search is a name: even the one item
            named exactly so is the person's yes, offered first).
    wait    the build's own Review question already asks it (a merge pair no passage settles).

`kinds` picks which of those a pass takes: every kind (KINDS, the old Links flow), WIKIDATA (Match only: the Wikidata
flow) or ASSEMBLE (Merge, Resolve and the casts: the Assemble flow, hydra.structure.assemble).

What was done is kept in `.hydra/review/links.json` by task, with the kinds swept (two sweeps in one task add up), so
`left` can say how many are still unhandled: a task step checks that it is 0 (`verify: links_left`).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from hydra.api import questions  # noqa: F401  (registers the ask_person operation)
from hydra.api import registry
from hydra.api.ctx import Ctx
from hydra.api.suggestions import run_tool as _run_tool
from hydra.archive import collections_io, io, layout
from hydra.enrich import suggest
from hydra.identity import coref
from hydra.universe import build as ubuild

LEDGER = f"{layout.REVIEW_DIR}/links.json"
CASTS = ("appoint", "affiliate", "locate")
MATCH = "wikidata-find"
MATCH_SCHEMAS = ("Person", "Company", "Organization", "PublicBody", "Place")
NONE = "None of these"
ROUNDS = 4
KINDS = ("merge", "resolve", "cast", "match")
WIKIDATA = ("match",)
ASSEMBLE = ("merge", "resolve", "cast")


# ---- what the run owns -----------------------------------------------------------------------------------------------

def record_ids(root, collections) -> set[str]:
    """The ids of the records the named collections hold, as local ids (no archive prefix)."""
    root = Path(root)
    out = set()
    for c in collections or ():
        f = collections_io.path(root, c)
        if f.is_file():
            out |= {str(r.get("id")).split(":", 1)[-1] for r in collections_io.read(f)[0] or [] if isinstance(r, dict)}
    return out


def bodies(root, collections) -> list[str]:
    """The entries (page bodies) whose records sit in the named collections."""
    root = Path(root)
    want = record_ids(root, collections)
    ctx = suggest._ctx(root)
    return sorted(b for b, p in ctx["pages"].items()
                  if any(m.split("/", 1)[-1].split(":", 1)[-1] in want for m in p.get("members") or ()))


# ---- one row per suggestion -------------------------------------------------------------------------------------------

def _key(body: str, s: dict) -> str:
    """A merge pair is one question whichever end lists it; anything else is the entry's own."""
    return s["id"] if s["kind"] == "merge" and s["rule"] == "merge" else f"{body}|{s['id']}"


def _base(page: dict, s: dict) -> dict:
    return {"key": _key(page["body"], s), "body": page["body"], "title": page["title"], "id": s["id"], "kind": s["kind"],
            "rule": s["rule"], "tip": s["tip"]}


def _page_no(v) -> int | None:
    try:
        n = int(str(v).split("-")[0])
        return n if n >= 1 else None
    except (TypeError, ValueError):
        return None


def _question(row: dict, question: str, records: list[str], options: list[str], actions: dict, ev: dict | None = None,
              kind: str = "links", suggestion: str | None = None) -> dict:
    q = {"question": question[:2000], "records": records, "options": options[:9], "kind": kind,
         "actions": {o: a for o, a in actions.items() if o in options[:9]}}
    if suggestion:
        q["suggestion"] = suggestion[:2000]
    if ev and ev.get("quotes"):
        q["quote"] = ev["quotes"][0][:4000]
        if ev.get("source"):
            q["source"] = ev["source"]
            if _page_no(ev.get("page")):
                q["page"] = _page_no(ev.get("page"))
    return q


def _merge_row(root: Path, ctx: dict, page: dict, s: dict) -> dict:
    row = _base(page, s)
    ev = (s["preview"] or {}).get("evidence")
    if s.get("auto") and (s.get("apply") or {}).get("tool"):
        return {**row, "action": "apply", "apply": s["apply"], "evidence": ev,
                "why": "coreference: the passage names one candidate"}
    if s["rule"] == "coref" and (s["preview"] or {}).get("candidates"):
        home = suggest._record_home(root, page)
        cands = s["preview"]["candidates"]
        opts = [c["title"][:200] for c in cands][:8] + [NONE]
        acts = {c["title"][:200]: {"do": "pin", "collection": home[0], "record": home[1], "h": c["h"]}
                for c in cands if home}
        rid = home[1] if home else None
        recs = [r for r in [rid, *[c.get("record") for c in cands]] if r]
        return {**row, "action": "ask", "evidence": ev, "why": "two or more candidates: never a merge",
                "question": _question(row, f"Which one does “{page['title']}” mean: {', '.join(c['title'] for c in cands)}? "
                                           "The page names each, so it does not settle it.",
                                      [r.split(":", 1)[-1] for r in recs], opts, acts, ev, "same-name",
                                      "Merge it into the one the sentence means; a name alone is no proof.")}
    return {**row, "action": "wait", "why": "the merge waits in Review as its own question (no passage settles it)"}


def _resolve_row(root: Path, ctx: dict, page: dict, s: dict) -> dict:
    row = _base(page, s)
    pv = s["preview"] or {}
    name, fits = pv.get("name") or "", pv.get("fits") or ""
    cands = [(i, c) for i, c in enumerate(pv.get("candidates") or []) if c.get("source") == "archive" and c.get("record")]
    short = [(i, c) for i, c in cands if coref.contains(name, c["title"], c.get("schema") or fits)]
    if len(short) == 1 and len(cands) >= 1:
        i, c = short[0]
        try:
            plan = suggest.apply(root, page["body"], s["id"], {"candidate": i})
        except SystemExit:
            plan = {}
        if plan.get("tool"):
            return {**row, "action": "apply", "apply": plan,
                    "why": f"“{name}” is a short form of one entry only: {c['title']}"}
    opts = [c["title"][:200] for _i, c in cands][:8] + ["A new entry"]
    acts = {c["title"][:200]: {"do": "merge", "id": pv["ids"][0], "choice": c["record"]} for _i, c in cands if pv.get("ids")}
    return {**row, "action": "ask", "why": "the name fits more than one entry, or none for certain",
            "question": _question(row, f"Which entry does the name “{name}” mean?", [], opts, acts, None, "reference")}


def _cast_row(root: Path, ctx: dict, page: dict, s: dict) -> dict:
    row = _base(page, s)
    pv = s["preview"] or {}
    cands = pv.get("candidates") or []
    prop = str(pv.get("field") or "").partition(".")[2]
    said = suggest._field_provenance(root, page, prop, pv.get("value") or "") if prop else {}
    if len(cands) == 1 and said.get("notes") and (s.get("apply") or {}).get("tool"):
        return {**row, "action": "apply", "apply": s["apply"], "why": "one candidate, and a kept sentence states the value",
                "evidence": {"quotes": said["notes"], "source": (said.get("sources") or [None])[0]}}
    opts = [str(c.get("title") or c.get("key"))[:200] for c in cands][:8] + [NONE]
    rid = suggest._record_id(page)
    return {**row, "action": "ask", "why": "several candidates, or no kept sentence states the value",
            "question": _question(row, f"{page['title']}: {s['tip']} Which one is meant?",
                                  [rid.split(":", 1)[-1]] if rid else [], opts, {}, None, s["rule"])}


def _clear_match(page: dict, cands: list[dict]) -> int | None:
    """The one Wikidata item whose label (or another of its names) is the entry's full name, when exactly one is; never
    for a short form ("Mr. Rockefeller", "Standard")."""
    title = page["title"]
    if coref.is_short(title, page.get("schema") or "") or len(coref.org_words(title)) < 2:
        return None
    n = suggest._norm(title)
    hits = [i for i, c in enumerate(cands)
            if n in {suggest._norm(x) for x in [c.get("label"), *(c.get("also") or [])] if x}]
    return hits[0] if len(hits) == 1 else None


def _match_row(root: Path, ctx: dict, page: dict, s: dict, fetchers=None) -> dict:
    row = _base(page, s)
    try:
        got = suggest.probe(root, page["body"], MATCH, fetchers=fetchers)
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - no answer is a row to ask about later
        return {**row, "action": "wait", "why": f"Wikidata did not answer: {e}"}
    cands = (got.get("mapped") or {}).get("candidates") or []
    if not cands:
        return {**row, "action": "none", "why": "Wikidata has no candidate for it"}
    i = _clear_match(page, cands)                                # a name is never proof: even the one exact item is
    if i is not None:                                            # the person's yes, first among the options
        cands = [cands[i], *[c for j, c in enumerate(cands) if j != i]]
    home = suggest._record_home(root, page)
    label = lambda c: f"{c.get('label')} ({c['qid']})" + (f": {c['description']}" if c.get("description") else "")
    opts = [label(c)[:200] for c in cands[:8]] + [NONE]
    acts = {label(c)[:200]: {"do": "pin", "collection": home[0], "record": home[1], "h": f"wikidata:{c['qid']}"}
            for c in cands[:8] if home}
    clear = i is not None
    return {**row, "action": "ask", "match": cands[0] if clear else None,
            "why": f"the one Wikidata item named exactly so: {cands[0]['qid']}" if clear else
            "several Wikidata items, or none named exactly so",
            "question": _question(row, f"Is {page['title']} the Wikidata item {label(cands[0])}?" if clear else
                                  f"Which Wikidata item is {page['title']}?", [home[1]] if home else [], opts, acts, None,
                                  "wikidata", ("The one item named exactly so; say yes if its dates, posts and places agree "
                                               "with the source.") if clear else
                                  "Pick the item whose dates, posts and places agree with the source.")}


def _kind(page: dict, s: dict) -> str | None:
    """Which of KINDS a suggestion is, or None when no pass takes it."""
    if s["kind"] in ("merge", "resolve"):
        return s["kind"]
    if s["kind"] == "cast" and s["rule"] in CASTS:
        return "cast"
    if s["rule"] == MATCH and page.get("schema") in MATCH_SCHEMAS:
        return "match"
    return None


def to_match(root, collections) -> list[str]:
    """The entries of the run a Match pass asks Wikidata about: people, companies and places with an open Match.
    Reads only; no network."""
    root = Path(root)
    ctx = suggest._ctx(root)
    out = []
    for b in bodies(root, collections):
        page = ctx["pages"].get(b)
        if page and any(_kind(page, s) == "match" for s in suggest.suggestions(root, b)):
            out.append(b)
    return out


def plan(root, collections, wikidata: bool = True, fetchers=None, kinds=KINDS) -> dict:
    """Every open Link suggestion of the run's entries of `kinds` as rows (apply | ask | wait | none). With
    `wikidata`, the people, companies and places with no Wikidata key are matched (the one network call, `probe`,
    kept and read back)."""
    root = Path(root)
    ctx = suggest._ctx(root)
    rows, seen = [], set()
    for b in bodies(root, collections):
        page = ctx["pages"].get(b)
        if page is None:
            continue
        for s in suggest.suggestions(root, b):
            key, k = _key(b, s), _kind(page, s)
            if key in seen or k not in kinds or (k == "match" and not wikidata):
                continue
            row = {"merge": _merge_row, "resolve": _resolve_row, "cast": _cast_row}[k](root, ctx, page, s) \
                if k != "match" else _match_row(root, ctx, page, s, fetchers)
            seen.add(key)
            rows.append(row)
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ("apply", "ask", "wait", "none")}
    return {"collections": list(collections or ()), "wikidata": wikidata, "kinds": list(kinds), "rows": rows,
            "counts": counts, "total": len(rows)}


# ---- the ledger -------------------------------------------------------------------------------------------------------

def _ledger(root: Path) -> dict:
    try:
        doc = json.loads((root / LEDGER).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _kinds(entry: dict) -> list[str]:
    """The kinds a ledger entry swept; an entry from before kinds were recorded swept them all."""
    return list(entry.get("kinds") or KINDS)


def _keep(root: Path, task: str | None, entry: dict) -> None:
    """One entry per task. A second sweep in the same task adds to the first: the kinds and what each handled."""
    doc = _ledger(root)
    was = doc.get(task or "-") or {}
    if was:
        add = lambda k: list(dict.fromkeys([*(was.get(k) or ()), *(entry.get(k) or ())]))
        entry = {**entry, "collections": add("collections"),
                 "kinds": [k for k in KINDS if k in set(_kinds(was)) | set(_kinds(entry))],
                 "wikidata": bool(was.get("wikidata")) or entry.get("wikidata"),
                 "applied": add("applied"), "waiting": add("waiting"), "none": add("none"),
                 "asked": {**(was.get("asked") or {}), **(entry.get("asked") or {})}}
    doc[task or "-"] = entry
    io.write_atomic(root / LEDGER, json.dumps(doc, ensure_ascii=False, indent=1))


def pass_scope(root, task: str | None, name: str) -> list[str] | None:
    """The collections a run's other pass (`name`: dates, amounts; hydra.structure.runcheck) checked in this task, or
    None. Kept in the same ledger under `<task>|<name>`, apart from the sweep's own entry."""
    got = _ledger(Path(root)).get(f"{task or '-'}|{name}")
    return list(got.get("collections") or ()) if isinstance(got, dict) else None


def keep_pass_scope(root, task: str | None, name: str, collections) -> None:
    root = Path(root)
    doc = _ledger(root)
    doc[f"{task or '-'}|{name}"] = {"collections": list(collections or ()),
                                    "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    io.write_atomic(root / LEDGER, json.dumps(doc, ensure_ascii=False, indent=1))


def _ask_default(root: Path):
    def ask(q: dict) -> dict:
        out = registry.get("ask_person")(Ctx(root, actor="agent:links", run="links", confirm=True), q)
        return (out or {}).get("result") or {}
    return ask


def sweep(root, collections, wikidata: bool = True, confirm: bool = False, fetchers=None, ask=None, task: str | None = None,
          run_tool=None, kinds=KINDS) -> dict:
    """The whole pass over `kinds`. Without `confirm` the plan (nothing written; Wikidata is asked only with
    `confirm`: `to_match` names the entries it would ask about). With it: apply every row the evidence rule passes
    (rounds, rebuilding between them: a merge can settle the next short form), then ask one question per row left to
    ask, and keep what was done for `left`."""
    root = Path(root)
    kinds = tuple(k for k in KINDS if k in set(kinds or KINDS))
    wikidata = wikidata and "match" in kinds
    if not confirm:
        p = plan(root, collections, wikidata=False, kinds=kinds)
        matched = [suggest._ctx(root)["pages"][b]["title"] for b in to_match(root, collections)] if wikidata else []
        return {"preview": True, **p, "rows": [{k: r.get(k) for k in ("key", "title", "kind", "rule", "action", "why")}
                                               for r in p["rows"]],
                **({"to_match": len(matched), "to_match_names": matched[:50]} if wikidata else {}),
                "next": "call again with confirm=true: "
                        + ", ".join(x for x in ("it applies the rows marked apply, asks the rows marked ask" if p["rows"] else "",
                                                "matches people, companies and places on Wikidata" if wikidata else "") if x)}
    run_tool = run_tool or _run_tool
    ask = ask or _ask_default(root)
    applied, errors, tried = [], [], set()
    for _ in range(ROUNDS):
        p = plan(root, collections, wikidata=wikidata, fetchers=fetchers, kinds=kinds)
        todo = [r for r in p["rows"] if r["action"] == "apply" and r["key"] not in tried]
        if not todo:
            break
        for r in todo:
            tried.add(r["key"])
            try:
                run_tool(root, r["apply"]["tool"], r["apply"].get("args") or {})
                applied.append({k: r.get(k) for k in ("key", "title", "kind", "rule", "why", "evidence", "match", "apply")})
            except Exception as e:                               # noqa: BLE001 - a write that fails is that row's
                errors.append({"key": r["key"], "title": r["title"], "error": f"{type(e).__name__}: {e}"})
        ubuild.build(root)
        suggest._CACHE.clear()
    p = plan(root, collections, wikidata=wikidata, fetchers=fetchers, kinds=kinds)
    asked, waiting, nothing = {}, [], []
    for r in p["rows"]:
        if r["action"] == "ask":
            q = r["question"]
            for attempt in (q, {k: v for k, v in q.items() if k not in ("source", "page")}):   # a source hydra no
                try:                                                                            # longer keeps: the
                    asked[r["key"]] = ask(attempt).get("id")                                    # quote alone
                    break
                except Exception as e:                           # noqa: BLE001
                    if attempt is not q or not q.get("source"):
                        errors.append({"key": r["key"], "title": r["title"], "error": f"ask: {type(e).__name__}: {e}"})
                        break
        elif r["action"] == "wait":
            waiting.append(r["key"])
        elif r["action"] == "none":
            nothing.append(r["key"])
        elif r["action"] == "apply":                             # it failed to write above: still the person's
            waiting.append(r["key"])
    entry = {"collections": list(collections or ()), "kinds": list(kinds), "wikidata": wikidata,
             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "applied": [a["key"] for a in applied], "asked": asked, "waiting": waiting, "none": nothing,
             "errors": errors}
    _keep(root, task, entry)
    lt = left(root, collections, task)
    return {"applied": applied, "asked": asked, "waiting": waiting, "none": nothing, "errors": errors,
            "counts": {"applied": len(applied), "asked": len(asked), "waiting": len(waiting), "none": len(nothing),
                       "errors": len(errors)}, "left": lt["open"], "unhandled": lt["unhandled"][:20]}


def left(root, collections=None, task: str | None = None) -> dict:
    """{open, unhandled, swept}: the open Link suggestions of the run's entries (Wikidata's when the sweep asked it) that
    no sweep of this task applied, asked or found waiting. Reads only; no network."""
    root = Path(root)
    entry = _ledger(root).get(task or "-") or {}
    colls = list(collections or entry.get("collections") or ())
    if not entry:
        return {"open": None, "unhandled": [], "swept": False, "collections": colls}
    done = set(entry.get("applied") or ()) | set(entry.get("asked") or {}) | set(entry.get("waiting") or ()) | \
        set(entry.get("none") or ())
    kinds = _kinds(entry)
    p = plan(root, colls, wikidata=False, kinds=kinds)
    rows = [r["key"] for r in p["rows"]]
    if entry.get("wikidata") and "match" in kinds:               # each person, company and place with no key was matched
        rows += [f"{b}|{suggest.suggestion_id(MATCH)}" for b in to_match(root, colls)]
    un = [k for k in dict.fromkeys(rows) if k not in done]
    return {"open": len(un), "unhandled": un, "swept": True, "collections": colls, "kinds": kinds}
