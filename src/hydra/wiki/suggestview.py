"""suggestview.py — the Suggestions panel's server side (design D2, mock-up B2): what the page lists, the cast a
click shows, and the writes Apply and Dismiss make. The engine is hydra/suggest.py; this only shapes its answers for
the page and runs the tool its `apply` names, as hydra-mcp's `apply_suggestion` does.

    items(root, body)                  -> [{id, tab, kind, rule, icon, label, tip, note}]   local data only
    view(root, body, id, pick=None)    -> {html, apply: {label, enabled, reason, ticks}}      a probe runs here (network)
    apply(root, body, id, picks)       -> what was written                                    then the caller reloads
    dismiss(root, body, id)            -> the verdict line
"""
from __future__ import annotations

import re
from html import escape as e
from pathlib import Path

from hydra import suggest
from hydra import text as htext
from hydra.wiki import icons

TAB_LABEL = {"graduate": ("Transform", "grad", "Give a value in this entity its own typed entity"),
             "enrich": ("Enrich", "enrich", "Ask an outside source about this entry"),
             "link": ("Link", "link", "Join this entity to others in the archive and universe")}

# lucide (ISC), drawn the way the wiki's own icon files are; the shipped set has no sparkles, key, tag or search
PATHS = {
    "grad": '<path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z"/><path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/>',
    "enrich": '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "place": '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
    "post": '<path d="M11.562 3.266a.5.5 0 0 1 .876 0L15.39 8.87a1 1 0 0 0 1.516.294L21.183 5.5a.5.5 0 0 1 .798.519l-2.834 10.246a1 1 0 0 1-.956.734H5.81a1 1 0 0 1-.957-.734L2.02 6.02a.5.5 0 0 1 .798-.519l4.276 3.664a1 1 0 0 0 1.516-.294z"/><path d="M5.5 21h13"/>',
    "member": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><path d="M16 3.128a4 4 0 0 1 0 7.744"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><circle cx="9" cy="7" r="4"/>',
    "key": '<path d="m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4"/><path d="m21 2-9.6 9.6"/><circle cx="7.5" cy="15.5" r="5.5"/>',
    "tag": '<path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".5" fill="currentColor"/>',
    "wikidata": '<path d="m16 3 4 4-4 4"/><path d="M20 7H4"/><path d="m8 21-4-4 4-4"/><path d="M4 17h16"/>',
    "search": '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
    "wikipedia": '<path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>',
    "image": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "source": '<path d="M10 18v-7"/><path d="M11.119 2.205a2 2 0 0 1 1.762 0l7.84 3.846A.5.5 0 0 1 20.5 7h-17a.5.5 0 0 1-.22-.949z"/><path d="M14 18v-7"/><path d="M18 18v-7"/><path d="M3 22h18"/><path d="M6 18v-7"/>',
    "same": '<circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M6 21V9a9 9 0 0 0 9 9"/>',
    "arrow": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "eye": '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    "reset": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    # Tabler (MIT): message-circle, send
    "chat": '<path d="M3 20l1.3 -3.9c-2.324 -3.437 -1.426 -7.872 2.1 -10.374c3.526 -2.501 8.59 -2.296 11.845 .48c3.255 2.777 3.695 7.266 1.029 10.501c-2.666 3.235 -7.615 4.215 -11.574 2.293l-4.7 1"/>',
    "send": '<path d="M10 14l11 -11"/><path d="M21 3l-6.5 18a.55 .55 0 0 1 -1 0l-3.5 -7l-7 -3.5a.55 .55 0 0 1 0 -1l18 -6.5"/>',
}
SHORT = {"wikidata": "Wikidata", "wikidata.search": "Wikidata", "wikipedia.lead": "Wikipedia", "wikidata.P18": "Commons",
         "wikipedia.footnotes": "Wikipedia"}
APPLY = {"locate": "Locate", "appoint": "Appoint", "affiliate": "Affiliate", "identify": "Identify", "classify": "Classify",
         "wikidata": "Add {n} to page", "wikipedia": "Apply", "commons": "Link image", "footnotes": "Swap", "wikidata-find": "Match", "merge": "Merge", "resolve": "Link", "places": "Apply"}
LEVEL = {"adm0": "Country", "adm1": "Adm1", "adm2": "Adm2", "adm3": "Adm3", "settlement": "City", "site": "Site", "address": "Address",
         "point": "Point"}                                        # as the Labels Geography chips word them
NO_OP = {"identify": "No operation adds a key to a record yet"}


def icon(name: str, size: int = 15) -> str:
    return ('<svg class="ico" aria-hidden="true" xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">%s</svg>'
            % (size, size, PATHS.get(name) or PATHS["tag"]))


def note(s: dict) -> str:
    """The quiet words at the right of a row: the value it concerns, or where it asks."""
    pv, k = s["preview"], s["kind"]
    if k == "cast":
        return str(pv.get("value") or "")
    if k == "merge":
        return str((pv.get("other") or {}).get("name") or "")
    if k == "place":
        return LEVEL.get(pv.get("level"), str(pv.get("level") or ""))
    if k == "resolve":
        return str(pv.get("name") or "")
    return SHORT.get(pv.get("source"), "")


def items(root, body: str) -> list[dict]:
    return items_state(root, body)[0]


def items_state(root, body: str, defer: bool = False) -> tuple[list[dict], bool]:
    """(items, pending): with `defer`, places the live wiki's place worker has not matched yet are left out and
    pending is True (the band is asked again)."""
    found, pending = suggest.suggestions_state(root, body, True, defer)
    return [{"id": s["id"], "tab": s["tab"], "kind": s["kind"], "rule": s["rule"], "icon": s["icon"], "label": s["label"],
             "tip": s["tip"], "note": note(s)} for s in found], pending


# ---- the strip and its drawer (views.action_band hands over to this) ------------------------------------------

def _when(iso: str) -> str:
    import time
    try:
        return time.strftime("%d %b %Y", time.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ")).lstrip("0")
    except ValueError:
        return ""


def _from(row: dict) -> str:
    s = row.get("source") or {}
    return " ".join(str(x) for x in (s.get("name"), s.get("qid") or s.get("file") or s.get("title")) if x)


def _label(page: dict, prop: str) -> str:
    """A field as a reader sees it: the infobox's word, the schema's label, else its code name in words."""
    from hydra import schema
    pdefs = schema.resolve(page["schema"])["props"] if page["schema"] in schema.SCHEMA else {}
    return FIELD.get(prop) or (pdefs.get(prop) or {}).get("label") or htext.words(prop)


def _role_label(root, role: str) -> str:
    """A geo link's role as geo.yaml names it (`born` -> Born), else in words."""
    from hydra.geo import conf as gconf
    try:
        got = (gconf.load(root).get("roles") or {}).get(role) or {}
    except Exception:                                    # a broken geo.yaml: the word itself
        got = {}
    return str(got.get("label") or htext.words(role))


def _wrote(page: dict, row: dict) -> list[str]:
    """What one ledger line wrote, as short phrases: the fields as the infobox names them, the image, the section."""
    from hydra import enrichlog
    w = row.get("wrote") or {}
    out = []
    for c in enrichlog.shown_claims(w):
        for v in c.get("added") or ():
            shown = (c.get("as") or {}).get(v)
            out.append(f"{_label(page, c['property'])} {_plain(shown) if shown else _plain(_shown(page, c['property'], v))}")
    out += [f"image {Path(f).name}" for f in w.get("files") or ()]
    out += [f"section {s}" for s in w.get("sections") or ()]
    return out


def added(root, page: dict) -> list[dict]:
    from hydra import enrichlog
    return [{"id": r["id"], "label": r.get("label") or r["enricher"].title(), "from": _from(r), "at": _when(r.get("at")),
             "what": _wrote(page, r), "hidden": r["hidden"]} for r in enrichlog.entries(root, page["body"])]


def band(root, p: dict) -> str:
    """The Suggestions pill beside the action button: one icon per tab with its count, and the window it opens, docked
    beside the button (tabs, the list, the cast; assets/suggest.js moves both into the action button's place and fills the cast), and in Enrich what was added before (Hide, Delete) and Reset. The tabs are
    always there; the Enrich list names every enricher that fits the entry."""
    from hydra.wiki import assets
    found, pending = items_state(root, p["body"], defer=True)
    try:
        rows_added = added(root, p)
    except (OSError, ValueError, KeyError, SystemExit):
        rows_added = []
    n = {t: sum(1 for x in found if x["tab"] == t) for t in TAB_LABEL}
    tabs = lambda cls, size, count: "".join(
        f"<button type=button{' role=tab' if cls == 'vt' else ' class=si role=tab'} data-tab='{t}' aria-selected=false"
        f" title='{e(lab + ': ' + tip)}'>{icon(ic, size)}"
        + (f"{e(lab)}{f'<small>{n[t]}</small>' if n[t] else ''}" if count else (f"<span class=dot>{n[t]}</span>" if n[t] else "")) + "</button>"
        for t, (lab, ic, tip) in TAB_LABEL.items())
    # Transform's own quick change, Rename (the action button's window, assets/act.js), is the first row of its list
    rename = (f"<li><button type=button class='row sg-rename' data-t='{e(p['title'], quote=True)}' title='Rename'>{icons.svg(root, 'cursor-text', 14) or icons.svg(root, 'pencil', 14)}"
              f"<b>Rename</b><span class=q>Name</span></button></li>")
    lists = "".join(
        f"<ul class=sg-list data-list='{t}' hidden>" + (rename if t == "graduate" else "") + "".join(
            f"<li><button type=button class=row data-sg='{e(x['id'])}' title='{e(x['tip'])}'>{icon(x['icon'], 14)}"
            f"<b>{e(x['label'])}</b><span class=q>{e(x['note'])}</span></button></li>" for x in found if x["tab"] == t)
        + "</ul>" for t in TAB_LABEL)
    # what was added before: folded under one line; each entry one line (what, from where, when) that opens to what it
    # wrote, with Hide and Delete as icons (owner, 2026-11-19)
    add_rows = "".join(
        f"<li class='ad{' hid' if a['hidden'] else ''}' data-e='{e(a['id'])}'><details><summary><b>{e(a['label'])}</b>"
        f"<span class=q>{e(' · '.join(x for x in (a['from'], a['at']) if x))}</span></summary>"
        f"<ul class=ad-w>{''.join(f'<li>{e(w)}</li>' for w in a['what'])}</ul>"
        f"<div class=ad-b><button type=button class=ad-hide title='{'Show' if a['hidden'] else 'Hide'}' aria-label='{'Show' if a['hidden'] else 'Hide'}'>"
        f"{icon('eye' if a['hidden'] else 'eye-off', 14)}</button>"
        f"<button type=button class=ad-del title=Delete aria-label=Delete>{icon('trash', 14)}</button></div></details></li>" for a in rows_added)
    extra = ("<div class=sg-added data-list=enrich hidden>"
             + (f"<details class=sg-hist><summary>Added <small>{len(rows_added)}</small></summary><ul class=sg-add>{add_rows}</ul></details>" if add_rows else "")
             + "</div>")
    bar = (f"<div class=sg-bar><div class=sg-foot data-list=enrich hidden><button type=button class=sg-purge title='Purge Wikidata data' aria-label='Purge Wikidata data'>{icons.svg(root, 'wiki-w', 16)}</button>"
           f"<button type=button class=sg-reset title='Reset suggestions' aria-label='Reset suggestions'>{icon('reset', 16)}</button></div></div>")
    return (f"<div class=sg-src data-sg-root data-body='{e(p['body'])}'{' data-pending=1' if pending else ''} hidden>"
            f"<div class='sg act-pill'><div class=strip role=tablist aria-label=Suggestions>{tabs('si', 17, False)}"
            f"</div></div>"
            f"<div class='sg sg-win'><div class=drawer><div class=vs-tabs role=tablist>{tabs('vt', 14, True)}</div>"
            f"<div class=sg-body><div class=cast hidden></div>{lists}{extra}</div>{bar}</div></div>"
            f"{assets.tag('suggest.js')}</div>")


def preview(root, body: str, op: str, eid: str = "", forget: bool = True) -> dict:
    """What Delete or Reset would do, as the cast shows it: the lines, and the button that confirms."""
    from hydra import enrichlog
    root = Path(root)
    ctx, page = suggest._page(root, body)
    row = lambda f, v: f"<div class=cl><span class=f>{e(f)}</span><span>{e(v)}</span></div>"
    if op == "delete":
        p = enrichlog.plan(root, page["body"], eid)
        rows = []
        for c in p["claims"]:
            if c.get("plumbing"):
                continue
            nm = lambda v: _plain(c["as"].get(v)) if c["as"].get(v) else _plain(_shown(page, c["property"], v))
            rows += [row(_label(page, c["property"]), nm(v)) for v in c["remove"]]
            rows += [row(_label(page, c["property"]), f"put back {nm(v)}") for v in c["restore"]]
        rows += [row("image", Path(f).name) for f in p["files"]]
        rows += [row("rule", Path(r["set"].get("portrait") or "hints").name) for r in p["rules"]]
        rows += [row("section", s) for s in p["sections"]]
        return {"html": f"<h3>{icon('trash', 15)}Delete {e(p['label'])}</h3><div class=sgrows>{''.join(rows)}</div>",
                "apply": {"label": "Delete", "enabled": bool(rows or p["records"]), "reason": "Nothing of it is left to remove", "ticks": 0},
                "op": "/suggest/delete"}
    if op == "purge":
        p = enrichlog.purge_plan(root, page["body"], forget)
        rows = [row(_label(page, f["property"]), ", ".join(f["values"])) for f in p["facts"]]
        rows += [row("record", r["name"]) for r in p["records"] if not r["main"]]
        rows += [row("source", d["title"]) for d in p["docs"]]
        for c in p["claims"]:
            rows += [row(_label(page, c["property"]), _plain(c["as"].get(v)) if c["as"].get(v) else str(v)) for v in c["remove"]]
        rows += [row("key", v) for k in p["pins"] for v in k["values"]]
        if p["probes"] or p["dismissed"]:
            rows.append(row("kept answers", "Compare, Match" if forget else "Compare"))
        tick = (f"<label class=sg-forget><input type=checkbox class=pg-forget{' checked' if forget else ''}>"
                f"<span>also forget the match</span></label>")
        return {"html": f"<h3>{icon('trash', 15)}Purge Wikidata</h3><div class=sgrows>{''.join(rows)}</div>{tick}",
                "apply": {"label": "Purge", "enabled": not enrichlog.purge_empty(p), "reason": "Wikidata added nothing to this entry", "ticks": 0},
                "op": "/suggest/purge"}
    p = enrichlog.reset_plan(root, page["body"])
    lab = {x["id"]: x["label"] for x in suggest.enrichers(root)}
    name = lambda s: lab.get(s.split(".")[0]) or s.split(".")[0].title()
    rows = []
    said = p["dismissed"] + [d["id"] for d in p["decided"]]
    if said:
        rows.append(row("not wanted", ", ".join(name(s) for s in said)))
    kept = sorted({Path(f).parent.name for f in p["probes"]})
    if kept:
        rows.append(row("kept answers", ", ".join(lab.get(k) or k.title() for k in kept)))
    return {"html": f"<h3>{icon('reset', 15)}Reset</h3><div class=sgrows>{''.join(rows)}</div>",
            "apply": {"label": "Reset", "enabled": bool(rows), "reason": "Nothing was dismissed or kept for this entry", "ticks": 0},
            "op": "/suggest/reset"}


def hide(root, body: str, eid: str, on: bool = True) -> dict:
    from hydra import enrichlog
    ctx, page = suggest._page(root, body)
    return enrichlog.hide(root, page["body"], eid, on)


def delete(root, body: str, eid: str) -> dict:
    from hydra import enrichlog
    ctx, page = suggest._page(root, body)
    out = enrichlog.delete(Path(root), page["body"], eid)
    suggest._CACHE.clear()
    return out


def purge(root, body: str, forget: bool = True) -> dict:
    from hydra import enrichlog
    ctx, page = suggest._page(root, body)
    out = enrichlog.purge(Path(root), page["body"], forget)
    suggest._CACHE.clear()
    return out


def reset(root, body: str) -> dict:
    from hydra import enrichlog
    ctx, page = suggest._page(root, body)
    return enrichlog.reset(Path(root), page["body"])


# ---- the cast ---------------------------------------------------------------------------------------------

def _q(text) -> str:
    return f"<span class=q>{e(str(text))}</span>"


def _chip(text, ic: str) -> str:
    return f"<span class=kindchip>{ic}{e(str(text))}</span>"


def _line(field: str, before: str, after: str, ref: str = "", pick: str = "", tip: str = "") -> str:
    """One row of a cast. `tip`: the full reference (a register key, where it was found), on hover only."""
    ref = f"<div class=ref>{e(ref)}</div>" if ref else ""
    arrow = icon("arrow", 14)
    title = f" title='{e(tip)}'" if tip else ""
    if pick:
        return (f"<div class='cl tk'{title}>{pick}<span class=f>{e(field)}</span><span class=b>{before}</span>{arrow}"
                f"<div>{after}{ref}</div></div>")
    return f"<div class=cl{title}><span class=f>{e(field)}</span><span class=ch>{before}{arrow}<span>{after}{ref}</span></span></div>"


def _radio(i: int, on: bool) -> str:
    return f"<input type=radio name=cand value={i}{' checked' if on else ''} aria-label='Choose this one'>"


def _tick(i: int) -> str:
    return f"<input type=checkbox value={i} checked aria-label='Apply this change'>"


def _where(c: dict) -> str:
    return {"archive": "in this archive", "universe": "in the universe", "register": "local register",
            "keys": "key rules", "new": "a new entry"}.get(c.get("source"), "")


def _place(c: dict) -> str:
    within = [str(w).split(":", 1)[-1] for w in c.get("within") or []]
    return str(c.get("title") or "") + (f", {within[-1]}" if within else "") + (f" ({c['_q']})" if c.get("_q") else "")


def _cell(root, c: dict, to: str | None) -> tuple[str, str]:
    """(chip html, reference) for one candidate of a cast or Resolve."""
    if c.get("source") == "register":
        return _chip(_place(c), icon("place", 12)), str(c["key"])
    if c.get("source") == "keys":
        return _chip(c["key"], icon("key", 12)), "from the key rules"
    if c.get("source") == "new":
        return _chip(f"New {c.get('schema') or 'entry'}", icon("grad", 12)), "a new entry"
    ic = icons.svg(root, icons.token(c.get("schema") or "") or icons.PLACEHOLDER, 12)
    return _chip(_place(c), ic), ""


def _clip(text: str, n: int) -> str:
    text = str(text)
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def _plain(text) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(text or ""))).strip()


def _cast_rows(root, page: dict, s: dict) -> tuple[list[str], int, int]:
    """(rows, how many carry a tick, how many a radio) for a Transform or Link suggestion, from its preview."""
    pv, k, rule = s["preview"], s["kind"], s["rule"]
    chip_here = _chip(page["title"], icons.svg(root, icons.token(page["schema"]) or icons.PLACEHOLDER, 12))
    if rule == "classify":
        a = pv["candidates"][0]
        return [_line("type", _chip(page["schema"], icons.svg(root, icons.token(page["schema"]) or icons.PLACEHOLDER, 12)),
                      _chip(a["label"], icon("tag", 12)), "")], 0, 0     # the signs met: too much text (owner 2026-11-20)
    if k == "merge":
        o = pv["other"]
        crit = pv.get("criteria") or ""
        return [_line("entry", chip_here, _chip(o["name"], icons.svg(root, icons.token(page["schema"]) or icons.PLACEHOLDER, 12)),
                      str(crit))], 0, 0
    cands = pv.get("candidates") or []
    many = len(cands) > 1
    rows = []
    prop = (pv.get("field") or "").partition(".")[2] or pv.get("name") or "name"
    field = _label(page, prop)
    link = ""
    if k == "cast":
        r = suggest.casts(root).get(s["rule"]) or {}
        role = suggest._link_role(r, prop)
        link = (htext.words(r["link"]) if isinstance(r.get("link"), str) else _role_label(root, role) if role else "")
    before = f"“{e(pv.get('value') or pv.get('name') or '')}”"
    names = [_place(c) for c in cands]
    for i, c in enumerate(cands):
        if names.count(names[i]) > 1:                  # two alike: told apart by a short qualifier in the chip
            c = {**c, "_q": LEVEL.get(c.get("level") or "") or c.get("schema") or ""}
        chip, ref = _cell(root, c, None)
        # the chip alone (owner 2026-11-20): no sentence under it; where it was found stays on hover
        rows.append(_line(field, before, chip, "", _radio(i, i == 0) if many else "", " · ".join(x for x in (ref, link) if x)))
    return rows, 0, len(cands) if many else 0


FIELD = {"upstream": "Key", "birthDate": "Born", "deathDate": "Died", "citizenship": "Nationality", "nationality": "Nationality"}   # as the infobox words them


def _shown(page: dict, prop: str, value) -> str:
    """One value as the infobox shows it: a country by name with its flag, a coded value by its standard's name."""
    from hydra import schema
    from hydra.wiki import views
    pdef = (schema.resolve(page["schema"])["props"] if page["schema"] in schema.SCHEMA else {}).get(prop) or {}
    kind = views.STD.kind_of(page["schema"], prop, pdef.get("type"))
    if kind == "country":
        return views.country_html(str(value))
    if kind:
        return e(views.coded(kind, str(value)))
    return e(dates_show(prop, value))


def dates_show(prop: str, value) -> str:
    from hydra import dates
    return dates.show(value, None) if prop.lower().endswith("date") else str(value)


def _compare(page: dict, d: dict, i: int) -> str:
    """One Compare row: the field as the infobox names it, then what Wikidata gives (after what the entry has, if it has any)."""
    from hydra import schema
    prop = d["property"]
    pdef = (schema.resolve(page["schema"])["props"] if page["schema"] in schema.SCHEMA else {}).get(prop) or {}
    name = FIELD.get(prop) or pdef.get("label") or prop
    now = suggest._values(page, prop)
    new = f"<b>{_shown(page, prop, d['code'] if d.get('code') is not None else d['value'])}</b>"
    before = f"{'<br>'.join(_shown(page, prop, v) for v in now)}<span class=cmpa>{icon('arrow', 14)}</span>" if now else ""
    return (f"<div class='cl tk cmp'>{_tick(i)}<div class=cb><span class=f>{e(name)}</span>"
            f"<span class=cv>{before}{new}</span><span class=ref>{e(d.get('reference') or 'Wikidata')}</span></div></div>")


def _probe_rows(root, page: dict, s: dict, got: dict) -> tuple[list[str], int, int]:
    m, eid = got["mapped"], s["rule"]
    rows: list[str] = []
    if eid == "wikidata":
        for i, d in enumerate(m["diff"]):
            rows.append(_compare(page, d, i))
        return rows, len(rows), 0
    if eid == "wikidata-find":
        many = len(m["candidates"]) > 1
        for i, h in enumerate(m["candidates"]):
            q = h["qid"]
            desc = "".join(f"<span class=md>{e(str(x))}</span>" for x in (
                h.get("description"), f"also {', '.join(h['also'])}" if h.get("also") else "") if x)
            rows.append(f"<label class='cl mt'>{_radio(i, i == 0) if many else ''}<span class=mb>"
                        f"<b>{e(str(h.get('label') or q))}</b>{desc}"
                        f"<a class=mq href='https://www.wikidata.org/wiki/{e(q)}' target=_blank rel=noreferrer>{e(q)}</a></span></label>")
        return rows, 0, len(rows) if many else 0
    elif eid == "wikipedia" and m.get("lead"):
        from hydra import articles
        have = next((x for x in articles.load(root, page["body"]) if (x.get("from") or "").startswith(
            f"enwiki:{str(m['title']).replace(' ', '_')}@")), None)
        ref = f"{m['title']} · revision {m['rev']} · {m.get('licence') or 'CC BY-SA 4.0'}"
        rows.append(_line("lead", _q("imported, an earlier revision" if have else "none"),
                          f"<span class=lq>“{e(m['lead'])}”</span>", ref))
    elif eid == "commons" and m.get("file"):
        ref = " · ".join(x for x in (m.get("licence"), _plain(m.get("artist"))) if x)
        thumb = f"<img class=cth src='{e(str(m['download']) + '?width=160', quote=True)}' alt='' loading=lazy>" if m.get("download") else ""
        ref = f"<div class=ref>{e(ref)}</div>" if ref else ""
        rows.append(f"<div class='cl cimg'>{thumb}<div class=cb><span class=f>image</span>"
                    f"<span class=cfile title='{e(str(m['file']), quote=True)}'>{icon('image', 12)}<span>{e(str(m['file']))}</span></span>{ref}</div></div>")
    elif eid == "footnotes":
        ticks = 0
        for i, r in enumerate(m.get("records") or []):
            field = _clip(str(r.get("quote") or r.get("record") or ""), 60)
            ref = next((x for x in r.get("refs") or [] if x.get("url")), None)
            if ref is None:
                rows.append(_line(field, _q("Wikipedia"), _q("no cited reference"), "Wikipedia gives this sentence none"))
                continue
            ticks += 1
            by = " · ".join(x for x in (ref.get("publisher"), ref.get("date")) if x)
            rows.append(_line(field, _q("Wikipedia"), f"<b>{e(_clip(ref.get('title') or ref['url'], 90))}</b>",
                              " · ".join(x for x in (by, ref["url"]) if x), _tick(i)))
        return rows, ticks, 0
    return rows, 0, 0


def _search(raw: dict) -> str:
    """Match's one field: what was searched, to search again for other words."""
    return (f"<form class=sgq><input type=search name=q value='{e(str(raw.get('query') or ''), quote=True)}' "
            f"aria-label='Search Wikidata'><button type=submit class=sgqb aria-label=Search>{icon('search', 14)}</button></form>")


def _place_rows(root, page: dict, s: dict) -> list[str]:
    """The cast of a detected place: the field it goes in (Labels' list for this type), the place, the words around its name,
    and the source that holds them."""
    pv = s["preview"]
    opts = "".join(f"<option value='{e(f['k'])}'>{e(f['label'])}</option>" for f in pv["fields"])
    chip = _chip(pv["name"], icon("place", 12)) + f"<span class=q>{e(LEVEL.get(pv['level'], pv['level']))}</span>"
    src = e(pv["srcTitle"] or pv["src"])
    return [f"<div class=cl><span class=f>Field</span><span class=ch><select name=field data-pick aria-label=Field>{opts}</select></span></div>",
            f"<div class=cl><span class=f>Place</span><span class=ch>{chip}</span></div>",
            f"<div class=cl title='{src}'><span class=f>Quote</span><span class=ch><span class=q>“…{e(_clip(pv['quote'], 160))}…”</span></span>"
            f"<div class=ref>{src}</div></div>"]


def view(root, body: str, sid: str, query: str | None = None) -> dict:
    """The cast for one suggestion. A probe (Enrich) asks its outside source here, once; the answer is kept.
    `query` (Match) searches those words instead."""
    root = Path(root)
    ctx, page = suggest._page(root, body)
    s = next((x for x in suggest.suggestions(root, page["body"], True) if x["id"] == sid), None)
    if s is None:
        raise SystemExit(f"hydra: '{sid}' is not a suggestion for {page['title']}")
    probe = s["kind"] == "probe"
    got = suggest.probe(root, page["body"], s["rule"], query=query) if probe else None
    if s["kind"] == "place":
        rows, ticks, radios = _place_rows(root, page, s), 0, 0
    else:
        rows, ticks, radios = _probe_rows(root, page, s, got) if probe else _cast_rows(root, page, s)
    reason = ""
    try:
        plan = suggest.apply(root, page["body"], sid, {})
    except SystemExit as exc:
        plan = {"tool": None, "note": str(exc).removeprefix("hydra: ")}
    if not rows:
        reason = "The source returned nothing for this entry"
    elif not plan.get("tool"):
        reason = plan.get("note") or NO_OP.get(s["rule"]) or "No operation writes this yet"
    ic = icon(s["icon"], 15)
    find = _search(got["raw"]) if probe and s["rule"] == "wikidata-find" else ""
    pick = "<div class=sgsel><button type=button class=sgall>Select none</button></div>" if ticks > 1 else ""
    return {"html": f"<h3>{ic}{e(s['label'])}</h3>{find}{pick}<div class=sgrows>{''.join(rows)}</div>",
            "apply": {"label": APPLY.get(s["rule"], "Apply"), "enabled": not reason, "reason": reason, "ticks": ticks,
                      "radios": radios}}


# ---- the writes -------------------------------------------------------------------------------------------

def _run(root: Path, tool: str, a: dict):
    try:
        from hydra_mcp import suggestions as ms
    except ImportError:
        raise SystemExit("hydra: hydra-mcp is not installed, so this cannot be written from the page") from None
    return ms._run_tool(root, tool, a)


def apply(root, body: str, sid: str, picks: dict | None = None):
    """Write one suggestion through the tool the engine names. `picks`: {"candidate": n}, {"rows": [tick indexes]}."""
    root = Path(root)
    picks = dict(picks or {})
    ctx, page = suggest._page(root, body)
    s = next((x for x in suggest.suggestions(root, page["body"], True) if x["id"] == sid), None)
    if s is None:
        raise SystemExit(f"hydra: '{sid}' is not a suggestion for {page['title']}")
    if s["rule"] in ("wikidata", "footnotes"):
        picks["rows"] = [i for i in picks.get("rows") or [] if isinstance(i, int)]
        if not picks["rows"]:
            raise SystemExit("hydra: tick at least one to apply")
    plan = suggest.apply(root, page["body"], sid, picks)
    tool, args = plan.get("tool"), dict(plan.get("args") or {})
    if not tool:
        raise SystemExit("hydra: " + (plan.get("note") or NO_OP.get(s["rule"]) or "no operation writes this yet"))
    if any(v is None for k, v in args.items() if k not in ("source", "quote")):
        raise SystemExit(f"hydra: '{sid}' still needs a value: open it again to ask the source")
    if tool == "labels.apply":                 # a detected place: the token Labels would write, cited to the source it was found in
        from hydra import labels
        out = labels.apply(root, [args["body"]], " ".join(args["tokens"]), args["source"], who="suggestion")
        _settle(root)
        return out
    from hydra.universe import review
    review.publish_one(root, page["body"], by="suggestion")      # a key or record it gains must not move the body
    out = suggest.perform(root, page["body"], sid, tool, args,
                          (lambda: suggest.run(root, tool, args)) if tool in suggest.LOCAL else (lambda: _run(root, tool, args)))
    if tool not in suggest.LOCAL:
        if tool == "archetypes.decide":
            from hydra import history
            history.auto(root, f"suggestion {sid} applied on {page['title']}")
    _settle(root)
    return out


def dismiss(root, body: str, sid: str) -> dict:
    out = suggest.dismiss(root, body, sid)
    _settle(root)
    return out


def _settle(root: Path) -> None:
    """After a write: the universe current, and the engine's per-build memory dropped, so the list is read afresh."""
    from hydra.universe import build as ubuild
    if not ubuild.pages_current(root):
        ubuild.build(root)
    suggest._CACHE.clear()
