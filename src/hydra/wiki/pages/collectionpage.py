"""collectionpage.py — the Collections page: one card per collection, where the data meets how it is shown.
`model(wiki, L)` gathers each card's facts (pure: nothing is drawn); `render(wiki, L)` makes the markup.
A fact a collection lacks is left out of its card."""
from __future__ import annotations

import json
import re
from collections import Counter
from html import escape as e

from hydra.agents import tasks
from hydra.records import collectionops as ops, scope as hscope
from hydra.archive import collmeta, layout
from hydra.wiki.views import pagectx, viewcheck as vc, geomap, viewside
from hydra.wiki.pages import sourcebrowser
from hydra.wiki.look import icons, assets

LENS = {"org": ("network", "Org chart"), "links": ("git-fork", "Links"), "radial": ("target", "Radial"),
        "map": ("map-pin", "Atlas"), "timeline": ("calendar", "Timeline"),
        "graph": ("circle-dot", "Graph")}
THUMBS = 4
ENTRIES = 12                                      # entries listed per type when a collection is unrolled
ICONS = ("folder", "folders", "book", "books", "building", "building-bank", "building-skyscraper", "users", "user", "crown", "flag",
         "map-pin", "world", "coin", "currency-dollar", "briefcase", "home", "ship", "plane", "car", "rocket", "gavel", "scale",
         "shield", "sword", "flame", "leaf", "tree", "mountain", "sun", "moon", "star", "heart", "key", "lock", "bulb", "flask",
         "microscope", "camera", "music", "palette", "trophy", "ball-football", "diamond", "gem", "wallet", "chart-bar",
         "clock", "calendar", "archive", "tag", "bookmark", "link", "mail", "phone", "news", "photo", "video")   # the picker's first grid
VIEWS = ("org", "graph", "radial", "map", "timeline")
VIEW_NAMES = {"org": "Org Chart", "graph": "Graph", "radial": "Radial", "map": "Atlas", "timeline": "Timeline"}


def _one_graph(rows: list[dict]) -> list[dict]:
    """The Radial and the Directed graph are one Graph row: the better of the two states (ready, gaps, off), the address of
    the one that is on (both addresses keep working; saved settings are untouched)."""
    by = {r["id"]: r for r in rows}
    if "radial" not in by or "graph" not in by:
        return rows
    rank = {"ready": 0, "gaps": 1, "off": 2}
    best = min((by["graph"], by["radial"]), key=lambda r: rank[r["state"]])
    return [({**best, "id": "graph", "label": "Graph", "icon": by["graph"]["icon"]} if r["id"] == "graph" else r)
            for r in rows if r["id"] != "radial"]


def _lens_checks(wiki, bodies, enabled) -> dict:
    """{lens: [what it lacks]} for each lens the collection is prepared for, by viewcheck's own checks."""
    pages = [wiki.pages[b] for b in bodies if b in wiki.pages]
    keys = {p["body"] for p in pages}
    checks = {"org": lambda: vc._check_org(wiki.root, wiki, pages, keys),
              "links": lambda: vc._check_links(wiki, pages, keys),
              "radial": lambda: vc._check_radial(wiki, pages, keys),
              "map": lambda: vc._check_map(wiki.root, wiki, pages, keys),
              "timeline": lambda: vc._check_timeline(wiki, pages)}
    out = {}
    for v in enabled:
        if v not in checks:
            continue
        try:
            found = checks[v]()
        except Exception:                      # a check that cannot run says nothing rather than breaking the page
            continue
        out[v] = [f["what"] for f in found if f and f["level"] in ("error", "warning")]
    return out


def _tasks(wiki) -> dict:
    """{collection: [{workflow, status, by, closed}]} from `.hydra/tasks`."""
    out: dict = {}
    try:
        rows = tasks.list_tasks(wiki.root)
    except Exception:
        return out
    for r in rows:
        if not r.get("collection"):
            continue
        closed, signed = "", ""
        if r["status"] in ("done", "blocked"):
            try:
                got = tasks.parse_task(tasks.task_path(wiki.root, r["id"]).read_text(encoding="utf-8"))
            except Exception:
                got = {"meta": {}, "log": []}
            log, meta = got.get("log") or [], got.get("meta") or {}
            signed = str(meta.get("closed_by") or "")              # recorded at close since 2026-11-18
            closed = str(meta.get("closed_at") or "")[:10]
            for line in reversed(log if not closed else ()):
                m = re.match(r"-\s*(\S+)\s+close \(", line)
                if m:
                    closed = m.group(1)[:10]
                    break
        out.setdefault(r["collection"], []).append({"workflow": r.get("workflow") or "", "status": r["status"],
                                                    "by": r.get("holder") or "", "signed": signed, "closed": closed,
                                                    "title": r["title"]})
    return out


def self_handles(view_specs: dict, c: str) -> list[dict]:
    """One handle per spec of each enabled view: {view, label, href}. The label is the spec's title, else the view's name."""
    out = []
    for v, specs in view_specs.items():
        if v not in collmeta.ROUTES or v not in LENS:
            continue
        for s in specs:
            out.append({"view": v, "label": str(s.get("title") or LENS[v][1]), "href": collmeta.view_url(v, c, s)})
    return out


def _handles(wiki, handles) -> str:
    chips = "".join(f"<a class='col-handle' href='{e(h['href'], quote=True)}' title='{e(h['label'], quote=True)}' "
                    f"aria-label='{e(h['label'], quote=True)}'>{icons.svg(wiki.root, LENS[h['view']][0], 15)}</a>"
                    for h in handles)
    return f"<span class=col-handles>{chips}</span>" if chips else ""


def groups_model(wiki, L, cards) -> list[dict]:
    """The `collection_groups` of hydra.yaml as cards: title, member collections, and a handle for each view any member is prepared for."""
    by_raw = {c["raw"]: c for c in cards}
    try:
        meta = ops._manifest(wiki.root)
    except Exception:
        meta = {}
    out = []
    for key, g in collmeta.groups(meta).items():
        members = [by_raw[c] for c in g["collections"] if c in by_raw]
        on = {h["view"] for m in members for h in m["handles"]}              # a view any member is prepared for
        handles = self_handles({v: [{}] for v in LENS if v in on}, key)
        out.append({"key": key, "title": g["title"], "handles": handles,
                    "members": [{"title": m["title"], "href": m["href"]} for m in members]})
    return out


def model(wiki, L) -> list[dict]:
    covered = {e["id"]: e["coverage"] for e in wiki.source_catalog["entries"]}
    try:
        overview = ops.collections_overview(wiki.root)
        configured = {c["collection"]: c["views"] for c in overview}
        handles = {c["collection"]: c["view_specs"] for c in overview}
    except Exception:
        configured, handles = {}, {}
    worked = _tasks(wiki)
    try:
        grouped = {c: {"key": g, "title": d["title"], "description": d.get("description", "")} for g, d in collmeta.groups(ops._manifest(wiki.root)).items()
                   for c in d["collections"]}
    except Exception:
        grouped = {}
    try:
        sconf = hscope.load(wiki.root)
        seeds = set((sconf.get("seeds") or {}).get("collections") or ()) if hscope.active(sconf) else None
    except Exception:
        seeds = None
    out = []
    for (kind, key), bodies in wiki.cats.items():
        if kind != "collection":
            continue
        raw = key.partition("/")[2] or key
        generated = raw.startswith(layout.SOURCE_COLLECTION)
        if generated:                                  # a source's own collection belongs to Sources
            continue
        bodies = [b for b in sorted(bodies) if b in wiki.pages and not sourcebrowser.is_record(wiki.pages[b])]   # entities, not source records
        if not bodies:
            continue
        name = raw
        kinds = Counter(wiki.pages[b]["schema"] for b in bodies)
        types = [{"schema": s, "label": wiki.type_label(s, plural=n != 1), "n": n, "icon": icons.token(s) or icons.PLACEHOLDER}
                 for s, n in sorted(kinds.items(), key=lambda kv: (-kv[1], wiki.type_label(kv[0], plural=kv[1] != 1).casefold(), kv[0]))]
        item = {"key": key, "name": name, "generated": generated, "n": len(bodies), "href": L.cat(kind, key), "types": types,
                "title": collmeta.collection_title(wiki.root, raw), "raw": raw,
                "handles": self_handles(handles.get(raw) or {}, raw), "archetypes": [], "atlas": None, "lenses": [], "tasks": worked.get(raw, []), "media": {"n": 0, "thumbs": []},
                "coverage": None, "icon": collmeta.collection_icon(wiki.root, raw)}
        if not generated:
            arch = viewside.archetypes(wiki, bodies)
            count = Counter(f[0] for fit in arch["fit"].values() for f in fit)
            item["archetypes"] = [{"id": a, "label": d["l"], "icon": d["i"], "colour": d["c"], "n": count[a]}
                                  for a, d in arch["defs"].items() if count[a]]
            if L.map():
                placed = sum(1 for b in bodies if geomap.placed(wiki, b))
                if placed:
                    item["atlas"] = {"n": placed, "href": L.map()}
            enabled = [v for v, on in (configured.get(raw) or {}).items() if on]
            checks = _lens_checks(wiki, bodies, enabled)
            item["lenses"] = [{"id": v, "icon": LENS[v][0], "label": LENS[v][1], "lacks": checks.get(v, [])}
                              for v in enabled if v in checks]
            faces = [(b, pagectx.images(wiki.pages[b])) for b in bodies]
            faces = [(b, im) for b, im in faces if any(m["kind"] in ("portrait", "logo") for m in im)]
            item["media"] = {"n": len(faces), "thumbs": [{"title": wiki.title(b), "src": L.asset(im[0]["path"])}
                                                          for b, im in faces[:THUMBS]]}
        cover = Counter(covered.get(b) for b in bodies)            # the Sources page's own reading of each entity
        item["coverage"] = {k: cover[k] for k in ("wiki", "wikidata", "other") if cover[k]} or None
        item["group"] = grouped.get(raw)
        item["scope"] = "in scope" if seeds is None or raw in seeds else "background"
        item["portraits"] = item["media"]["n"]
        by_type: dict = {}
        for b in sorted(bodies, key=lambda b: (wiki.title(b).casefold(), b)):
            by_type.setdefault(wiki.type_label(wiki.pages[b]["schema"], plural=True), []).append(b)
        item["entries"] = [{"label": t, "n": len(bs), "items": [{"b": b, "t": wiki.title(b), "href": L.page(b)} for b in bs[:ENTRIES]]}
                           for t, bs in sorted(by_type.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))]
        enabled = {v for v, on in (configured.get(raw) or {}).items() if on}
        lacks = {l["id"]: len(l["lacks"]) for l in item["lenses"]}
        first = {h["view"]: h["href"] for h in reversed(item["handles"])}
        item["views"] = [{"id": v, "label": VIEW_NAMES[v], "icon": LENS[v][0],
                          "state": "off" if v not in enabled else "gaps" if lacks.get(v) else "ready", "lacks": lacks.get(v, 0),
                          "href": first.get(v) or collmeta.view_url(v, raw)} for v in VIEWS]
        item["views"] = _one_graph(item["views"])
        out.append(item)
    out.sort(key=lambda c: (c["generated"], -c["n"], c["name"].casefold()))
    return out


def _tag(wiki, token, label, extra="", cls="srcs-tag", href=None, tip=""):
    inner = f"{icons.svg(wiki.root, token, 13)}{f'<span>{e(label)}</span>' if label else ''}{extra}"
    t = f" title='{e(tip, quote=True)}'" if tip else ""
    return f"<a class='{cls}' href='{e(href, quote=True)}'{t}>{inner}</a>" if href else f"<span class='{cls}'{t}>{inner}</span>"


def _plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


TINTS = ("--c1", "--c2", "--c3", "--c4", "--c5")      # the composition's colours, theme tokens (wiki.css, Collections)


def _bar(c, cls) -> str:
    tot = sum(t["n"] for t in c["types"]) or 1
    return (f"<span class={cls} aria-hidden=true>" + "".join(
        f"<i style='width:{t['n'] / tot * 100:.2f}%;background:var({TINTS[min(i, len(TINTS) - 1)]})' title='{e(t['label'], quote=True)} {t['n']:,}'></i>"
        for i, t in enumerate(c["types"])) + "</span>")


def _view_icons(wiki, c) -> str:
    out = []
    for v in c["views"]:
        tip = v["label"] + " of this collection"
        dot = "" if v["state"] == "off" else f"<b class={'gap' if v['state'] == 'gaps' else 'ok'}></b>"
        inner = f"{icons.svg(wiki.root, v['icon'], 15)}{dot}"
        out.append(f"<a class='cl-v {v['state']}' href='{e(v['href'], quote=True)}' title='{e(tip, quote=True)}' aria-label='{e(tip, quote=True)}'>{inner}</a>"
                   if v["state"] != "off" else f"<span class='cl-v off' title='{e(tip, quote=True)}'>{inner}</span>")
    return f"<span class=cl-vh>{''.join(out)}</span>"


def _meter(label, n, of, href=None, note=None) -> str:
    pct = 0 if not of else min(100, n / of * 100)
    end = f"<a href='{e(href, quote=True)}'>{e(note)}</a>" if href and note else f"<span class=n>{e(note) if note else f'{n:,} / {of:,}'}</span>"
    return f"<div class=cl-meter><span>{e(label)}</span><span class=bar><i style='width:{pct:.1f}%'></i></span>{end}</div>"


SRC_CHIPS = (("wiki", "wiki-w", "", "Wikipedia", "/sources#s=wikipedia"),
             ("wikidata", "tabler-database", "Wikidata", "Wikidata", "/sources#s=wikidata"),
             ("other", "globe", "Other", "Other sources", "/sources"))


def _chips(wiki, cv, live) -> str:
    """The Sources page's chips for a collection's entities: resting on Wikipedia alone, Wikidata alone, other sources."""
    return "".join(_tag(wiki, ic, label, f"<b>{cv[k]:,}</b>", "srcs-tag col-type", href if live else None, f"{tip}: {cv[k]:,}")
                   for k, ic, label, tip, href in SRC_CHIPS if cv.get(k))


def _unroll(wiki, c, live) -> str:
    tot = sum(t["n"] for t in c["types"])
    legend = "".join(f"<span style='--c:var({TINTS[min(i, len(TINTS) - 1)]})'>{e(t['label'])} <small>{t['n']:,}</small></span>"
                     for i, t in enumerate(c["types"]))
    parts = [f"<div class=full><div class=cl-lbl>{tot:,} {'entity' if tot == 1 else 'entities'}</div>{_bar(c, 'cl-comp')}<div class=cl-legend>{legend}</div></div>"]
    if c["archetypes"]:
        tags = "".join(f"<span>{icons.svg(wiki.root, a['icon'], 12) if a['icon'] else ''}{e(a['label'])}<small>{a['n']:,}</small></span>"
                       for a in sorted(c["archetypes"], key=lambda a: (-a["n"], a["label"].casefold(), a["id"])))
        parts.append(f"<div class=full><div class=cl-lbl>Tags</div><div class=cl-tags>{tags}</div></div>")
    ents = "".join(f"<details class=ent-g><summary><span class=ent-car>▸</span>{e(g['label'])}</summary>" + "".join(f"<a href='{e(x['href'], quote=True)}' data-b='{e(x['b'], quote=True)}'>{e(x['t'])}</a>" for x in g["items"])
                   + (f"<a class=more href='{e(c['href'], quote=True)}'>+ {g['n'] - len(g['items']):,} more</a>" if g["n"] > len(g["items"]) else "")
                   + "</details>" for g in c["entries"])
    parts.append(f"<div class=full><div class=cl-lbl>Entities</div><div class=cl-ents>{ents}</div></div>")
    if c["coverage"]:
        parts.append(f"<div class=full><div class=cl-lbl>Sources</div><div class=srcs-tags>{_chips(wiki, c['coverage'], live)}</div></div>")
    if c["tasks"]:
        said = []
        for t in c["tasks"]:
            line = t["workflow"] or "task"
            if t["by"] and t["status"] not in ("done", "blocked"):
                line += f" by {t['by']}"
            if t["status"] == "done":
                line += (f", signed off by {t['signed']}" if t.get("signed") else ", closed") + (f" {t['closed']}" if t["closed"] else "")
            elif t["status"] in ("blocked", "open"):
                line += f", {t['status']}"
            said.append(line)
        parts.append(f"<div class=full><div class=cl-lbl>Tasks</div><span class=srcs-meta>{e(' · '.join(dict.fromkeys(said)))}</span></div>")
    return f"<div class=cl-unroll hidden>{''.join(parts)}</div>"


def _icon(wiki, name, size=18) -> str:
    return icons.svg(wiki.root, name, size) or icons.svg(wiki.root, "folder", size)


def _glyph(wiki, c, live) -> str:
    """The collection's icon, at the front of its row; a button that opens the picker when the wiki is live."""
    svg = _icon(wiki, c["icon"])
    return (f"<button type=button class=cl-ico aria-label='Icon' aria-haspopup=dialog>{svg}</button>" if live and not c["generated"]
            else f"<span class=cl-ico aria-hidden=true>{svg}</span>")


def _item(wiki, c, live) -> str:
    title = c["title"] if c["title"] != c["raw"] else c["name"]
    return (f"<div class=cl-item data-c='{e(c['raw'], quote=True)}'><div class=cl-line role=button tabindex=0 aria-expanded=false>"
            f"<span class=car aria-hidden=true>▸</span><span class=t>{_glyph(wiki, c, live)}{e(title)}</span><span class=cl-n>{c['n']:,}</span>{_bar(c, 'cl-mini')}"
            f"{_view_icons(wiki, c)}</div>{_unroll(wiki, c, live)}</div>")


def render(wiki, L) -> str:
    cards = model(wiki, L)
    if not cards:
        return "<h1>Collections</h1>"
    sections: dict = {}
    for c in cards:
        head = "Source documents" if c["generated"] else (c["group"] or {}).get("title") or "Collections"
        sections.setdefault(head, []).append(c)
    order = sorted(sections, key=lambda h: (h == "Source documents", h == "Collections", h.casefold()))
    live = not L.static and getattr(wiki, "writable", False)
    desc = {(c["group"] or {}).get("title"): (c["group"] or {}).get("description") for c in cards if c["group"]}   # a Complex Collection's own text
    lst = "".join(f"<section class=cl-group><h3>{e(h)}</h3>" + (f"<p class=cl-desc>{e(desc[h])}</p>" if desc.get(h) else "")
                  + f"{''.join(_item(wiki, c, live) for c in sections[h])}</section>" for h in order)
    data = {"live": live, "groups": [{"key": g["key"], "title": g["title"]} for g in groups_model(wiki, L, cards)],
            "cs": [{"raw": c["raw"], "title": c["title"] if c["title"] != c["raw"] else "", "key": c["raw"], "n": c["n"], "href": c["href"],
                    "generated": c["generated"], "group": (c["group"] or {}).get("key") or "", "scope": c["scope"],
                    "views": [{k: v[k] for k in ("id", "label", "state", "lacks", "href")} for v in c["views"]]} for c in cards],
            "pick": {"set": [[n, g] for n, g in ((f"tabler:{x}", icons.svg(wiki.root, f"tabler:{x}", 20)) for x in ICONS) if g],
                           "current": {c["raw"]: c["icon"] for c in cards}},
            "icons": {**{v: icons.svg(wiki.root, LENS[v][0], 15) for v in VIEWS},
                      **{k: icons.svg(wiki.root, k, 16) for k in ("book-open", "merge", "target", "check", "globe", "circle-dashed")}}}
    rail = viewside.nodes(wiki, [x["b"] for c in cards for g in c["entries"] for x in g["items"]])
    data.update(rail)
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return (f"<h1>Collections</h1><div class='cl-wrap vwrap'><div class='panel cl-list' data-act-stage>{lst}"
            + ("<button type=button class=cl-new id=cl-new>＋ New collection</button>" if live else "")
            + "</div>" + viewside.html(page=True) + "</div>"
            + viewside.script(wiki, L, list(rail["nodes"]), "collections")
            + f"<script type=application/json id=cl-data>{blob}</script>{assets.tag('collections.js')}")
