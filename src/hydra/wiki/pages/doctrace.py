"""doctrace.py — the Documents Trace's rows (B81): what the kept source gave the archive, read from
`hydra.archive.history.found` and named for the rail, which draws the ledger (assets/doctrace.js).

    found(wiki, body) -> {source, chars, rows, by_time, by_date, counts, cats, icons}

`body` is the page body of a kept source. Each row of `found` keeps its fields and gains
    n   the record's name (a link has none: its ends are `ends`)       b   its page body, "" when it has no page
    k   one word for its kind                                          s   its type
    ends  [{n, b, s, k}, ...] up to two entities a link joins
    d   the record's own date at its precision ("21 Nov 1985", "Nov 1985", "1985"), "" when it has none
`by_date` is the record ids, the dated oldest first, then the undated in the order of the text.
`cats` is [[key, word, icon token]] of the categories the rows hold, in the table's order; `icons` is {token: svg} for them
and for the type icon of each entity row."""
from __future__ import annotations

from pathlib import Path

from hydra.api import sources as kept
from hydra.api.errors import IngestError
from hydra.archive import resources
from hydra.archive.history import categories, found as history
from hydra.schema import loader as schema
from hydra.wiki.look import icons
from hydra.wiki.views import eventdates

SKIP_ENDS = ("transaction", "sources", "payerAccount", "beneficiaryAccount")      # entity properties that are not an end of the link


class Error(Exception):
    """The source is not one this wiki keeps."""


def _local(v) -> str:
    return str(v).rsplit(":", 1)[-1]


def _index(wiki) -> tuple[dict, dict]:
    """({record id: page body}, {name or alias in lower case: page body}), once per wiki; a name two pages share is left out."""
    got = getattr(wiki, "_doctrace_index", None)
    if got is None:
        by_id, by_name, twice = {}, {}, set()
        for b, p in wiki.pages.items():
            for m in p.get("members") or ():
                by_id.setdefault(_local(m), b)
            for n in {str(x).casefold() for x in [p.get("title"), *(p.get("aliases") or ())] if x}:
                if by_name.setdefault(n, b) != b:
                    twice.add(n)
        got = wiki._doctrace_index = (by_id, {n: b for n, b in by_name.items() if n not in twice})
    return got


def source_id(wiki, body: str) -> str:
    """The id of the kept source the page `body` stands for. Raises Error."""
    page = wiki.pages.get(body)
    entries = kept.source_entries(wiki.root) if page else []
    for m in (page or {}).get("members") or ():
        if kept.find_entry(entries, _local(m)):
            return _local(m)
    raise Error("No such source.")


def _records(root: Path) -> dict[str, dict]:
    out = {}
    for f in resources.record_files(root)[0]:
        out.update({r["id"]: r for r in kept.load_records(f) if isinstance(r, dict) and r.get("id")})
    return out


def _values(rec: dict, prop: str) -> list[str]:
    return [str(v) for v in (rec.get("properties") or {}).get(prop) or [] if isinstance(v, (str, int, float))]


def _word(wiki, kind: str, cat: str) -> str:
    label = wiki.type_label(kind) if kind else ""
    return label if cat == "ent" or kind == "Ownership" else label.split(" ")[0]


def of_entity(wiki, body: str) -> list[dict]:
    """The Selected card's Trace: one line per kept source the entity `body` is found in, read from the same
    `history.found` rows as the Documents Trace. [{b: the source's page, t: its name, pages: [page], cat, ic: the
    category's mark (svg), record, at}], the source with the earliest placed quote first."""
    page = wiki.pages.get(body) or {}
    mine = {_local(m) for m in page.get("members") or ()}
    if not mine:
        return []
    by_id, _ = _index(wiki)
    out = []
    for entry in kept.source_entries(wiki.root):
        sid = _local(entry["id"])
        sb = by_id.get(sid)
        if not sb or sb == body:
            continue
        try:
            rows = [r for r in history.found(wiki.root, sid)["rows"] if _local(r["record"]) in mine]
        except (IngestError, OSError, ValueError):
            continue
        if not rows:
            continue
        rows.sort(key=lambda r: (r["at"] is None, r["at"][0] if r["at"] else 0, r["cat"] != "ent"))
        top = rows[0]
        pages = sorted({str(r["page"]) for r in rows if r.get("page")}, key=lambda x: (int(x) if x.isdigit() else 1 << 30, x))
        token = (icons.token(top["schema"]) or icons.PLACEHOLDER) if top["cat"] == "ent" else next((c[2] for c in categories.CATEGORIES if c[0] == top["cat"]), None)
        mark = (icons.svg(wiki.root, token, 14) or icons.svg(wiki.root, "tabler:" + token, 14)) if token else ""
        out.append({"b": sb, "t": wiki.title(sb), "pages": pages, "cat": top["cat"], "ic": mark, "record": top["record"], "at": top["at"]})
    out.sort(key=lambda x: (x["at"] is None, x["t"].casefold()))
    return out


def found(wiki, body: str) -> dict:
    """The Trace of the kept source `body`; see the module text. Raises Error."""
    sid = source_id(wiki, body)
    try:
        got = history.found(wiki.root, sid)
    except IngestError as exc:
        raise Error(str(exc)) from exc
    by_id, by_name = _index(wiki)
    recs = _records(wiki.root)
    schema.load(root=wiki.root)

    def ref(v) -> dict:
        b = by_id.get(_local(v)) or by_name.get(str(v).casefold()) or ""
        if b:
            return {"n": wiki.title(b), "b": b, "s": wiki.pages[b]["schema"], "k": wiki.type_label(wiki.pages[b]["schema"])}
        r = recs.get(_local(v))
        return {"n": (_values(r, "name") or [""])[0] if r else str(v), "b": "", "s": "", "k": ""}

    rows = []
    for row in got["rows"]:
        rec = recs.get(row["record"]) or {}
        name = (_values(rec, "name") or [""])[0]
        ends = []
        if not name:
            try:
                props = [p for p, d in schema.resolve(row["schema"])["props"].items() if d.get("type") == "entity" and p not in SKIP_ENDS]
            except (KeyError, ValueError, TypeError):
                props = []
            ends = [ref(v) for p in props for v in _values(rec, p)][:2]
        b = by_id.get(row["record"], "")
        rows.append({**row, "n": wiki.title(b) if b else name, "b": b, "ends": ends, "d": eventdates.shown(row.get("date")), "s": row["schema"], "k": _word(wiki, row["schema"], row["cat"])})
    keys = {r["cat"] for r in rows}
    cats = [[k, w, ic] for k, w, ic, *_ in categories.CATEGORIES if k in keys and k != "ent"] + \
           ([["ent", "Entities", "users"]] if "ent" in keys else [])
    cats.sort(key=lambda c: [x[0] for x in categories.CATEGORIES].index(c[0]))

    def svg(token: str) -> str:
        return icons.svg(wiki.root, token, 14) or icons.svg(wiki.root, "tabler:" + token, 14)
    ico = {ic: svg(ic) for _, _, ic in cats if ic}
    for r in rows:
        if r["cat"] == "ent":
            tok = icons.token(r["schema"]) or icons.PLACEHOLDER
            ico.setdefault(tok, svg(tok))
            r["ic"] = tok
    by_date = [r["record"] for r in eventdates.chronological(rows, lambda r: r.get("date"))]
    return {**got, "rows": rows, "cats": cats, "by_date": by_date, "icons": {k: v for k, v in ico.items() if v}}
