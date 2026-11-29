"""views/docpanel.py — the Documents page's panel of what one document says (EntityPages.document_views draws it).

    at_mark(at, tag)                      a place in the document ("p. 4 (PDF p. 23)", "PDF p. 4") as a compact mark, the PDF page on hover
    entity_pane(w, L, schema, seen)       the entities of one kind the document names: Name, Date (events only), Page
    merged(items)                         one table per label for what the entities say, the entity as its first column
Both read what the entity pages already draw (cat_row, the sections of `pieces_of`), so nothing is drawn twice."""
from __future__ import annotations

import html
import re

from hydra.wiki.views import eventdates, pagectx

e = html.escape
SUP = re.compile(r"<sup[^>]*>.*?</sup>")
LEFT = {"Officeholders": "Office", "Offices held": "Person", "Participants": "Deal", "Employees": "Organization",
        "Employments": "Person", "Memberships": "Person", "Acted for": "Agent", "Acted for by": "Client", "Family": "Person"}
EMPTY = ("", "—", "no dates")


def at_mark(at: str, tag: str = "sup") -> str:
    """A place in the document as a compact mark: "p. 4" with the PDF page on hover; "PDF p. 4" where the file has no printed label."""
    m = re.match(r"^(.*?) \((PDF [^)]*)\)(.*)$", at.strip())
    shown, tip = (m.group(1) + m.group(3), m.group(2)) if m else (at.strip(), "")
    return f"<{tag} class=pg{f' title={chr(39)}{e(tip)}{chr(39)}' if tip else ''}>{e(shown)}</{tag}>" if shown else ""


def _place(s) -> str:
    return (f"p. {s['label']} (PDF p. {s['pdf']})" if s.get("label") else f"PDF p. {s['pdf']}") if s.get("pdf") else ""


def entity_pane(w, L, schema: str, seen: dict) -> str:
    """The rows of the entities of one kind among `seen` {body: {at, pdf, label}}: the wiki's category row, then the date
    (events: each its own, oldest first, the undated in the document's order) and the page where the document first names it."""
    c = pagectx.Ctx(w, L, None)
    items = [b for b in seen if w.pages[b]["schema"] == schema]
    date = lambda b: next((str(v["value"]) for v in c.values(w.pages[b], "date") if v.get("value")), "") if schema == "Event" else ""
    items = eventdates.chronological(items, date, lambda b: seen[b]["at"]) if schema == "Event" else sorted(items, key=lambda b: (seen[b]["at"] is None, seen[b]["at"] or 0))
    rows = []
    for b in items:
        row, d = w.cat_row(L, c, b, schema), date(b)
        if d:                                     # the date column says the year: the row's own year-only line would repeat it
            row = re.sub(r"<small>\d{4}</small>", "", row)
        aside = (f"<span class=cl-date>{e(eventdates.shown(d))}</span>" if schema == "Event" else "") + (at_mark(_place(seen[b]), "span") or "<span class=pg></span>")
        rows.append(row[:-len("</li>")] + f"<span class=cl-aside>{aside}</span></li>")
    head = "<div class=cl-head><span>Name</span>" + ("<span>Date</span>" if schema == "Event" else "") + "<span>Page</span></div>"
    return f"<section class=cl-panel>{head}<ul class=cl-list>{''.join(rows)}</ul></section>"


def _cells(row: str) -> list[str]:
    return re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)


def _rows(body: str, label: str) -> tuple[list[str], list[list[str]]]:
    """(column heads, rows of cells) of one entity's section, the entity itself left out. ValueError for a shape it does not know."""
    kin = re.search(r"<h4>With (<a.*?</a>) \(\d+\)</h4>", body)
    body = re.sub(r"<h3 id=issue>.*?</h3>|<h4>With .*?</h4>", "", body).strip()
    if "<table" in body:
        if body.count("<table") != 1 or not re.match(r"^<table[^>]*>.*</table>$", body, re.S):
            raise ValueError("table")
        rows = [_cells(r) for r in re.findall(r"<tr>(.*?)</tr>", body, re.S)]
        if "wikitable kin" in body:
            return ["Relative", "Relation", "With", "Life"], [[r[0], r[1].capitalize(), kin.group(1) if kin else "", r[2]] for r in rows[1:]]
        if any(len(r) != len(rows[0]) for r in rows):
            raise ValueError("ragged")
        return rows[0], rows[1:]
    if re.match(r"^<ul class=conns>.*</ul>$", body, re.S):
        rr = []
        for li in re.findall(r"<li[^>]*>(.*?)</li>", body, re.S):
            nm = re.search(r"<span class=nm>(.*?)</span>(?:<span class=sub>(.*?)</span>)?</span>$", li, re.S)
            if not nm:
                raise ValueError("li")
            rr.append([nm.group(1), nm.group(2) or ""])
        return ["Linked", "Relation" if label == "Relationships" else "Role"], rr
    if re.match(r"^<dl class=recorded>.*</dl>$", body, re.S):
        return ["Note"], [[d] for d in re.findall(r"<dt>.*?</dt><dd[^>]*>(.*?)</dd>", body, re.S)]
    if body.startswith("<p>"):
        found = re.findall(r"(?:^|; |<p>)([A-Za-z ]+): (<a.*?</a>(?:<sup[^>]*>.*?</sup>)?)", body)
        if not found:
            raise ValueError("p")
        return ["Relative", "Relation", "With", "Life"], [[a, rel, "", ""] for rel, a in found]
    raise ValueError("shape")


def _table(label: str, blocks: list[tuple[str, list[str], list[list[str]]]]) -> str:
    """One table: [(entity link, heads, rows)] sharing the same heads -> the entity once per run, the page as the last column."""
    heads = blocks[0][1]
    rows = [(ent if i == 0 else "", [SUP.sub("", c) for c in r], "".join(SUP.findall("".join(r)))) for ent, _, rr in blocks for i, r in enumerate(rr)]
    keep = [j for j, h in enumerate(heads) if h not in ("No.", "") and any(re.sub(r"<[^>]+>", "", r[j]).strip() not in EMPTY for _, r, _ in rows)]
    nw = lambda c: f"<td class=nw>{c}</td>" if re.fullmatch(r"—|\d{4}(?:-\d\d){0,2}", c.strip()) else f"<td>{c}</td>"
    th = f"<th>{LEFT.get(label, 'Entity')}</th>" + "".join(f"<th>{heads[j]}</th>" for j in keep) + "<th class=pgc>Page</th>"
    trs = "".join(f"<tr><td class=en>{ent}</td>{''.join(nw(r[j]) for j in keep)}<td class=pgc>{pg}</td></tr>" for ent, r, pg in rows)
    return f"<div class=mt><table class='wikitable merged'><tr>{th}</tr>{trs}</table></div>"


def merged(items: list[tuple[str, str]]) -> str:
    """`items`: [(entity link, the entity's section html)] of one section name -> one heading and one merged table per kind of
    table the entities' sections have. ValueError when a section is not of a shape it can merge (the caller then draws them as they are)."""
    out, by_label = [], {}
    for ent, h in items:
        m = re.match(r"<h2([^>]*)>(.*?)</h2>(.*)$", h, re.S)
        label = re.sub(r"<span class=info.*?</span>", "", m.group(2)).strip() if m else ""
        by_label.setdefault(label, (m.group(1) if m else "", []))[1].append((ent, m.group(3) if m else h))
    for label, (attrs, blocks) in by_label.items():
        shapes = {}
        for ent, body in blocks:
            heads, rows = _rows(body, label)
            shapes.setdefault(tuple(heads), []).append((ent, list(heads), rows))
        out.append(f"<h2 class=gl{attrs}>{label}</h2>" + "".join(_table(label, s) for s in shapes.values()))
    return "".join(out)
