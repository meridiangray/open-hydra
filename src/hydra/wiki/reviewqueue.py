"""reviewqueue.py — the open questions of the last build, as the cards the review page shows, and the
decisions already made, so the page can answer the one and undo the other.

`hydra-ctl review` and hydra-mcp `open_questions` read the same questions (cli/todo.collect); this
turns each into the card the page draws (assets/review.html), so /review.json is the archive's own
queue, not a sample.

    cards(root)   -> [{g, type, key, ...}]   g: merge | ref | place | arch | end | stale | contra | broken
    decided(root) -> [{key, q, said, ...}]   every decision in .hydra/review/, as the page lists it
    answer(root, key, choice)                 `hydra-ctl answer`, then the archive and its pages rebuilt;
                                              choice "clear" removes the decision wherever it is written
"""
from __future__ import annotations

import html
from collections import defaultdict
from pathlib import Path

from hydra import layout, resources
from hydra.text import a as article
from hydra.cli import todo
from hydra.review import cutoffs, missing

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
        from hydra import schema as hschema
        hschema.ensure()
        for name in sorted(hschema.SCHEMA):
            for k, v in hschema.resolve(name)["props"].items():
                _PTYPE.setdefault(k, (name, v.get("type") or ""))
    return _PTYPE.get(prop, ("", ""))


def _show_one(prop: str, raw: str, nodes: dict) -> str:
    """One recorded value as the wiki says it (html): a country as flag and name, a coded value by its label, a date as
    the wiki writes it, a record id as the entity's name."""
    from hydra import dates
    from hydra.wiki import views
    schema, kind = _ptype(prop)
    code = views.STD.kind_of(schema, prop, kind) if schema else None
    if code == "country":
        return views.country_html(raw)
    if code:
        return html.escape(views.coded(code, raw))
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
    return out


ARCH = "arch-"        # arch-<H body>--<archetype id>: is this entry one of these? (hydra/archetypes.py)


def _pages(root: Path) -> dict:
    return {p["body"]: p for p in resources.read_jsonl_kept(root / layout.UNIVERSE_PARSED / "pages.jsonl")
            if (p.get("scope") or {}).get("in", True)}


def _open_arch(root) -> dict[str, list[dict]]:
    """Per entry (H body), the archetype rows it fits that nobody has said yes or no to, best score first."""
    from hydra import archetypes as A
    try:
        rows = A.report(root, _pages(Path(root)))
    except (A.ArchetypeError, OSError):
        return {}
    out: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: (-r["score"], r["archetype"])):
        if not r["said"] and r["score"] >= r["fit"]:
            out.setdefault(r["body"], []).append(r)
    return out


def arch_cards(root) -> list[dict]:
    """An entry that fits an archetype and nobody has said yes or no to: is it one? An entry that fits several
    is one card (key arch-<body>--*) listing each, with Both and Neither."""
    from hydra import archetypes as A
    from hydra.wiki import icons
    root = Path(root)
    open_ = _open_arch(root)
    if not open_:
        return []
    defs = A.definitions(root)
    pages = _pages(root)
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


def _answer_arch(root, key: str, choice: str) -> str:
    from hydra import archetypes as A
    body, _, aid = key[len(ARCH):].partition("--")
    if aid != "*":
        return A.decide(root, body, aid, {"confirm": "yes", "reject": "no"}.get(choice, choice))
    listed = [r["archetype"] for r in _open_arch(root).get(body, [])]
    if not listed:
        raise ValueError("nothing is open to decide for this entry")
    if choice == "both":
        yes = listed
    elif choice == "neither":
        yes = []
    elif choice in listed:
        yes = [choice]
    else:
        raise ValueError(f"{choice!r} is not one of: {', '.join(listed)}, both, neither")
    return "; ".join(A.decide(root, body, a, "yes" if a in yes else "no") for a in listed)


def _arch_decided(root) -> list[dict]:
    from hydra import archetypes as A
    pages = _pages(Path(root))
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
    from hydra import suggest
    try:
        labels = {e["id"]: e["label"] for e in suggest.enrichers(root)}
    except (OSError, ValueError, SystemExit):
        labels = {}
    rule = sid.partition(".")[0]
    return f"Offer “{labels.get(rule) or rule.title()}” for {title(body)}?"


def _hide_question(root, key: str, title) -> str:
    from hydra import enrichlog
    body, _, eid = key[len(enrichlog.HIDE):].partition(".")
    row = next((r for r in enrichlog.read(root, body) if r["id"] == eid), {})
    src = row.get("source") or {}
    frm = " ".join(str(x) for x in (src.get("name"), src.get("qid") or src.get("file") or src.get("title")) if x)
    return f"{row.get('label') or 'An enrichment'}{' from ' + frm if frm else ''} on {title(body)}"


def decided(root) -> list[dict]:
    """Every decision written in .hydra/review/: its key, the question it answered (from the last build's
    row, when the build still has one) and what was said, so the page can list it and undo it."""
    from hydra.review import verdicts as vd
    root = Path(root)
    given, _ = vd.load(root)
    rows = resources.review_rows(root)
    nodes = resources.declared_nodes(root)
    cap = lambda rid: (nodes.get(rid) or {}).get("caption") or rid
    titles = {p.get("body"): p.get("title") for p in resources.read_jsonl_kept(root / layout.UNIVERSE_PARSED / "pages.jsonl")}         if any(k.startswith(("geo-", "sug-", "hide-")) for k in given) else {}
    title = lambda b: titles.get(b) or b                  # an entity by its H body (geo-H-<body>)
    out = []
    for key, v in sorted(given.items()):
        row = rows.get(key) or {}
        st = vd.status(v) if not key.startswith(vd.PIN_PREFIXES) else None
        if key.startswith("merge-"):
            g, said = "merge", {"confirmed": "The same entity", "rejected": "Different entities"}.get(st, st)
        elif key.startswith("place-"):
            g, said = "place", {"confirmed": "Yes, placed there", "rejected": "No, not there"}.get(st, st)
        elif key.startswith("ref-"):
            g, said = "ref", "Names nothing here" if v == "none" else cap(str(v))
        elif key.startswith("cap-"):
            g, said = "cap", f"Shown as “{v}”"
        elif key.startswith("stub-"):
            g, said = "stub", f"Made {article(str(v))}"
        elif key.startswith("sug-"):                       # sug-<H body>.<suggestion id>: a dismissed suggestion
            g, said = "sug", "Not wanted"
        elif key.startswith("hide-"):                      # hide-<H body>.<ledger id>: what an enrichment added, kept off the page
            g, said = "hide", "Hidden"
        elif key.startswith(("end-", missing.KEY)):        # listed from review/cutoffs.py and review/missing.py below
            continue
        elif key.startswith("geo-"):
            g, said = "geo", "Drawn by " + ", ".join(title(b) for b in str(v).split(",") if b)
        else:
            g, said = "other", str(st or v)
        q = _question(row) or {"cap": f"Which name shows for {key[4:]}?", "stub": f"Is “{key[5:]}” an entity?",
                               "geo": f"Where is {title(key[6:])} drawn first?"}.get(g) \
            or (_sug_question(root, key, title) if g == "sug" else _hide_question(root, key, title) if g == "hide" else key)
        out.append({"key": key, "g": g, "q": q, "said": said, "gone": not row and g in ("merge", "place", "ref"),
                    "stale": bool(row.get("stale"))})
    ends = cutoffs.decided(root)
    live = {x["key"] for x in ends}
    ends += [{"key": k, "g": "end", "q": k, "said": "Until " + v["end"] if v.get("end") else v["state"].capitalize(), "gone": True, "stale": False}
             for k, v in sorted(given.items()) if k.startswith("end-") and k not in live and vd.valid(k, v)]
    return out + ends + missing.decided(root) + _arch_decided(root)


def answer(root, key: str, choice: str) -> str:
    """Record one decision as `hydra-ctl answer` does (choice "clear" removes it from every verdicts
    file that holds it), then rebuild the archive and its pages. Returns what was written."""
    root = Path(root)
    if not isinstance(key, str) or not key or not isinstance(choice, str) or not choice:
        raise ValueError("an answer needs a key and a choice")
    if key.startswith("sug-"):                             # a dismissed suggestion: only "clear" offers it again
        if choice != "clear":
            raise ValueError("a dismissed suggestion can only be cleared")
        from hydra import history
        from hydra.cli import answer as cli
        cli.set_verdict(root / layout.VERDICTS, key, None)
        history.auto(root, f"wiki review: offer {key} again")
        return f"Cleared {key}"
    if key.startswith(ARCH):                               # kept in the universe by H body: no rebuild
        said = _answer_arch(root, key, choice)
        from hydra import history
        history.auto(root, f"wiki review: archetype {key} {choice}")
        return said
    if choice.startswith("set:") and (key.startswith(("end-", missing.KEY))):     # a typed date and its state: the record itself
        return _answer_date(root, key, choice)
    from hydra import build
    from hydra.cli import answer as cli
    from hydra.review import verdicts as vd
    from hydra.universe import build as ubuild
    if key.startswith(missing.KEY):                        # a date nobody could give: kept so it is not asked again
        if choice not in ("unknown", "clear"):
            raise ValueError("a missing date takes a date with its state, unknown, or clear")
        if key not in {x["key"] for x in missing.asks(root)} and choice != "clear":
            raise ValueError(f"{key} is not a date this archive expects")
        from hydra import history
        cli.set_verdict(root / layout.VERDICTS, key, "unknown" if choice == "unknown" else None)
        history.auto(root, f"wiki review: answer {key} {choice}")
        return f"Cleared {key}" if choice == "clear" else f"{key}: unknown"
    value = cli.value_for(root, key, choice)
    k = cli.h_key(root, key)
    if value is None:
        for f in vd.files(root):
            doc = vd._yaml(f)
            for x in {key, k}:
                if isinstance(doc, dict) and x in doc:      # only the files that hold it are written
                    cli.set_verdict(f, x, None)
        said = f"Cleared {key}"
    else:
        said = cli.set_verdict(root / layout.VERDICTS, k, value) or ""
    build.build_archive(root)
    ubuild.build(root)
    from hydra import history                             # in the archive's history, as `hydra-ctl answer` is
    history.auto(root, f"wiki review: answer {key} {choice}")
    return said


def _answer_date(root, key: str, choice: str) -> str:
    """`set:<date>|<state>`: the date is written onto the record (an open end's `endDate`, or the missing property)."""
    date, state = missing.parse(choice)
    if key.startswith(cutoffs.vd.END):
        rec, prop = key[len(cutoffs.vd.END):], "endDate"
        if key not in {x["key"] for x in cutoffs.links(root)}:
            raise ValueError(f"{key} is not an open end")
    else:
        rec, _, prop = key[len(missing.KEY):].rpartition(".")
        if key not in {x["key"] for x in missing.asks(root)}:
            raise ValueError(f"{key} is not a date this archive expects")
    try:
        said = missing.set_date(root, rec, prop, date, state)
    except missing.Refused as e:
        raise ValueError(str(e)) from None
    if key.startswith(cutoffs.vd.END):                     # the end is stated now: the judgement it replaces goes
        from hydra.cli import answer as cli
        cli.set_verdict(root / layout.VERDICTS, key, None)
    return said
