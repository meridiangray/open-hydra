"""reviewqueue.py — the open questions of the last build, as the cards the review page shows, and the
decisions already made, so the page can answer the one and undo the other.

`hydra-ctl review` and hydra-mcp `open_questions` read the same questions (cli/todo.collect); this
turns each into the card the page draws (assets/review.html), so /review.json is the archive's own
queue, not a sample.

    cards(root)   -> [{g, type, key, ...}]   g: merge | ref | place | arch | end | stale | contra | broken | questions
    decided(root) -> [{key, q, said, ...}]   every decision in .hydra/review/, as the page lists it
    answer(root, key, choice)                 `hydra-ctl answer`, then the archive and its pages rebuilt;
                                              choice "clear" removes the decision wherever it is written

g `questions`: what an agent asked the person (`ask_person`, .hydra/review/questions.yaml). Its answer is the
`answer_question` operation: choice `<n>` (its option n), `text:<words>`, `dismiss`, or `clear` (open it again).
"""
from __future__ import annotations

import html
from collections import defaultdict
from pathlib import Path

from hydra.shape import archetypes as A
from hydra.schema import loader as hschema, dates
from hydra.archive import layout, resources
from hydra.records import entities, stubs
from hydra.text import a as article
from hydra.review import todo, verdicts as vd
from hydra.review import cutoffs, ids, missing
from hydra.enrich import enrichlog, suggest
from hydra.review import decide
from hydra.review.decide import ARCH, _answer_arch, _answer_date, _open_arch, _pages  # noqa: F401  (moved down; names kept)
from hydra.review import questions as Q
from hydra.api import questions as qapi, sources as hsources
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError
from hydra.wiki.views import pagectx
from hydra.wiki.look import icons

SKIP = {"alias", "weakAlias", "sourceUrl", "publisherUrl", "notes", "description", "sources", "keywords"}     # not what tells two entities apart
FIRST = ("name", "birthDate", "deathDate", "nationality", "gender", "position", "wikidataId")


def _claims(root: Path) -> dict[str, dict[str, list[str]]]:
    by: dict = defaultdict(lambda: defaultdict(list))
    for r in resources.read_jsonl_kept(root / layout.CLAIMS_JSONL):
        if r["prop"] not in SKIP and str(r["value"]) not in by[r["entity"]][r["prop"]]:
            by[r["entity"]][r["prop"]].append(str(r["value"]))
    return by


def _side(root_nodes: dict, claims: dict, rid: str, cap) -> dict:
    n = root_nodes.get(rid) or {}
    return {"name": cap or n.get("caption") or rid, "id": rid, "from": rid.split(":", 1)[0] if ":" in rid else "",
            "schema": n.get("schema") or ""}


def _rows(claims: dict, a: str, b: str, conflicts: list) -> list[list]:
    clash = {c["prop"] for c in conflicts or []}
    props = [p for p in dict.fromkeys([*claims.get(a, {}), *claims.get(b, {})]) if p != "name"]     # the names head the columns
    props.sort(key=lambda p: (FIRST.index(p) if p in FIRST else len(FIRST), p))
    out = []
    for p in props[:12]:
        va, vb = "; ".join(claims.get(a, {}).get(p, [])), "; ".join(claims.get(b, {}).get(p, []))
        out.append([p, va, vb, "diff"] if p in clash else [p, va, vb])
    return out


_PTYPE: dict[str, tuple[str, str]] = {}


def _ptype(prop: str) -> tuple[str, str]:
    """(schema, FtM type) of a property by name: the first schema that declares it, since a card's side may not name its schema."""
    if not _PTYPE:
        hschema.ensure()
        for name in sorted(hschema.SCHEMA):
            for k, v in hschema.resolve(name)["props"].items():
                _PTYPE.setdefault(k, (name, v.get("type") or ""))
    return _PTYPE.get(prop, ("", ""))


def _show_one(prop: str, raw: str, nodes: dict) -> str:
    """One recorded value as the wiki says it (html): a country as flag and name, a coded value by its label, a date as
    the wiki writes it, a record id as the entity's name."""
    schema, kind = _ptype(prop)
    code = pagectx.STD.kind_of(schema, prop, kind) if schema else None
    if code == "country":
        return pagectx.country_html(raw)
    if code:
        return html.escape(pagectx.coded(code, raw))
    if kind == "date":
        return html.escape(str(dates.show(raw, None)))
    if kind == "entity" and raw in nodes:
        return html.escape(nodes[raw].get("caption") or raw)
    return html.escape(raw)


def _shown(claims: dict, rid: str, prop: str, nodes: dict) -> str:
    return "; ".join(_show_one(prop, v, nodes) for v in claims.get(rid, {}).get(prop, []))


def cards(root) -> list[dict]:
    root = Path(root)
    got = todo.collect(root)
    nodes = resources.declared_nodes(root)
    claims = _claims(root)
    out: list[dict] = []
    for r in got.get("merges") or []:
        a, b = r["a"], r["b"]
        side_a, side_b = _side(nodes, claims, a, r.get("acap")), _side(nodes, claims, b, r.get("bcap"))
        out.append({"g": "merge", "type": "pair", "key": r["id"], "a": side_a, "b": side_b,
                    "rows": (rows := _rows(claims, a, b, r.get("conflicts") or [])),
                    "show": [[_shown(claims, a, x[0], nodes), _shown(claims, b, x[0], nodes)] for x in rows]})     # the rows' values as html
    for r in got.get("references") or []:
        cands = [{"name": c.get("caption") or c["id"], "id": c["id"],
                  "d": c.get("schema") or ""}
                 for c in r.get("candidates") or []]
        out.append({"g": "ref", "type": "ref", "q": f"Which record is “{r['value']}”?",
                    "why": "", "key": r["id"],
                    "in": {"name": r.get("schema") or "Record", "field": r["prop"], "quote": ""}, "cands": cands})
    for r in got.get("placements") or []:
        out.append({"g": "place", "type": "place", "key": r["id"],
                    "q": f"Is “{r.get('subcap')}” under “{r.get('supcap')}”?",
                    "why": ""})
    out += arch_cards(root)
    out += cutoffs.cards(root)                        # g "end": an open-ended post, and what could end it
    out += missing.cards(root)                        # g "date": a date another date makes expected
    for kind, g in (("stale", "stale"), ("contradictions", "contra"), ("verdicts", "broken")):
        for r in got.get(kind) or []:
            st = r.get("status") or ""
            out.append({"g": g, "type": "orphan", "key": r["id"], "q": _question(r) or str(r.get("message") or r["rel"]),
                        "why": str(r.get("message") or "") if g == "broken" else "", "was": st,
                        "facts": [["Status", html.escape(st)]]})
    out += question_cards(root)
    return out


# ---- questions an agent asked the person (hydra/review/questions.py) --------------------------------------------------

def _records_seen(root: Path, ids: list[str]) -> dict[str, dict]:
    """{record id: {name, schema, h}} for the records the questions name: an entity by its page's title (h, its H body),
    a relationship by its type and the names at its ends (from the last build's claims)."""
    want = {i.split(":", 1)[-1] for i in ids}
    if not want:
        return {}
    out: dict[str, dict] = {}
    for row in entities.built(root).rows or resources.read_jsonl_kept(root / layout.CANON):
        if row.get("redirect"):
            continue
        for m in row.get("members") or ():
            rid = m.split("/", 1)[-1].split(":", 1)[-1]
            if rid in want and rid not in out:
                out[rid] = {"name": row.get("title") or rid, "schema": row.get("schema") or "", "h": row.get("body")}
    rest = want - set(out)
    if rest:
        ends: dict = defaultdict(list)
        schema: dict = {}
        for r in resources.read_jsonl_kept(root / layout.CLAIMS_JSONL):
            rid = str(r.get("record") or r.get("entity") or "").split(":", 1)[-1]
            if rid not in rest:
                continue
            schema.setdefault(rid, r.get("schema") or "")
            if r.get("prop") not in SKIP and _ptype(r["prop"])[1] == "entity" and str(r["value"]) not in ends[rid]:
                ends[rid].append(str(r["value"]))
        for rid in rest & set(schema):
            out[rid] = {"name": " · ".join(ends[rid]) or rid, "schema": schema[rid], "h": None}
    return out


def _source_title(root: Path, sid: str | None) -> str:
    if not sid:
        return ""
    try:
        hit = hsources.find_entry(hsources.source_entries(root), sid)
    except (OSError, ValueError):
        hit = None
    props = (hit or {}).get("properties") or {}
    return str((props.get("title") or props.get("name") or [sid])[0])


def question_cards(root) -> list[dict]:
    """The open questions, as cards: the question, what the asker would do, the records (an entity links to its page),
    the quote with its source and page, and the options."""
    root = Path(root)
    rows = Q.open_(root)
    if not rows:
        return []
    seen = _records_seen(root, [r for q in rows for r in q.get("records") or ()])
    out = []
    for q in rows:
        recs = [{"id": r, **(seen.get(r.split(":", 1)[-1]) or {"name": r, "schema": "", "h": None})} for r in q.get("records") or ()]
        ent = next((x["h"] for x in recs if x["h"]), None)
        out.append({"g": "questions", "type": "ask", "key": q["id"], "q": q["question"], "why": q.get("suggestion") or "",
                    "recs": recs, "quote": q.get("quote") or "", "page": q.get("page"),
                    "src": _source_title(root, q.get("source")), "opts": q.get("options") or [],
                    **({"ent": {"body": ent}} if ent else {})})
    return out


def answer(root, key: str, choice: str) -> str:
    """Record one answer from the page: a question an agent asked through `answer_question` (one history step, no
    rebuild: a question changes no record), anything else as decide.answer does."""
    if isinstance(key, str) and key.startswith(Q.PREFIX):
        return answer_question(root, key, choice)
    return decide.answer(root, key, choice)


def answer_question(root, key: str, choice: str) -> str:
    """`<n>` its option n, `text:<words>`, `dismiss`, or `clear` (open it again)."""
    choice = str(choice or "")
    if choice == "clear":
        args = {"id": key, "action": "reopen"}
    elif choice == "dismiss":
        args = {"id": key, "action": "dismiss"}
    elif choice.startswith("text:"):
        args = {"id": key, "text": choice[len("text:"):]}
    elif choice.isdigit():
        opts = (Q.find(root, key) or {}).get("options") or []
        if not 1 <= int(choice) <= len(opts):
            raise ValueError(f"{key} has no option {choice}")
        args = {"id": key, "choice": opts[int(choice) - 1]}
    else:
        raise ValueError("an answer is an option's number, text:<words>, dismiss or clear")
    try:
        out = qapi.answer_op(Ctx(Path(root), actor="person", confirm=True), args)
    except ApiError as e:
        raise ValueError(e.message) from None
    r = out.get("result") or {}
    bad = (r.get("did") or {}).get("error")
    if bad:                                              # the answer is kept; the option's write did not happen: said, not hidden
        return f"{r.get('said') or 'Answered'}; not done: {bad}"
    return r.get("said") or ("Opened again" if args.get("action") == "reopen" else "")


def arch_cards(root) -> list[dict]:
    """An entry that fits an archetype and nobody has said yes or no to: is it one? An entry that fits several
    is one card (key arc-<body>--*) listing each, with Both and Neither."""
    root = Path(root)
    open_ = _open_arch(root)
    if not open_:
        return []
    defs = A.definitions(root)
    pages = decide._pages(root)
    out = []
    for body, rows in sorted(open_.items(), key=lambda kv: (kv[1][0]["archetype"], -kv[1][0]["score"], kv[1][0]["title"])):
        r0 = rows[0]
        schema = (pages.get(body) or {}).get("schema") or ""
        opts = [{"id": r["archetype"], "label": r["label"], "colour": defs[r["archetype"]]["colour"],
                 "icon": icons.svg(root, defs[r["archetype"]].get("icon") or icons.PLACEHOLDER, 16),
                 "score": r["score"],
                 "facts": [["Shows", html.escape("; ".join(r["met"]) or "—")],
                           ["Lacks", html.escape("; ".join(r["lacks"]) or "—")]]} for r in rows]
        ent = {"name": r0["title"], "schema": schema, "body": body,
               "icon": icons.svg(root, icons.token(schema) or icons.PLACEHOLDER, 16)}
        card = {"g": "arch", "type": "arch", "ent": ent, "opts": opts}
        if len(rows) == 1:
            card.update(key=f"{ARCH}{body}--{r0['archetype']}", q=f"Is “{r0['title']}” {article(r0['label'].lower())}?",
                        why=f"It fits {r0['score']}%.", facts=opts[0]["facts"])
        else:
            card.update(key=f"{ARCH}{body}--*", q=f"Which of these is “{r0['title']}”?", why="", facts=[])
        out.append(card)
    return out


def _arch_decided(root) -> list[dict]:
    pages = decide._pages(Path(root))
    try:
        defs = A.definitions(root)
    except A.ArchetypeError:
        defs = {}
    return [{"key": f"{ARCH}{b}--{a}", "g": "arch", "q": f"Is “{(pages.get(b) or {}).get('title', b)}” "
             f"{article((defs.get(a) or {}).get('label', a).lower())}?", "said": {"yes": "Yes", "no": "No"}[v],
             "gone": b not in pages or a not in defs, "stale": False}
            for b, by in sorted(A.decisions(root).items()) for a, v in sorted(by.items())]


SAID = {"confirmed": "Yes", "rejected": "No"}


def _question(row: dict) -> str:
    """A decision's question, as the open card asked it."""
    rel = row.get("rel")
    if rel == "sameAs":
        return f"Are “{row.get('acap') or row.get('a')}” and “{row.get('bcap') or row.get('b')}” the same entity?"
    if rel == "placedUnder":
        return f"Is “{row.get('subcap') or row.get('sub')}” under “{row.get('supcap') or row.get('sup')}”?"
    if rel == "references":
        return f"Which record is “{row.get('value')}”?"
    return ""


def _sug_question(root, key: str, title) -> str:
    body, _, sid = key[len("sug-"):].partition(".")
    try:
        labels = {e["id"]: e["label"] for e in suggest.enrichers(root)}
    except (OSError, ValueError, SystemExit):
        labels = {}
    rule = suggest.rule_of(sid)
    return f"Offer “{labels.get(rule) or rule.title()}” for {title(body)}?"


def _hide_question(root, key: str, title) -> str:
    body, _, eid = key[len(enrichlog.HIDE):].partition(".")
    row = next((r for r in enrichlog.read(root, body) if r["id"] == eid), {})
    src = row.get("source") or {}
    frm = " ".join(str(x) for x in (src.get("name"), src.get("qid") or src.get("file") or src.get("title")) if x)
    return f"{row.get('label') or 'An enrichment'}{' from ' + frm if frm else ''} on {title(body)}"


def decided(root) -> list[dict]:
    """Every decision written in .hydra/review/: its key, the question it answered (from the last build's
    row, when the build still has one) and what was said, so the page can list it and undo it."""
    root = Path(root)
    given, _ = vd.load(root)
    rows = resources.review_rows(root)
    nodes = resources.declared_nodes(root)
    cap = lambda rid: (nodes.get(rid) or {}).get("caption") or rid
    titles = {b: p.get("title") for b, p in entities.catalog(root).pages.items()} \
        if any(k.startswith(("geo-", "sug-", vd.HIDE)) for k in given) else {}
    title = lambda b: titles.get(b) or b                  # an entity by its H body (geo-H-<body>)
    out = []
    for key, v in sorted(given.items()):
        row = rows.get(key) or {}
        st = vd.status(v) if not key.startswith(vd.PIN_PREFIXES) else None
        if key.startswith(ids.MERGE):
            g, said = "merge", {"confirmed": "The same entity", "rejected": "Different entities"}.get(st, st)
        elif key.startswith(ids.PLACE):
            g, said = "place", {"confirmed": "Yes, placed there", "rejected": "No, not there"}.get(st, st)
        elif key.startswith("ref-"):
            g, said = "ref", "Names nothing here" if v == "none" else cap(str(v))
        elif key.startswith("cap-"):
            g, said = "cap", f"Shown as “{v}”"
        elif key.startswith(stubs.KEY):
            g, said = "stub", f"Made {article(str(v))}"
        elif key.startswith("sug-"):                       # sug-<H body>.<suggestion id>: a dismissed suggestion
            g, said = "sug", "Not wanted"
        elif key.startswith(vd.HIDE):                      # hdn-<H body>.<ledger id>: what an enrichment added, kept off the page
            g, said = "hide", "Hidden"
        elif key.startswith(("end-", missing.KEY)):        # listed from review/cutoffs.py and review/missing.py below
            continue
        elif key.startswith("geo-"):
            g, said = "geo", "Drawn by " + ", ".join(title(b) for b in str(v).split(",") if b)
        else:
            g, said = "other", str(st or v)
        q = _question(row) or {"cap": f"Which name shows for {key[4:]}?", "stub": f"Is “{key[len(stubs.KEY):]}” an entity?",
                               "geo": f"Where is {title(key[6:])} drawn first?"}.get(g) \
            or (_sug_question(root, key, title) if g == "sug" else _hide_question(root, key, title) if g == "hide" else key)
        out.append({"key": key, "g": g, "q": q, "said": said, "gone": not row and g in ("merge", "place", "ref"),
                    "stale": bool(row.get("stale"))})
    ends = cutoffs.decided(root)
    live = {x["key"] for x in ends}
    ends += [{"key": k, "g": "end", "q": k, "said": "Until " + v["end"] if v.get("end") else v["state"].capitalize(), "gone": True, "stale": False}
             for k, v in sorted(given.items()) if k.startswith("end-") and k not in live and vd.valid(k, v)]
    asked = [{"key": q["id"], "g": "questions", "q": q["question"], "said": Q.said(q), "gone": False, "stale": False}
             for q in Q.closed(root)]
    return out + ends + missing.decided(root) + _arch_decided(root) + asked


