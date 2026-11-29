"""site.py — a small Wikipedia-shaped reader over `universe/.parsed/`.

    serve   a local preview (stdlib http.server), searching server side
    site    static HTML (`export.site`): one file per H, plus a search page that reads search.json

It reads only the build's output, never a member or the H-table, so it shows
exactly what the last build decided and the same on a folder or a `.hydra`.

    URL           /e/<body>        never changes with state or flags; a full H
                                   (`/e/H-d4-...`) answers 301 to its body
    redirect      flag 8           301 to the H it was merged into
    tombstone     flag 1           410: the H is kept, its records are gone
    banners       flags 4, 2       needs re-review; sources disagree
                  no sources       the page's records cite no document and no link
                  facts            the archive build's facts.* findings on its records
    name page     /n/<name>        every page with one title ("may refer to"); search goes there
    year page     /y/<year>        births, deaths, offices taken and left; /years lists them
"""
from __future__ import annotations

import base64
import datetime
import gzip
import hashlib
import html
import io
import json
import os
import re
import threading
import time
import urllib.parse
from collections import Counter, defaultdict
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hydra import media
from hydra.agents import tasks as _tasks
from hydra.machine import chatconf, secrets, chatstore, packages, packages as pk
from hydra.build import gencache
from hydra.schema import loader as hschema
from hydra.archive import layout, writelock
from hydra.archive.history import store as history, read, saves as history_saves
from hydra.records import entities
from hydra.wiki import readers
from hydra.wiki.configgate import CONFIG_GATE
from hydra.wiki.frame import Frame
from hydra.wiki.views.entitypage import EntityPages
from hydra.wiki.model import WikiModel
from hydra.wiki.views import deals, geomap, idents, methods as views, pagectx, visuals  # noqa: F401  (deals, idents, visuals add sections and rows)
from hydra.wiki.pages import favorites, landing, sourcebrowser, tasksview, uiprefs
from hydra.wiki.look import assets, bookmark, flags, icons, themes
from hydra.geo import atlas, layers as glayers, register
from hydra.archive.safepath import safe_join
from hydra.wiki.links import Links, _slug
from hydra.wiki.views import articleview, org, orgchart, radial, viewurl
from hydra.geo import worker as gworker
from hydra.enrich import labels
from hydra.records import articles
from hydra.wiki.labels import suggestview as sv
from hydra.wiki.pages import actdata, archiveconf, archiveconf as ac, chatreply, collectionact, doctrace, documentspage, domainspage, facets, geocaching, landing as ld, libraryconf, notifications, sourcespage, wikipull
from hydra.wiki.look import bazaar, symbology


e = html.escape


def _prop(p, name: str) -> str:
    """The first value an entry's infobox holds for a property ("" when it has none)."""
    for row in p.get("infobox") or ():
        if row.get("prop") == name and row.get("values"):
            return str(row["values"][0].get("value") or "")
    return ""


def _source_line(p) -> str:
    """What tells one kept document from another in a list: who published it, and when it was retrieved."""
    got = _prop(p, "retrievedAt")
    try:
        got = f"retrieved {datetime.date.fromisoformat(got[:10]).strftime('%d %b %Y').lstrip('0')}"
    except ValueError:
        got = f"retrieved {got}" if got else ""
    return " · ".join(x for x in (_prop(p, "publisher"), got) if x)


class Wiki(WikiModel, Frame, EntityPages):
    def render_change(self, L: Links, sid: str) -> str:
        """One change, to review: what it did, and every record it added, corrected or removed, linked."""
        try:
            d = read.describe(self.root, history.resolve(self.root, sid))
        except SystemExit:
            return self.frame(L, "No such change", "<h1>No such change</h1>")
        title = d["message"] or d["headline"]
        out = [f"<h1>{e(title)}</h1>", f"<p class=meta>{e(d['time'][:16].replace('T', ' '))} UTC"
               + (f" · {e(d['author'])}" if d["author"] else "") + f" · change <code>{e(d['sid'][:12])}</code>"
               + (f" · {d['squashed']} steps combined" if d.get("squashed") else "") + "</p>"]
        if d["message"]:
            out.append(f"<p>{e(d['headline'])}.</p>")
        if d.get("description"):
            out.append(f"<p>{e(d['description'])}</p>")

        hschema.ensure()
        parent = (history.snap(self.root, d["sid"])["parents"] or [None])[0]

        def end(v):                              # a link value (an id, or a name one page has): that page, else the text
            named = self.names.get(self.name_key(v)) or []
            b = self.body_of_record(v) or (named[0] if len(named) == 1 else None)
            return self.a(L, b) if b else e(v)

        def say(rid, rec):
            """An entity record: its page. A relationship: "Ownership: owner → asset", both ends linked."""
            b = self.body_of_record(rid)
            s = (rec or {}).get("schema", "")
            edge = (hschema.SCHEMA.get(s) or {}).get("edge")
            if edge and rec:
                p = rec.get("properties") or {}
                src, tgt = (", ".join(end(v) for v in p.get(k) or []) or "?" for k in (edge["source"], edge["target"]))
                word = (p.get("relationship") or p.get("role") or [""])[0]
                return (f"<span class=meta>{e(hschema.SCHEMA[s].get('label') or s)}:</span> {src} → {tgt}"
                        + (f" <span class=meta>({e(word)})</span>" if word else ""))
            if b:
                return f"{self.a(L, b)} <span class=meta>{e(self.type_label(self.pages[b]['schema']) if b in self.pages else s)}</span>"
            name = ((rec or {}).get("properties") or {}).get("name") or [rid]
            return f"{e(name[0])} <span class=meta>{e(s)}, no page</span>"

        def items(ids, recs):
            rows = sorted(ids, key=lambda r: (bool((hschema.SCHEMA.get((recs.get(r) or {}).get("schema", "")) or {}).get("edge")), r))
            return "<ul class=changes>" + "".join(f"<li>{say(r, recs.get(r))}</li>" for r in rows[:400]) + "</ul>" + \
                (f"<p class=meta>and {len(ids) - 400} more.</p>" if len(ids) > 400 else "")
        for c in d["collections"]:
            now, before = read.records_at(self.root, d["sid"], c["path"]), read.records_at(self.root, parent, c["path"])
            out.append(f"<h2>{e(c['name'])}</h2>")
            for key, label, recs in (("added", "Added", now), ("changed", "Corrected", now), ("removed", "Removed", before)):
                if c[key]:
                    out.append(f"<h3>{label} <span class=meta>({len(c[key])})</span></h3>" + items(c[key], recs))
        if d["published"]:
            out.append(f"<h2>Ids made permanent <span class=meta>({len(d['published'])})</span></h2><ul class=cols>"
                       + "".join(f"<li>{self.a(L, b) if b in self.pages else e(b)}</li>" for b in d["published"][:300]) + "</ul>")
        if d["decisions"]:
            out.append(f"<h2>Review decisions <span class=meta>({len(d['decisions'])})</span></h2><ul class=cols>"
                       + "".join(f"<li><code>{e(str(k))}</code></li>" for k in d["decisions"][:300]) + "</ul>")
        if d["settings"]:
            out.append("<h2>Settings changed</h2><p>" + ", ".join(f"<code>{e(s)}</code>" for s in d["settings"]) + "</p>")
        out.append(f"<p class=meta><a href='{L.changes()}'>All history</a></p>")
        return self.frame(L, title, "".join(out))

    def render_collections(self, L: Links) -> str:
        """The archive by collection: what each holds and how well it is sourced."""
        from hydra.wiki.pages import collectionpage  # lazy: cycle
        return self.frame(L, "Collections", collectionpage.render(self, L))

    def render_domains(self, L: Links) -> str:
        """The entries by facets: status, role, house, organisation, born in, country, evidence (domainspage.py)."""
        return self.frame(L, "Rolodex", domainspage.render(self, L))

    def render_sources(self, L: Links) -> str:
        """The sources by outlet, a rail of their kinds and the two gaps, a side panel (sourcespage.py)."""
        return self.frame(L, "Sources", sourcespage.render(self, L))

    def render_documents(self, L: Links) -> str:
        """The kept sources by kind, and the one picked as a workbench (documentspage.py)."""
        return self.frame(L, "Documents", documentspage.render(self, L))

    def palette_picker(self) -> str:
        """Every theme as a small card with its colours; the reader's pick is kept in their browser."""
        rows = themes.listing(self.root)
        kind = {"builtin": "Hydra", "file": "Theme file", "vscode": "VS Code"}

        def card(r):
            pv = ";".join(f"--{m}-{k}:{e(v)}" for m in "ld" for k, v in r["pv"].items() if v)           # B134: the card shows its own mode, whatever the page's
            sw = (f"<span class=pv style='{pv}'><span class=pv-bar><span class=pv-logo></span><i></i><i></i></span>"
                  "<span class=pv-body><span class=pv-rail><span class='bm pv-bm'><i></i><i></i></span><i></i><i></i></span>"
                  "<span class=pv-main><i></i><i></i><i></i></span></span></span>")
            sub = kind[r["kind"]] + (" · " + r["from"] if r["from"] else "") + (" · " + r["mode"] if r["mode"] else "")
            return (f"<button type=button class=pal data-theme='{e(r['name'])}' data-mode='{e(r['mode'])}' aria-pressed=false>"
                    f"{sw}<b>{e(r['label'])}</b><small>{e(sub)}</small></button>")
        groups = {}
        for r in rows:
            groups.setdefault(r["kind"], []).append(r)
        cards = [card(r) for r in groups.get("builtin", []) + groups.get("file", []) + groups.get("vscode", [])]      # B128: one grid for every theme
        grid = f"<div class=pals>{''.join(cards)}</div>"
        if len(cards) > 12:                                   # a long grid folds under one disclosure (remembered, palette.js)
            grid = f"<details class=pal-more data-k=all open><summary>Themes <small>{len(cards)}</small></summary>{grid}</details>"
        return f"<div class=palette>{grid}</div>{assets.tag('palette.js')}"

    def render_settings(self, L: Links) -> str:
        """Settings: what a reader can set for this browser, and what the archive's own wiki.yaml holds."""
        seg = lambda key, attr, default, options, clear="": (
            f"<div class=seg data-key='{key}' data-attr='{attr}' data-default='{default}'{' data-clear=1' if clear else ''} role=group>"
            + "".join(f"<button type=button data-v='{v}' aria-pressed=false>{e(lab)}</button>" for v, lab in options) + "</div>")
        row = lambda name, note, ctl, wide=False: (f"<div class='setting{' wide' if wide else ''}'><div class=lbl><b>{e(name)}</b><span class=meta>{e(note)}</span></div>{ctl}</div>")
        mine = "".join([
            row("Palette", "Hydra's themes, a theme file, or an installed VS Code theme.", self.palette_picker(), wide=True),
            row("Flags", "How a country's flag is drawn beside its name.",
                seg("hydra-flag", "data-flag", flags.SETTING, [("circle", "Circle"), ("rect", "Rectangle"), ("square", "Square"), ("none", "None")])),
            row("Atlas features", "How the Features list beside the Atlas, Org Chart and Radial is drawn.",
                seg("hydra-feat-as", "data-feat", "list", [("list", "List"), ("cards", "Cards")])),
            row("Side column", "Whether the column beside those views starts open or folded.",
                seg("hydra-side-shut", "data-side", "", [("", "Open"), ("1", "Folded")])),
            row("Scroll line", "The bar line shows how far a page is scrolled; Canvas also takes the box off long lists.",
                seg("hydra-scrollline", "data-scrollline", "", [("", "Off"), ("panel", "Panel"), ("on", "Canvas")], clear="1")),
            row("Bar line", "A line along the foot of the window bar, plain or glowing.",
                seg("hydra-barline", "data-barline", "", [("", "Off"), ("line", "Line"), ("glow", "Glow")], clear="1")),
            row("Menu", "The main menu: the left column, or icons at the top.",
                seg("hydra-menu", "data-menu", "", [("", "Side"), ("top", "Top")], clear="1")),
            row("Bar", "Where the window bar stands: the top, the bottom, or a desktop taskbar.",
                seg("hydra-bar", "data-bar", "", [("", "Top"), ("bottom", "Bottom"), ("desktop", "Desktop")], clear="1")),   # B113
            row("Menu text", "The main menu's entries as words, or as icons.",
                seg("hydra-rail-all", "", "", [("", "Text"), ("icons", "Icons")], clear="1")),
            row("Minirail", "Where the action button and its rail sit.",
                seg("hydra-minirail", "", "", [("", "Floating"), ("embedded", "Top bar")], clear="1")),
            row("Actions", "", f"<div class=mri data-mri></div>{assets.sheet('minirailset.css')}{assets.tag('minirailset.js')}"),   # B69: the pill's items, on or off, in order
            row("Suggestions", "The strip under an entry's infobox that offers casts, probes and links.",
                seg("hydra-suggestions", "data-suggestions", "1", [("1", "Shown"), ("0", "Hidden")])),
            row("Editor view", "Show the notes and tools for people who keep the archive.",
                seg("hydra-review", "data-review", "0", [("0", "Off"), ("1", "On")])),
        ])
        docs = "".join([
            row("Original link", "", seg("hydra-doc-link", "data-doc-link", "1", [("1", "Show"), ("0", "Hide")])),
            row("Button highlights", "", seg("hydra-doc-hl", "data-doc-hl", "1", [("1", "On"), ("0", "Off")])),
        ])
        showhide = lambda key, attr: seg(key, attr, "show", [("show", "Show"), ("hide", "Hide")])
        content = "".join([                                   # B98: what a reader leaves out of the wiki: every outside link, Wikipedia, Wikidata's enrichments
            row("Hyperlinks", "", showhide("hydra-links", "data-links")),
            row("Wikipedia", "", showhide("hydra-wikipedia", "data-wikipedia")),
            row("Enrichments", "", showhide("hydra-wikidata", "data-wikidata")),
        ])
        js = ("<script>(function(){function apply(attr,v){var r=document.documentElement;if(!attr)return;"
              "if(attr==='data-review'?v!=='1':(attr==='data-menu'&&!v)||(attr==='data-bar'&&!v)||(attr==='data-scrollline'&&!v)||(attr==='data-barline'&&!v))r.removeAttribute(attr);else r.setAttribute(attr,v)}"
              "[].forEach.call(document.querySelectorAll('.seg[data-key]'),function(g){var key=g.dataset.key,attr=g.dataset.attr,def=g.dataset.default;"
              "function cur(){if(key==='hydra-rail-all')return window.hydraRailAll&&hydraRailAll()?'icons':'';var v=null;try{v=hydraPrefs.get(key)}catch(e){}return v===null?def:v}"
              "function mark(){var c=cur();"
              "[].forEach.call(g.querySelectorAll('button'),function(b){b.setAttribute('aria-pressed',String(b.dataset.v===c))})}"
              "g.addEventListener('click',function(ev){var b=ev.target.closest('button');if(!b)return;var v=b.dataset.v;"
              "if(key==='hydra-rail-all')hydraRailAll(v==='icons');else try{if(g.dataset.clear&&!v)hydraPrefs.remove(key);else hydraPrefs.set(key,v)}catch(x){}"
              "apply(attr,v);mark();if(key==='hydra-minirail'&&window.HydraMini)HydraMini.mode();if(key==='hydra-flag'&&window.hydraFlags)hydraFlags();if(key==='hydra-menu'&&window.hydraMenuTop)hydraMenuTop();if(key==='hydra-bar')setTimeout(function(){location.reload()},400)});mark()})})();</script>")
        keyed: dict = {}                                  # one row per key: the three Claude models share one
        for m in chatconf.models():
            if m["key"]:
                keyed.setdefault(m["key"], {"anthropic": "Anthropic", "google": "Google", "openai": "OpenAI"}.get(m.get("provider"), m["label"]))
        conn = "".join(
            f"<div class=setting><div class=lbl><b>{e(label)}</b><span class=meta>{e(key)}</span></div>"
            f"<form class=conn data-name='{e(key)}'><output>{'Set' if secrets.has(key) else 'Not set'}</output>"
            f"<input type=password name=value autocomplete=off aria-label='Key for {e(label)}'>"
            "<button type=submit>Set</button><button type=button class=rm>Remove</button></form></div>"
            for key, label in keyed.items())
        cjs = ("<script>(function(){[].forEach.call(document.querySelectorAll('form.conn'),function(f){var out=f.querySelector('output');"
               "function send(b){return fetch('/settings/key',{method:'POST',headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},body:JSON.stringify(b)})"
               ".then(function(r){return r.ok?r.json():null}).catch(function(){return null})}"
               "function show(j){if(j)out.textContent=j.present?'Set':'Not set'}"
               "f.addEventListener('submit',function(ev){ev.preventDefault();var i=f.elements.value;if(!i.value)return;"
               "send({name:f.dataset.name,value:i.value}).then(function(j){i.value='';show(j)})});"
               "f.querySelector('.rm').addEventListener('click',function(){send({name:f.dataset.name,remove:true}).then(show)})})})();</script>")
        body = ("<h1>Settings</h1><div class=settings>"      # B84: two columns when the page is wide (wiki.css)
                + "<section class='panel mine'><h2>This browser</h2>" + mine + "</section>"
                + "<section class=panel><h2>Documents</h2>" + docs + "</section>"
                + "<section class='panel content'><h2>Content</h2>" + content + "</section>" + js
                + (f"<section class='panel conns'><h2>Connections</h2>{conn}{libraryconf.rows()}</section>{cjs}{libraryconf.SCRIPT}" if conn or libraryconf.lib else "")   # B137: Zotero and Calibre rows
                + geocaching.section() + "</div>")
        return self.frame(L, "Settings", body)

    def render_archive_settings(self, L: Links) -> str:
        """D15: /settings/archive, the Archive page: what belongs to the archive and is versioned; the image slots draw the rail head and the front header."""
        d = archiveconf.read(self.root)
        ic = lambda n, z=16: icons.svg(self.root, n, z)

        def field(name, label, val, ph=""):
            hint = f" placeholder='{e(ph)}'" if ph else ""
            return (f"<label class=field><span>{e(label)}</span>"
                    f"<input name={name} value='{e(val)}' maxlength=300 autocomplete=off{hint}></label>")

        def area(name, label, val):
            return (f"<label class=field><span>{e(label)}</span>"
                    f"<textarea name={name} rows=4 maxlength=4000 autocomplete=off>{e(val)}</textarea></label>")

        def pick(name, label, opts, cur):
            return (f"<label class=field><span>{e(label)}</span><select name={name}>"
                    + "".join(f"<option value='{e(v)}'{' selected' if v == cur else ''}>{e(t)}</option>" for v, t in opts)
                    + "</select></label>")
        identity = ("<section class='panel ac-id'><h2>Identity</h2>" + field("name", "Archive name", d["name"])
                    + field("title", "Header title", d["title"], d["name"]) + field("sub", "Header subtitle", d["sub"])
                    + field("about", "About", d["about"]) + area("description", "Description", d["description"]) + "</section>")
        ts = {**archiveconf.TITLE_DEFAULT, **d["title_style"]}
        num = lambda k, label, lo, hi, st, dec, unit: (
            f"<div class='field ac-numf'><span>{label}</span><div class=ac-num data-min={lo} data-max={hi} data-step={st} data-dec={dec}>"
            f"<input name=ts_{k} value={float(ts[k]):.{dec}f} inputmode=decimal autocomplete=off aria-label='{label}'><em>{unit}</em>"
            "<span class=ac-ud><button type=button data-d=1 aria-label=Increase tabindex=-1>&#9650;</button>"
            "<button type=button data-d=-1 aria-label=Decrease tabindex=-1>&#9660;</button></span></div></div>")
        al = lambda v, lab, lines: (f"<button type=button class=ac-al data-v={v} data-tip={lab} aria-label={lab} aria-pressed={'true' if ts['align'] == v else 'false'}>"
                                    f"<svg viewBox='0 0 24 24' width=16 height=16 fill=none stroke=currentColor stroke-width=2 stroke-linecap=round aria-hidden=true>{lines}</svg></button>")
        aligns = ("<div class='field ac-alf'><span>Align</span><div class=ac-als role=group aria-label='Title alignment'>"
                  + al("left", "Left", "<path d='M4 6h16M4 12h10M4 18h13'/>") + al("center", "Centre", "<path d='M4 6h16M7 12h10M5.5 18h13'/>")
                  + al("right", "Right", "<path d='M4 6h16M10 12h10M7 18h13'/>")
                  + f"</div><input type=hidden name=ts_align value={ts['align']}></div>")
        fopts = "".join(f"<option value={f} data-css=\"{e(css)}\"{' selected' if f == ts['font'] else ''}>{e(lab)}</option>"
                        for f, (lab, css) in archiveconf.FONTS.items())
        title_style_group = (
            "<section class='panel ac-ts' role=group aria-label='Title style'><h2>Title</h2><div class=ac-tsg>"
            f"<label class=field><span>Font</span><select name=ts_font>{fopts}</select></label>"
            + pick("ts_weight", "Weight", [(str(w), {300: "Light", 400: "Regular", 600: "Semibold", 700: "Bold"}[w]) for w in archiveconf.WEIGHTS], str(ts["weight"]))
            + pick("ts_case", "Case", list(archiveconf.CASES.items()), ts["case"])
            + num("size", "Size", 1.0, 2.2, 0.05, 2, "rem") + num("tracking", "Letter spacing", -0.02, 0.2, 0.005, 3, "em") + aligns
            + "</div></section>")
        btns = f"<button type=button class='ac-btn add'>{ic('image', 15)}Add image</button>"
        # one small icon button per option; the name is the title and the aria-label
        ib = lambda icon, name, attrs="": (f"<button type=button class=ac-ib {attrs} title='{name}' aria-label='{name}'"
                                          f"{' aria-pressed=false' if 'data-v' in attrs else ''}>{ic('tabler:' + icon, 16)}</button>")
        rm = f"<button type=button class='ac-x rm' title='Remove image' aria-label='Remove image'>{ic('tabler:x', 14)}</button>"
        tick = self.brand_file("logo.png")
        c = d["card"] or {}
        fx, fy = (c.get("focus") or [50, 50])[:2]
        ctick = self.brand_file(c.get("file") or "")
        csrc = f"/brand/{e(c['file'])}?v={ctick}" if c.get("file") and ctick else ""
        over = bool(c.get("title_over")) and bool(csrc)
        lsrc = f"/brand/logo.png?v={tick}" if d["logo"] else ""
        asrc = f"/brand/{bookmark.ART}?v={self.brand_file(bookmark.ART)}" if d["rail_art"] else ""
        swatches = "".join(f"<button type=button class=bm-sw data-shade={k} data-v={k} aria-pressed=false aria-label={n}><i>Aa</i></button>"
                           for k, n in bookmark.SHADES.items())
        ttl = d["title"] or d["name"]
        h1 = f"<h1>Welcome to {e(ttl)}</h1>"
        about = f"<p class=about>{e(d['about'])}</p>" if d["about"] else "<p class=about></p>"
        desc = f"<p class=desc>{e(d['description'])}</p>" if d["description"] else "<p class=desc></p>"
        def src(url):
            return f" src='{url}'" if url else ""       # no src at all when empty: an empty one draws a broken-image mark
        photo = lambda z: ic("tabler:photo", z) or ic("image", z)      # the local Tabler set first
        files = f"<div class='acts files'>{btns}</div>"
        images = ("<section class='panel ac-im'><h2>Images</h2><div class=ac-slots>"
                  f"<div id=ac-logo class='ac-slot{' has' if d['logo'] else ''}' data-shape={d['rail_shape']}><span class=lbl>Rail</span>"
                  "<div class=ac-pv>"
                  f"<header class='ac-rail bm{' art' if asrc else ''}' data-shade={d['rail_shade']}><img class=bm-art alt=''{src(asrc)}><span class='brand withlogo{' round' if d['rail_shape'] == 'circle' else ''}'>"
                  f"<span class='drop sq' tabindex=0 role=button aria-label='Rail image'>{photo(22)}"
                  f"<img class=cur alt=''{src(lsrc)}><canvas class=cv width=96 height=96></canvas></span>"
                  f"<span class=bt><b>{e(ttl)}</b><i>{e(d['sub'])}</i></span></span></header>"
                  "<div class=stage><img alt=''><div class=crop><i class=grip></i></div></div>" + rm + "</div>"
                  "<input type=file accept='image/*' hidden>" + files
                  + "<div class='acts opts'><div class='seg ac-ibs' role=group aria-label='Rail image shape'>"
                  + ib("square", "Square", "data-v=square") + ib("circle", "Circle", "data-v=circle") + "</div>"
                  + "<button type=button class='ac-ib bm-open' title=Header aria-label=Header aria-expanded=false aria-haspopup=dialog>"
                  + ic("tabler:layout-navbar", 16) + "</button>"
                  "<div class=bm-pop role=dialog aria-label=Header data-default=" + bookmark.DEFAULT + " hidden><div class=bm-sws>" + swatches + "</div>"
                  "<div class=bm-acts><button type=button class='ac-btn bm-up'>Upload SVG</button>"
                  "<button type=button class='ac-btn bm-reset'>Reset</button></div>"
                  "<input type=file class=bm-file accept='image/svg+xml,.svg' hidden></div></div></div>"
                  f"<div id=ac-card class='ac-slot{' has' if csrc else ''}' data-over={int(over)}><span class=lbl>Card</span>"
                  "<div class=ac-pv><section class='hero front withcard'>"
                  f"<div class='hcard drop wide{' over' if over else ''}' tabindex=0 role=button aria-label='Header card' data-focus='[{fx},{fy}]'>"
                  f"{photo(28)}<img alt=''{src(csrc)}><i class=dot></i>" + (h1 if over else "") + "</div>"
                  + ("" if over else h1) + about + desc + "</section>" + rm + "</div>"
                  "<input type=file accept='image/*' hidden>" + files
                  + "<div class='acts opts'><div class='seg ac-ibs' role=group aria-label='Title over the image'>"
                  + ib("align-box-bottom-center", "Title under", "data-v=0") + ib("align-box-center-middle", "Title over", "data-v=1")
                  + "</div></div></div></div></section>")
        bar = ("<div class=ac-bar><span class=say role=status></span><button type=button class='ac-btn' id=ac-discard disabled>Discard</button>"
               "<button type=button class='ac-btn primary' id=ac-save disabled>Save</button></div>")
        return self.frame(L, "Archive", "<div class=ac-head><h1>Archive</h1>" + bar + "</div><div class=ac-wrap><div class=ac-main>"
                          + identity + "</div><div class='ac-col ac-main'>" + title_style_group + images + "</div></div>"
                          f"{assets.tag('archiveconf.js')}")

    def render_groups(self, L: Links) -> str:
        """Every group (houses, parties...) with its size: the page the main page's group portal opens."""
        label = next((g.get("label") for g in self.groups.values() if g.get("label")), "Group")
        panel = re.sub(r"<h2>.*?</h2>", "", ld.groups(self, L), count=1, flags=re.S)
        return self.frame(L, f"{label}s", f"<h1>{e(label)}s</h1>{panel}")

    def render_current(self, L: Links) -> str:
        """Every post whose last term is open, with its holder: the page "All N" on the main page opens."""
        return self.frame(L, "Officeholders", f"<h1>Officeholders</h1>{ld.current(self, L, limit=10 ** 6)}")

    def render_changes(self, L: Links) -> str:
        try:
            saves = history_saves.saves(self.root, 60) if history.enabled(self.root) else []
        except (SystemExit, OSError, ValueError, KeyError):
            saves = []
        if any(not s.get("unsaved") for s in saves):
            return self.render_saves(L, saves)
        rows = ld.changes(self, 60)
        items = "".join(f"<tr><td class=meta>{e(d['time'][:10])}</td><td><a href='{L.change(d['sid'])}'>"
                        f"{e(d['message'] or d['headline'])}</a>"
                        + (f"<div class=meta>{e(d['headline'])}</div>" if d["message"] else "")
                        + f"</td><td class=meta>{e(ld._who(d))}</td></tr>" for d in rows)
        items = items
        return self.frame(L, "History", f"<h1>History</h1>{self.upkeep(L, 'History')}<table class=wikitable><tr><th>Date</th><th>Change</th>"
                                        f"<th>By</th></tr>{items}</table>")

    def render_saves(self, L: Links, saves: list) -> str:
        """Recent Changes once there are saves: each save a row (message, author, date, signed mark) with the
        steps since the one before it folded underneath; the steps not saved yet fold at the top."""
        cache = self.__dict__.setdefault("_described", {})

        def desc(sid):
            if sid not in cache:
                try:
                    cache[sid] = read.describe(self.root, sid)
                except (SystemExit, OSError, ValueError, KeyError):
                    cache[sid] = None
            return cache[sid]

        def steps(rows):
            li = []
            for st in rows:
                d = desc(st["id"])
                if d and (d["collections"] or d["published"] or d["decisions"] or d["settings"] or d["message"]):
                    li.append(f"<tr><td class=meta>{e(d['time'][:16].replace('T', ' '))}</td><td><a href='{L.change(d['sid'])}'>"
                              f"{e(d['message'] or d['headline'])}</a></td><td class=meta>{e(ld._who(d))}</td></tr>")
            return "<table class=wikitable>" + "".join(li) + "</table>" if li else ""
        out = []
        for sv in saves:
            fold = steps(sv["steps"])
            if sv.get("unsaved"):
                if fold:
                    out.append(f"<details class=unsaved><summary>Not saved</summary>{fold}</details>")
                continue
            d = desc(sv["id"])
            if not d:
                continue
            mark = {"verified": "signed", "bad": "signature does not match", "no verifier": "signed, not checked"}.get(sv["verified"], "")
            more = f"<div class=meta>{e(d['description'])}</div>" if d["description"] else ""
            out.append(f"<tr><td class=meta>{e(d['time'][:10])}</td><td><a href='{L.change(d['sid'])}'>{e(d['message'])}</a>{more}"
                       + (f"<details><summary class=meta>Steps</summary>{fold}</details>" if fold else "")
                       + f"</td><td class=meta>{e(ld._who(d))}</td><td class=meta>{e(mark)}</td></tr>")
        table = ("<table class=wikitable><tr><th>Date</th><th>Save</th><th>By</th><th></th></tr>" + "".join(
            r for r in out if r.startswith("<tr")) + "</table>")
        head = "".join(r for r in out if r.startswith("<details"))
        return self.frame(L, "History", f"<h1>History</h1>{self.upkeep(L, 'History')}{head}{table}")

    def render_home(self, L: Links) -> str:
        """The front door: what the archive is, a search box, ways in, people, a featured entry, what's new.
        What the archive holds in full is /browse; what needs doing is /maintenance; changes are /changes
        (all three in the site menu)."""
        return self.frame(L, "Main Page", landing.hero(self, L) + landing.render(self, L))

    def render_browse(self, L: Links) -> str:
        """Everything the archive holds: entries by kind, groups, offices, holders, deals, years, collections."""
        r = self.report
        out = ["<h1>Browse</h1>", landing.render(self, L, landing.BROWSE)]
        kinds = {"self": "this archive", "pack": "embedded copy", "path": "linked archive"}
        if len(r["members"]) > 1 or any(m["problem"] for m in r["members"].values()):
            out.append("<h2>Sources of data</h2><table class=list><tr><th>Archive</th><th></th><th>Entities</th><th></th></tr>")
            for name, m in r["members"].items():
                out.append(f"<tr><td><a href='{L.cat('member', name)}'>{e(self.source_name(name))}</a></td>"
                           f"<td>{e(kinds.get(m['kind'], m['kind']))}</td><td>{m['entities']:,}</td>"
                           f"<td>{e(m['problem'])}</td></tr>")
            out.append("</table>")
        faces = sorted((b for b, p in self.pages.items() if pagectx.image(p) and b in self.listed), key=self.title)
        if faces:
            out.append("<section class='panel home-block'><h2>People</h2><div class=gallery>" + "".join(
                f"<a href='{L.page(b)}'><img src='{L.asset(pagectx.image(self.pages[b]))}' alt=''>"
                f"<span>{e(self.title(b))}</span></a>" for b in faces) + "</div></section>")
        held = Counter(kind_key[1] for b, cats in self.page_cats.items() if b in self.listed
                       for kind_key in cats if kind_key[0] == "office")
        if held:
            out.append("<section class='panel home-block'><h2>Offices</h2><p class=tags>" + "".join(
                f"<a href='{L.cat('office', o)}'>{e(o)} <span class=meta>{n}</span></a>" for o, n in held.most_common(30))
                + "</p></section>")
        kinds = sorted(((s, bs) for (k, s), bs in self.cats.items() if k == "type" and s != "Page"),
                       key=lambda kv: (-len(kv[1]), kv[0]))
        if kinds:
            out.append("<h2>By kind</h2><p class=tags>" + "".join(
                f"<a href='{L.cat('type', s)}'>{e(self.type_label(s, plural=True))} "
                f"<span class=meta>{len(bs):,}</span></a>" for s, bs in kinds) + "</p>")
        if r["collections"]:
            out.append("<h2>Collections</h2><p>" + " · ".join(
                f"<a href='{L.cat('universe', k)}'>{e(v['title'])}</a>" for k, v in r["collections"].items()) + "</p>")
        return self.frame(L, "Browse", "".join(out))

    def render_bazaar(self, L: Links) -> str:
        return self.frame(L, "Bazaar", bazaar.render(self, L))

    def render_symbology(self, L: Links) -> str:
        """Every icon, badge, image rule and link colour the archive draws with; the empty ones ready to fill."""
        return self.frame(L, "Symbology", symbology.render(self, L))

    def upkeep(self, L: Links, cur: str) -> str:
        """rail-fit: History and Maintenance share one rail entry; this switch at the top of each page moves between them."""
        if L.static or not L.changes():
            return ""
        return ("<div class='seg upkeep' role=group aria-label='History or Maintenance'>" + "".join(
            f"<a href='{u}'{' aria-current=page' if t == cur else ''}>{t}</a>"
            for t, u in (("History", L.changes()), ("Maintenance", "/maintenance"))) + "</div>")

    def render_maintenance(self, L: Links) -> str:
        """What needs doing: what the pages lack, entries to look at again, name pairs, notes from the build."""
        r = self.report
        out = ["<h1>Maintenance</h1>", self.upkeep(L, "Maintenance"), landing.render(self, L, landing.MAINTENANCE)]
        pairs = (r["counts"] or {}).get("proposed") or 0
        if pairs:
            out.append(f"<p>{pairs} pair{'s' if pairs != 1 else ''} of entities share a name"
                       + (" · <a href='/review'>Review</a>" if not L.static else "") + "</p>")
        flagged = [b for b, p in self.pages.items() if p["flags"] and b in self.listed]
        if flagged:
            out.append("<h2>Needs a closer look</h2><ul class=cols>" + "".join(
                f"<li>{self.a(L, b)} <span class=meta>{e(', '.join(self.FLAG.get(f, f) for f in self.pages[b]['flags']))}</span></li>"
                for b in sorted(flagged, key=self.title)[:60]) + "</ul>")
        if r["warnings"]:
            out.append("<h2>Notes from the last build</h2><ul>" + "".join(f"<li>{e(w)}</li>" for w in r["warnings"]) + "</ul>")
        return self.frame(L, "Maintenance", "".join(out))

    EYEBROW = {"collection": "Collection", "universe": "Collection", "member": "Source", "type": "Kind", "office": "Office",
               "births": "Births", "deaths": "Deaths"}

    CAT_PLACE = ("country", "jurisdiction", "nationality")

    def cat_row(self, L: Links, c, b, schema: str) -> str:
        """One row of a category list: its portrait (or its kind's icon), the name as the link, and a short line of what is known."""
        p = self.pages[b]
        img = pagectx.images(p, small=True)
        pic = (f"<span class='cl-pic img'><img src='{e(L.asset(img[0]['path']), quote=True)}' alt='' loading=lazy></span>" if img
               else f"<span class=cl-pic>{icons.for_schema(self.root, schema, 18)}</span>")
        meta = []
        if schema == "Article":
            meta.append(e(_source_line(p)))
        else:
            life = c.life(b) or (str(self.conn_year(b, c) or ""))
            if schema not in (c.reg.roles.PERSON,):
                for prop in self.CAT_PLACE:
                    v = next((x for x in c.values(p, prop) if x.get("value")), None)
                    if v:
                        meta.append(pagectx.country_html(str(v["value"])))
                        break
                org = c.values(p, "organization")
                if org and org[0].get("h") in self.pages:
                    meta.append(self.a(L, org[0]))
            if life:
                meta.append(e(life))
        name = self.title(b)
        return (f"<li class=cl-row>{pic}<span class=cl-tt><span class=cl-nm>{self.a(L, b)}</span>"
                f"{('<small>' + ' · '.join(x for x in meta if x) + '</small>') if any(meta) else ''}</span></li>")

    def render_cat(self, L: Links, kind: str, key: str) -> str:
        """Every entry in a category (a kind, a collection, a house, a year...), by kind, one panel of rows per kind."""
        bodies = sorted(self.cats.get((kind, key), ()), key=self.title)
        label = self.cat_label(kind, key)
        title = label.removeprefix("Collection: ") if kind == "collection" else label
        eyebrow = self.EYEBROW.get(kind) or next((g.get("label") for g in self.groups.values() if g.get("label")), "") if kind == "group" else self.EYEBROW.get(kind, "")
        c = pagectx.Ctx(self, L, None)
        by_t = defaultdict(list)
        for b in bodies:
            by_t[self.pages[b]["schema"]].append(b)
        kinds = sorted(by_t.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        out = [f"{f'<p class=eyebrow>{e(eyebrow)}</p>' if eyebrow else ''}<h1>{e(title)}</h1>"]
        if len(kinds) > 1:                                   # one chip per kind, each jumping to its section
            out.append("<p class=tags>" + "".join(
                f"<a href='#kind-{_slug(s)}'>{icons.for_schema(self.root, s, 14)} {e(self.type_label(s, plural=True))}</a>"
                for s, bs in kinds) + "</p>")
        rows = lambda s, bs: "<ul class=cl-list>" + "".join(self.cat_row(L, c, b, s) for b in bs) + "</ul>"
        for s, bs in kinds:
            out.append("<section class=cl-panel>")
            if len(kinds) > 1:
                out.append(f"<h2 class='kind cl-h' id='kind-{_slug(s)}'>{icons.for_schema(self.root, s, 18)}{e(self.type_label(s, plural=True))}</h2>")
            if len(bs) <= 40:
                out.append(rows(s, bs) + "</section>")
                continue
            letters = defaultdict(list)                      # a long list: A to Z, with a bar to jump by letter
            for b in bs:
                letters[(self.title(b)[:1] or "#").upper()].append(b)
            anchor = lambda k: f"az-{_slug(s)}-{ord(k)}"
            out.append("<nav class=az aria-label='Jump to letter'>"
                       + "".join(f"<a href='#{anchor(k)}'>{e(k)}</a>" for k in letters) + "</nav>")
            out += [f"<h3 class=letter id={anchor(k)}>{e(k)}</h3>{rows(s, v)}" for k, v in letters.items()]
            out.append("</section>")
        return self.frame(L, title, "".join(out))

    def describe(self, L: Links, b) -> str:
        """One line for a name page: life, parent, the highest office."""
        p = self.pages[b]
        c = pagectx.Ctx(self, L, p)
        bits = [e(c.life(b))] if c.life(b) else []
        if p["schema"] == c.reg.roles.PERSON:
            par = c.parents(p)
            r = par.get("father") or par.get("mother") or par.get("parent")
            if r:
                bits.append(f"{e(c.kin(p, 'son'))} of {self.a(L, r)}")
            terms = pagectx._offices(p, c)
            ranked = sorted((r for r in terms if ((self.pages.get(r.get("other")) or {}).get("rank") or {}).get("depth") is not None),
                            key=lambda r: self.pages[r["other"]]["rank"]["depth"])
            top = (ranked or terms[-1:] or [None])[0]
            if top:
                bits.append(self.a(L, top))
        else:
            org = c.values(p, "organization")
            bits.append(e(self.type_label(p["schema"]).lower()) + (f" in {self.a(L, org[0])}" if org else ""))
        return ", ".join(x for x in bits if x)

    def render_name(self, L: Links, key: str) -> str:
        bodies = self.names.get(key) or []
        if not bodies:
            return self.frame(L, "Not found", "<h1>Not found</h1>")
        name = self.pages[bodies[0]]["title"]
        out = [f"<h1>{e(name)}</h1>", f"<p><b>{e(name)}</b> may refer to:</p>"]
        by_type = defaultdict(list)
        for b in bodies:
            by_type[self.pages[b]["schema"]].append(b)
        life = lambda b: pagectx.year(pagectx.Ctx(self, L, None).first(b, "birthDate")) or 99999
        for s, bs in sorted(by_type.items(), key=lambda kv: kv[0] != self.reg_for(self.pages[kv[1][0]]).roles.PERSON):
            if len(by_type) > 1:
                out.append(f"<h2>{e(self.type_label(s, plural=True))}</h2>")
            out.append("<ul>" + "".join(f"<li>{self.a(L, b)}{', ' + self.describe(L, b) if self.describe(L, b) else ''}</li>"
                                        for b in sorted(bs, key=life)) + "</ul>")
        return self.frame(L, f"{name} (disambiguation)", "".join(out))

    YEAR_KINDS = (("births", "Births"), ("deaths", "Deaths"), ("took", "Took office"), ("left", "Left office"))

    def render_year(self, L: Links, y: int) -> str:
        ev = self.years.get(y)
        if not ev:
            return self.frame(L, "Not found", "<h1>Not found</h1>")
        known = sorted(self.years)
        i = known.index(y)
        nav = (f"<div class=crumbs>{f'<a href={L.year(known[i - 1])!r}>← {known[i - 1]}</a>' if i else ''} "
               f"<a href='{L.years()}'>All years</a> "
               f"{f'<a href={L.year(known[i + 1])!r}>{known[i + 1]} →</a>' if i + 1 < len(known) else ''}</div>")
        out = [nav, f"<h1>{y} in {e(self.report['title'])}</h1>"]
        c = pagectx.Ctx(self, L, None)
        for kind, label in self.YEAR_KINDS:
            rows = [x for x in ev if x[0] == kind]
            if not rows:
                continue
            items = []
            for _, b, post in sorted(rows, key=lambda x: self.title(x[1])):
                if kind in ("births", "deaths"):
                    items.append(f"<li>{self.a(L, b)} <span class=meta>{e(c.life(b))}</span></li>")
                else:
                    where = self.a(L, post) if post in self.pages else e(post or "")
                    items.append(f"<li>{self.a(L, b)}: {where}</li>")
            out.append(f"<h2>{label}</h2><ul{' class=cols' if kind in ('births', 'deaths') else ''}>{''.join(items)}</ul>")
        return self.frame(L, str(y), "".join(out))

    def render_years(self, L: Links, query: dict | None = None) -> str:
        """The years table. `query` is the D1 address: from/to the range, c the entries counted, focus the entry
        whose years are ringed (viewurl.py); a value that names nothing is left out."""
        v = viewurl.resolve(self, query) if query else {}
        scope, focus = set(v.get("bodies") or ()), v.get("focus")
        lo, hi = v.get("from"), v.get("to")
        years = {y: [x for x in ev if not scope or x[1] in scope] for y, ev in self.years.items()
                 if (lo is None or y >= lo) and (hi is None or y <= hi)}
        years = {y: ev for y, ev in years.items() if ev}
        decades = defaultdict(list)
        for y in sorted(years):
            decades[y // 10 * 10].append(y)
        top = max((len(x) for x in years.values()), default=1)
        def chip(y):                                    # shaded by how much the year holds
            n = len(years[y])
            pct = round(8 + 62 * (n / top) ** .6)
            ring = ";box-shadow:0 0 0 2px var(--link)" if focus and any(x[1] == focus for x in years[y]) else ""
            return (f"<a href='{L.year(y)}' title='{n} event{'s' if n != 1 else ''}'{' class=dark' if pct > 52 else ''} "
                    f"style='background:color-mix(in srgb,var(--link) {pct}%,var(--panel)){ring}'>{y}</a>")
        out = ["<h1>Years</h1><table class='wikitable years'>"]
        for d, ys in decades.items():
            out.append(f"<tr><th>{d}s</th><td>" + "".join(map(chip, ys)) + "</td></tr>")
        return self.frame(L, "Years", "".join(out) + "</table>")

    def render_search(self, L: Links, q: str) -> str:
        """-> (page, None), or (None, where to go): one clear answer goes to its page, a name
        several pages share goes to their name page, as Wikipedia does."""
        hits = self.find(q) if q else []
        if (len(hits) == 1 or (hits and hits[0][0] == 1.0 and (len(hits) < 2 or hits[1][0] < 1.0))) \
                and hits[0][1] in self.listed:   # a context entry is never jumped to: the list says what it is
            return None, L.page(hits[0][1])
        key = self.name_key(q)
        if len(self.names.get(key, ())) > 1:
            return None, L.name(key)
        c = pagectx.Ctx(self, L, None)
        wp = sourcebrowser.wikipedia_bodies(self)

        def item(b):                           # a context hit is linked here, and marked
            p, img = self.pages[b], pagectx.image(self.pages[b])
            pic = (f"<img src='{L.asset(img)}' alt='' loading=lazy>" if img
                   else f"<span class=ic>{icons.for_schema(self.root, p['schema'], 18)}</span>")
            link = self.a(L, b) if b in self.listed else f"<a href='{L.page(b)}'>{e(self.title(b))}</a>"
            sub = " · ".join(x for x in (e(self.type_label(p["schema"])), e(c.life(b)),
                                         "" if b in self.listed else "outside this archive&#39;s scope") if x)
            return f"<li{' data-wp' if b in wp else ''}>{pic}<span>{link}<span class=meta>{sub}</span></span></li>"      # B98: Settings > Wikipedia hides it
        items = "".join(item(b) for _, b in hits)
        miss = f"No results for “{e(q)}.” <a href='{L.browse()}'>Browse instead</a>"
        count = ""
        return self.frame(L, f"Search: {q}", f"<h1>Search: {e(q)}</h1>{count}"
                          f"<ul class=hits>{items or f'<li class=meta>{miss}</li>'}</ul>"), None


# -------------------------------------------------------------------- serve / site

LAYER_POSTS = ("/geo/layer/add", "/geo/layer/remove")                    # L1: archive layers
GEO_POSTS = ("/geo/site", "/geo/primary", "/geo/draw", "/geo/redraw",
             "/geo/repoint")      # D5: the Atlas card; D10: a drawn Feature; geo-context: a flagged place pointed elsewhere
LABEL_POSTS = ("/labelling/preview", "/labelling/apply", "/labelling/source", "/labelling/new")                           # D9, D20, LV5-N
ARCHIVE_POSTS = ("/archive/text", "/archive/logo", "/archive/card", "/archive/clear", "/archive/save", "/photo")      # D6, D7, D15
SUGGEST_POSTS = ("/suggest/cast", "/suggest/apply", "/suggest/dismiss", "/suggest/preview", "/suggest/hide", "/suggest/delete", "/suggest/reset", "/suggest/purge")                              # D2
ARTICLE_POSTS = ("/article/add", "/article/edit", "/article/move", "/article/delete", "/article/preview")   # D11


WARM_ENTITIES = 60              # how many of them the idle warm-up draws (an entry's page also starts its place leads on a thread, so each costs about 0.25 s of the machine)   # AO: 60, not 250: each costs ~0.25 s of the machine and the pass reruns after every change; the most-linked first
PAGE_CACHE_MAX = 800            # entity pages kept drawn: about 75 KB each on the mapsaud demo (60 MB for 800), warmed while idle


def serve(root, port: int = 8080, host: str = "127.0.0.1", theme: str | None = None, writable: bool = True, build: bool = True):
    """The live wiki. `writable`: the Review page may record decisions (POST /review/answer), each one
    rebuilding the archive and its pages before the next request reads them."""
    # build=False: the last build is opened as it is, stale or not (the desktop rebuilds behind it)
    wiki = Wiki(root, build=build)
    wiki.writable = writable
    gencache.live(root, wiki.generation)             # P2: caches of this archive are kept for the wiki's generation
    gworker.enable()                                 # P5: register matching and place leads in their own process, started on need
    L = Links(static=False)
    def page_cache_for(w):                           # big enough for every listed entry (up to PAGE_CACHE_MAX), so the idle warm-up can keep them all
        n = max(128, min(len(w.listed), PAGE_CACHE_MAX))
        return lru_cache(maxsize=n)(lambda body: w.render_page(L, body))
    wiki.page_cache = page_cache_for(wiki)
    kept: dict = {}                                  # pages of the whole archive, drawn on the first request after a (re)load, not by the write
                                                     # that caused it; keyed by the wiki that drew them, so a render begun before a reload is never served after

    def once(name, make):
        w = wiki
        if (w, name) not in kept:
            while len(kept) >= 48:                   # an address with its own query each time cannot fill memory
                kept.pop(next(iter(kept)), None)
            kept[(w, name)] = make(w)
        return kept[(w, name)]

    small: dict = {}                                 # JSON that costs a build to make (labelling/types.json): per wiki, with its ETag; cleared by every reload and every labelling write

    def front():
        return once("home", lambda w: w.render_home(L))
    media_store = media.derived_store(root)
    chosen = themes.pick(wiki.conf, theme, root)                  # --theme, else wiki.yaml theme.base; `theme:` over a built-in
    def build_sheet():                                # theme vars + wiki.css; per request under HYDRA_DEV=1
        return (themes.css(chosen, wiki.conf.get("theme")) + "\n" + assets.text("wiki.css")).encode()

    sheet = build_sheet()
    wiki.sheet_of = lambda: build_sheet() if assets.dev() else sheet
    lock = threading.Lock()

    def reload():                                    # after a decision: the rebuilt pages, read afresh
        nonlocal wiki
        wiki = Wiki(root)
        wiki.writable = writable
        gencache.advance(root, wiki.generation)      # every kept value of the last generation goes, together
        wiki.sheet_of = lambda: build_sheet() if assets.dev() else sheet
        wiki.page_cache = page_cache_for(wiki)
        kept.clear()
        small.clear()
        if served:
            warm_up(served[0])

    jobs: list = []

    def review_jobs():                               # the Review page's answers: written at once, rebuilt behind the reader
        if not jobs:
            from hydra.wiki.pages import reviewjob  # lazy: startup
            jobs.append(reviewjob.Jobs(root, after=lambda: reload_now()))
        return jobs[0]

    def follow_build():
        """A build made outside this process (the command line, the MCP, a run, the desktop's rebuilder): the pages are
        made current and the wiki read afresh before this request is served, so it never shows an older build than the
        archive's (format-upgrade S6). One look at the build stamp per request (`entities.catalog`); while another
        writer holds the archive the wiki stays as it is, and the next request looks again."""
        try:
            gen = entities.catalog(root, build=build).build_id
            if gen and gen != wiki.generation:
                with lock:
                    if gen != wiki.generation:
                        reload()
        except (Exception, SystemExit):              # a build that cannot be read now: the wiki serves the one it has
            return

    # warm-up: after the archive opens and after every rebuild, the main pages are drawn ahead of the reader, one at a
    # time and only while no request of theirs is running, so the first visit to a view is served from `kept`. A
    # rebuild starts a new pass and ends the old one. Not in HYDRA_DEV (nothing is kept there) or with HYDRA_NO_WARM.
    WARM = ("/", "/graph", "/org", "/map", "/timeline", "/radial", "/review", "/collections", "/sources", "/labelling", "/domains")
    busy = {"n": 0, "at": 0.0}
    busy_lock = threading.Lock()
    served: list = []
    warmed: dict = {"done": 0.0}                     # when the last pass finished (monotonic); 0 while one runs

    def types_json(w):                               # labelling/types.json: made once per wiki, with its ETag (cleared by reload and by labelling writes)
        got = small.get((w, "types"))
        if got is None:
            from hydra.wiki.labels import labnew  # lazy: startup
            body = json.dumps(labnew.types(w)).encode()
            got = (body, '"' + hashlib.blake2b(body, digest_size=10).hexdigest() + '"')
            if w is wiki:
                small[(w, "types")] = got
        return got

    def warm_models(me, ready):
        t0 = time.monotonic()
        """The lazy models a first page would build, made now: the Org Chart's, the facets, the source catalog, the
        labelling types, the register's country layer. Each is one step; between steps the reader goes first."""
        def facets_():
            if getattr(me, "_facets", None) is None:
                me._facets = facets.compute(me)

        def register_():
            st = register.store()
            if st.layer("adm0"):
                st.display("adm0")

        for step in (lambda: me.on_org, facets_, lambda: me.source_catalog, lambda: types_json(me), register_):
            if not ready():
                return False
            try:
                step()
            except Exception:                        # a model that cannot be made is made (and shown) on the page that needs it
                pass
        if os.environ.get("HYDRA_WARM_LOG"):
            print(f"warm-up: models {time.monotonic() - t0:.1f}s", flush=True)
        return True

    def warm_entities(me, ready):
        """While idle, every listed entry's page into the page cache: the most linked first, as many as it holds."""
        from hydra.wiki.labels import labgeo  # lazy: startup
        room = me.page_cache.cache_info().maxsize
        order = sorted(me.listed, key=lambda b: (-len(me.back.get(b, ())), b))[:min(room, WARM_ENTITIES)]
        for n, b in enumerate(order):
            if not ready():
                return False
            if n and n % 100 == 0 and os.environ.get("HYDRA_WARM_LOG"):
                print(f"warm-up: {n} entity pages", flush=True)
            try:
                if me.status(b)[0] == 200:
                    me.page_cache(b)
            except Exception:
                pass
            lapse = time.monotonic() + 5
            while labgeo._WORK and time.monotonic() < lapse and me is wiki:     # an entry's page starts its place leads on a thread: one at a time, so the reader's own requests are not crowded
                time.sleep(.05)
        return True

    def warm_up(port):
        if assets.dev() or os.environ.get("HYDRA_NO_WARM"):
            return
        me = wiki
        warmed["done"] = 0.0

        def ready():                                 # the reader first; False once a rebuild has made a newer wiki
            while busy["n"] or time.monotonic() - busy["at"] < .4:
                if me is not wiki:
                    return False
                time.sleep(.1)
            return me is wiki

        began = time.monotonic()

        def run():
            import urllib.request
            if not warm_models(me, ready):
                return
            w = gworker.active()
            if w is not None and writable:           # the place worker loads the names of the countries this archive deals in
                from hydra.wiki.labels import labgeo  # lazy: startup
                w.submit("prime", {"scope": labgeo._scope(me)})
            for path in WARM:
                if not ready():
                    return
                try:
                    req = urllib.request.Request(f"http://{'127.0.0.1' if host in ('', '0.0.0.0') else host}:{port}{path}",
                                                 headers={"X-Hydra-Warm": "1"})
                    with urllib.request.urlopen(req, timeout=120) as r:
                        r.read()
                except OSError:
                    return
            if warm_entities(me, ready):
                warmed["done"] = time.monotonic()
                if os.environ.get("HYDRA_WARM_LOG"):
                    print(f"warm-up finished {warmed['done'] - began:.1f}s after it began", flush=True)
        threading.Thread(target=run, daemon=True, name="hydra-warm").start()

    class Handler(BaseHTTPRequestHandler):
        def handle_one_request(self):
            self._user = False
            try:
                super().handle_one_request()
            finally:
                if self._user:
                    with busy_lock:
                        busy["n"] -= 1
                        busy["at"] = time.monotonic()
                    readers.leave()

        def parse_request(self):
            ok = super().parse_request()
            gencache.touch(root)                      # files a person edits are compared again once per request (P2)
            follow_build()                            # S6: a build another process made is served from this request on
            if ok and not self.headers.get("X-Hydra-Warm"):
                self._user = True
                with busy_lock:
                    busy["n"] += 1
                readers.enter()                       # background work (an entry's place leads) steps aside meanwhile
            return ok

        def _send(self, code, body=b"", ctype="text/html; charset=utf-8", location=None, cache=0, gzipped=False, etag=None, immutable=False):
            if not gzipped and body and (ctype.startswith("text/html") or ctype.startswith("application/json")) and assets.TOKEN.encode() in body:
                body = assets.link(body.decode("utf-8"), False).encode("utf-8")      # a page's shared scripts: /a/<name>.<hash>.js
            if etag and not assets.dev() and etag in (self.headers.get("If-None-Match") or ""):
                self.send_response(304)                       # the reader has these bytes: say so, send none
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                return
            if gzipped and "gzip" not in (self.headers.get("Accept-Encoding") or ""):
                body, gzipped = gzip.decompress(body), False
            self.send_response(code)
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
            if etag:
                self.send_header("ETag", etag)
            if assets.dev():
                self.send_header("Cache-Control", "no-store")
            elif etag:
                self.send_header("Cache-Control", "no-cache")      # keep it, but ask each time: a 304 costs nothing, and an install or rebuild is never missed
            elif cache:
                self.send_header("Cache-Control", f"public, max-age={cache}" + (", immutable" if immutable else ""))
            else:
                self.send_header("Cache-Control", "no-cache")      # a page or a JSON answer: never served from the reader's cache unasked
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            with CONFIG_GATE.read():
                return self._get()

        def _get(self):
            url = urllib.parse.urlsplit(self.path)
            parts = [urllib.parse.unquote(x) for x in url.path.strip("/").split("/") if x]
            html_ = lambda s, code=200: self._send(code, s.encode("utf-8"))
            if assets.dev():                           # HYDRA_DEV=1: nothing assembled from assets is kept between requests
                wiki.page_cache = lambda body: wiki.render_page(L, body)
            if not parts:
                return html_(wiki.render_home(L) if assets.dev() else front())
            if len(parts) == 2 and parts[0] == "a":            # shared scripts and the stylesheet, named by content hash: cached for a year
                got = assets.resolve(parts[1])
                if got is None:
                    return self._send(404, b"", "text/plain")
                return self._send(200, got[0], got[1] + "; charset=utf-8", cache=31536000, immutable=True)
            if parts[0] == "wiki.css":
                return self._send(200, build_sheet() if assets.dev() else sheet, "text/css")
            if parts[0] == "theme" and len(parts) == 2 and parts[1].endswith(".css"):     # a reader's chosen theme
                try:
                    got = themes.css(themes.load(parts[1][:-4], wiki.root))
                except (themes.ThemeError, OSError, ValueError):
                    return self._send(404, b"", "text/css")
                return self._send(200, got.encode(), "text/css")
            if parts == ["ui", "settings.json"] or parts == ["ui", "settings.js"]:       # the reader's interface choices (uiprefs.py)
                got = json.dumps(uiprefs.load(wiki.root), ensure_ascii=False)
                if parts[1] == "settings.json":
                    return self._send(200, got.encode(), "application/json", cache=0)
                return self._send(200, f"window.__hydraPrefs={got.replace('<', chr(92) + 'u003c')};window.__hydraServerPrefs=1;".encode(), "text/javascript; charset=utf-8", cache=0)
            if parts == ["favorites.json"]:                  # the Favorites tab's list (favorites.py): a reader's choice, per archive
                return self._send(200, json.dumps({"ids": favorites.listing(wiki.root, wiki.pages)}).encode(), "application/json", cache=0)
            if parts == ["themes.json"]:
                return self._send(200, json.dumps(themes.listing(wiki.root)).encode(), "application/json")
            if parts[0] == "random" and wiki.listed:
                import random
                return self._send(302, location=L.page(random.choice(sorted(wiki.listed))))
            if parts[0] == "search.json":
                return self._send(200, json.dumps(wiki.search_rows).encode(), "application/json")
            if parts[0] == "search":
                q = (urllib.parse.parse_qs(url.query).get("q") or [""])[0]
                page, go = wiki.render_search(L, q)
                return self._send(302, location=go) if go else html_(page)
            if parts[0] == "suggest" and len(parts) == 2 and parts[1].endswith(".json") and writable:     # D2: the list, for one entry
                from hydra.wiki.labels import suggestview as sv  # lazy: startup
                b = parts[1][:-5]
                if b not in wiki.pages:
                    return self._send(404, b"", "application/json")
                return self._send(200, json.dumps({"items": sv.items(wiki.root, b)}).encode(), "application/json")
            if parts[0] == "suggest" and len(parts) == 2 and parts[1].endswith(".band") and writable:     # Y-sug: the pill and window for one entry, for a chart to mount
                from hydra.wiki.labels import suggestview as sv  # lazy: startup
                b = parts[1][:-5]
                if b not in wiki.pages:
                    return self._send(404, b"", "text/html")
                return self._send(200, sv.band(wiki.root, wiki.pages[b]).encode(), "text/html; charset=utf-8")
            if parts == ["notifications.json"]:             # what waits for the reader: the chat bubble's badge, menu and lists (notifications.py)
                return self._send(200, json.dumps(notifications.state(wiki.root, writable)).encode(), "application/json", cache=0)
            if parts == ["review", "state"]:                # is the rebuild an answer started still running? once it is not, the queue as the new build has it
                from hydra.wiki.pages import reviewqueue  # lazy: startup
                st = review_jobs().state()
                if not st["building"]:
                    st.update(cards=reviewqueue.cards(wiki.root), done=reviewqueue.decided(wiki.root))
                return self._send(200, json.dumps(st).encode(), "application/json", cache=0)
            if parts == ["documents", "text"]:              # B82: the Documents Text step: kept text, pages, marks; read only, from this wiki's own script
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return self._send(403, b'{"error": "Not from this wiki"}', "application/json")
                got = documentspage.text(wiki, (urllib.parse.parse_qs(url.query).get("b") or [""])[0])
                return self._send(200, json.dumps(got, ensure_ascii=False).encode(), "application/json", cache=0)
            if parts == ["documents", "records"]:           # B176: one document's pills and tables, built when it is opened; read only
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return self._send(403, b'{"error": "Not from this wiki"}', "application/json")
                got = documentspage.records(wiki, (urllib.parse.parse_qs(url.query).get("b") or [""])[0])
                return self._send(200, json.dumps({"html": got}, ensure_ascii=False).encode(), "application/json", cache=0)
            if parts == ["settings", "libraries"]:           # B137: is Zotero / Calibre reachable (the Test button); read only, this computer only
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return self._send(403, b'{"error": "Not from this wiki"}', "application/json")
                got = libraryconf.status((urllib.parse.parse_qs(url.query).get("app") or [""])[0])
                return self._send(200, json.dumps(got).encode(), "application/json", cache=0)
            if parts == ["documents", "progress"]:        # B124: how far a Retrieve job is (steps done / total); read only, from this wiki's own script
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return self._send(403, b'{"error": "Not from this wiki"}', "application/json")
                got = documentspage.poll((urllib.parse.parse_qs(url.query).get("job") or [""])[0])
                return self._send(200, json.dumps(got, ensure_ascii=False).encode(), "application/json", cache=0)
            if parts == ["documents", "found"]:           # B81: the Documents Trace: what the kept source gave the archive (found.py); read only, from this wiki's own script
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return self._send(403, b'{"error": "Not from this wiki"}', "application/json")
                try:
                    got = doctrace.found(wiki, (urllib.parse.parse_qs(url.query).get("b") or [""])[0])
                except doctrace.Error as exc:
                    return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json", cache=0)
                return self._send(200, json.dumps(got, ensure_ascii=False).encode(), "application/json", cache=0)
            if parts == ["review.json"]:                    # the archive's own open questions, as the page's cards
                from hydra.wiki.pages import reviewqueue  # lazy: startup
                return self._send(200, json.dumps(reviewqueue.cards(wiki.root)).encode(), "application/json")
            if parts == ["labelling"]:                      # D9: pick entries, attach what they lack
                from hydra.wiki.labels import labelling  # lazy: startup
                return html_(labelling.render(wiki, L))
            if parts[0] == "labelling" and len(parts) == 3 and parts[1] == "card" and parts[2].endswith(".json"):   # D20: the entry card
                from hydra.enrich import labels  # lazy: startup
                from hydra.wiki.labels import labelling  # lazy: startup
                try:
                    return self._send(200, json.dumps(labelling.card(wiki, L, parts[2][:-5])).encode(), "application/json")
                except labels.LabelError as exc:
                    return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
            # LV5 (docs/plans/labels-v5.md): the Geography and Organization tabs' data, the New entity panel's types
            if parts[0] == "labelling" and len(parts) == 3 and parts[1] in ("geo", "org") and parts[2].endswith(".json"):
                from hydra.enrich import labels  # lazy: startup
                from hydra.wiki.labels import labgeo, laborg  # lazy: startup
                try:
                    got = (labgeo if parts[1] == "geo" else laborg).data(wiki, L, parts[2][:-5])
                    return self._send(200, json.dumps(got).encode(), "application/json")
                except labels.LabelError as exc:
                    return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
            if parts == ["labelling", "types.json"]:        # made once per wiki and kept with an ETag: a repeat is a 304
                body, tag = types_json(wiki)
                return self._send(200, body, "application/json", etag=tag)
            if parts == ["labelling", "places"]:            # D20: the Place card's one search (the register and the archive's places)
                from hydra.wiki.labels import labelling  # lazy: startup
                return self._send(200, json.dumps(labelling.places(wiki, (urllib.parse.parse_qs(url.query).get("q") or [""])[0])).encode(),
                                  "application/json")
            if parts == ["symbology", "icons"]:             # the icon picker's search of this machine's icon library (iconlib.py)
                return self._send(200, json.dumps(symbology.search((urllib.parse.parse_qs(url.query).get("q") or [""])[0])).encode(),
                                  "application/json")
            if parts == ["symbology", "file"]:              # a pane's "Open file": the rule file as written, as text (symrules.FILES)
                from hydra.wiki.look import symrules  # lazy: startup
                got = symrules.FILES.get((urllib.parse.parse_qs(url.query).get("f") or [""])[0])
                f = Path(wiki.root) / got.rel if got else None
                return self._send(200 if f and f.is_file() else 404, (f.read_bytes() if f and f.is_file() else b"no such file"), "text/plain; charset=utf-8")
            if parts == ["review"]:                         # the decision queue: merges, collisions, fixes (reviewpage.py)
                from hydra.wiki.pages import reviewpage  # lazy: startup
                return html_(reviewpage.render(wiki, L, writable))
            if parts[0] == "flag" and len(parts) == 3 and parts[2].endswith(".svg"):      # /flag/<circle|rect|square>/<code>.svg
                f = flags.file_for(parts[1], parts[2][:-4])
                if not f:
                    return self._send(404)
                return self._send(200, f.read_bytes(), "image/svg+xml", cache=86400)
            if parts == ["settings", "archive"] and writable:                       # D6
                return html_(wiki.render_archive_settings(L))
            if parts[0] == "brand" and len(parts) == 2:                              # D6: the rail image, the header card
                f = safe_join(Path(wiki.root) / layout.RESOURCES_DIR / "brand", url.path.strip("/").split("/", 1)[1], single=True)
                if f and f.is_file() and f.suffix.lower() in (".png", ".jpg", ".webp", ".gif", ".svg"):
                    ctype = {".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml", ".webp": "image/webp"}.get(f.suffix.lower(), "image/jpeg")
                    return self._send(200, f.read_bytes(), ctype)
                return self._send(404)
            if parts[0] in ("sources", "browse", "maintenance", "collections", "domains", "groups", "current", "settings", "symbology", "bazaar", "tasks", "documents") and len(parts) == 1:
                return html_({"documents": wiki.render_documents, "bazaar": wiki.render_bazaar, "sources": wiki.render_sources, "browse": wiki.render_browse, "symbology": wiki.render_symbology,
                              "maintenance": wiki.render_maintenance, "collections": wiki.render_collections, "domains": wiki.render_domains,
                              "groups": wiki.render_groups, "current": wiki.render_current,
                              "settings": wiki.render_settings, "tasks": lambda L_: tasksview.render(wiki, L_)}[parts[0]](L))
            if parts[0] == "changes":                       # /changes, /changes/<id>: what each change did
                return html_(wiki.render_change(L, parts[1]) if len(parts) == 2 else wiki.render_changes(L))
            if parts[0] == "k" and len(parts) >= 3:        # /k/<namespace>/<key>: the entry that key names
                b = wiki.page_of_key(f"{parts[1]}:{'/'.join(parts[2:])}")
                return self._send(302, location=L.page(b)) if b else \
                    html_(wiki.frame(L, "Not found", "<h1>No entity has that key</h1>"), 404)
            if parts[0] == "n" and len(parts) == 2:
                ok = parts[1] in wiki.names and len(wiki.names[parts[1]]) > 1
                return html_(wiki.render_name(L, parts[1]) if ok else wiki.frame(L, "Not found", "<h1>Not found</h1>"),
                             200 if ok else 404)
            if parts[0] == "y" and len(parts) == 2 and parts[1].isdigit() and int(parts[1]) in wiki.years:
                return html_(wiki.render_year(L, int(parts[1])))
            if parts[0] == "years":
                return html_(wiki.render_years(L, urllib.parse.parse_qs(url.query)))
            if parts[0] == "act" and len(parts) == 3 and parts[1] == "entry" and parts[2].endswith(".json"):   # the action button's entry
                got = actdata.entry(wiki, L, urllib.parse.unquote(parts[2][:-5]))
                return self._send(200, json.dumps(got).encode(), "application/json") if got else self._send(404, b"", "text/plain")
            if parts == ["act", "find"]:                                                     # the action button's entry search
                got = actdata.find(wiki, L, (urllib.parse.parse_qs(url.query).get("q") or [""])[0])
                return self._send(200, json.dumps(got).encode(), "application/json")
            if parts == ["chat", "reply"]:                                                   # AK-chat: the mini chat's standard reply
                qs = urllib.parse.parse_qs(url.query)
                got = chatreply.reply(wiki, L, (qs.get("b") or [""])[0], (qs.get("q") or [""])[0])
                return self._send(200, json.dumps(got).encode(), "application/json")
            if parts == ["chat", "options"]:                                                 # CK1: the picker's models and methods; a key is only ever "present", never its value
                return self._send(200, json.dumps(chatconf.options()).encode(), "application/json")
            if parts == ["chat", "log"]:                                                     # AK-chat: this machine's current session, and the sessions attached to the archive
                b = (urllib.parse.parse_qs(url.query).get("b") or [""])[0]
                try:
                    sid, msgs = chatstore.current(wiki.root, b)
                    held = chatstore.attached(wiki.root, b)
                except (chatstore.ChatError, OSError):
                    return self._send(400, b"{}", "application/json")
                return self._send(200, json.dumps({"sid": sid, "msgs": msgs, "attached": any(i == sid for i, _ in held),
                                                   "earlier": [{"sid": i, "msgs": m} for i, m in held if i != sid]}).encode(), "application/json")
            if parts[0] == "card" and len(parts) == 2 and parts[1].endswith(".json"):     # a view's Selected card
                got = wiki.card(L, parts[1][:-5])
                return self._send(200, json.dumps(got).encode(), "application/json") if got else self._send(404, b"", "text/plain")
            view = (lambda make: html_(make(wiki))) if assets.dev() else (lambda make: html_(once(self.path, make)))     # the same address, the same page, until the next reload
            if parts == ["radial"]:
                return view(lambda w: radial.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["timeline"]:
                from hydra.wiki.views import timelineview  # lazy: startup
                return view(lambda w: timelineview.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["graph"]:
                from hydra.wiki.views import graph  # lazy: startup
                return view(lambda w: graph.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["org"]:                                                            # the Org Chart: the Links cards, assembled (owner, 2026-11-27)
                return view(lambda w: orgchart.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["org", "classic"]:                                                 # the earlier Org Chart (Tree / Links), off the menu
                return view(lambda w: org.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts in (["map"], ["atlas"]):
                return view(lambda w: geomap.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts[0] == "geo" and len(parts) >= 2:      # the map's basemap, fonts, sprites and libraries
                from hydra.geo import basemap  # lazy: startup
                if parts[1] == "basemap" and len(parts) == 5 and parts[4].endswith(".mvt")                         and all(x.isdigit() for x in (parts[2], parts[3], parts[4][:-4])):
                    tile = basemap.store().tile(int(parts[2]), int(parts[3]), int(parts[4][:-4]))
                    return self._send(200, tile, "application/x-protobuf", cache=86400) if tile else self._send(204)
                if parts == ["geo", "atlas-style.json"]:    # the Atlas's style table: the installed package's over the built-in (geo/atlasstyle.py)
                    from hydra.geo import atlasstyle  # lazy: startup
                    return self._send(200, json.dumps(atlasstyle.for_map(wiki.root), separators=(",", ":")).encode(), "application/json")
                if parts[1] in ("entries", "cites", "inside", "at"):      # D10: the entries a drawing can be linked to; the Tools tab's card: an entry's kept sources, what a ring holds, what holds a point
                    from hydra.wiki.pages import geopost  # lazy: startup
                    qs = urllib.parse.parse_qs(url.query)
                    try:
                        got = (geopost.read_entries(wiki, (qs.get("q") or [""])[0], (qs.get("s") or [""])[0]) if parts[1] == "entries"
                               else geopost.read_at(wiki.root, (qs.get("point") or [""])[0]) if parts[1] == "at"
                               else geopost.read_cites(wiki, parts[2][:-5], (qs.get("q") or [""])[0]) if parts[1] == "cites" and len(parts) == 3 and parts[2].endswith(".json")
                               else geopost.read_inside(wiki, qs))
                        return self._send(200, json.dumps(got).encode(), "application/json")
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "register" and len(parts) == 3 and parts[2].endswith(".json"):
                    try:
                        got = register.store().display(parts[2][:-5])
                    except register.RegisterError:
                        got = None
                    return self._send(200, got, "application/json", etag='"' + hashlib.blake2b(got, digest_size=10).hexdigest() + '"', gzipped=True) if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "context" and len(parts) == 3 and parts[2].endswith(".json"):          # B4: a geographic-context layer of this archive's packages
                    got = packages.context_display(wiki.root, parts[2][:-5]) if wiki.root else None
                    got = json.dumps(got, separators=(",", ":")).encode() if got else None
                    return self._send(200, got, "application/json", etag='"' + hashlib.blake2b(got, digest_size=10).hexdigest() + '"') if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "layers" and len(parts) == 3 and parts[2].endswith(".json"):           # L1: an archive layer
                    got = glayers.read(wiki.root, parts[2][:-5]) if wiki.root else None
                    return self._send(200, json.dumps(got, separators=(",", ":")).encode(), "application/json") if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "atlas" and len(parts) == 5 and parts[4].endswith(".mvt") \
                        and all(x.isdigit() for x in (parts[2], parts[3], parts[4][:-4])):            # the Atlas's basemap, cut from the register
                    got = atlas.tile(register.store(), int(parts[2]), int(parts[3]), int(parts[4][:-4]))
                    return self._send(200, got, "application/x-protobuf", cache=86400, gzipped=True) if got else self._send(204)
                if parts[1] == "relief" and len(parts) == 5 and parts[4].endswith(".png")                         and all(x.isdigit() for x in (parts[2], parts[3], parts[4][:-4])):            # the shaded relief, cut from Natural Earth's raster (geo/relief.py)
                    from hydra.geo import relief  # lazy: startup
                    got = relief.tile(register.store().home / "relief", int(parts[2]), int(parts[3]), int(parts[4][:-4]))
                    try:
                        land = register.store().display("adm0")                            # the relief is held to the state shapes the map draws
                    except register.RegisterError:
                        land = None
                    got = relief.clip(got, land, int(parts[2]), int(parts[3]), int(parts[4][:-4])) if got and land else got
                    return self._send(200, got, "image/png", cache=86400) if got else self._send(204)
                if parts[1] == "imagery" and len(parts) == 5 and parts[4].endswith(".jpg")                         and all(x.isdigit() for x in (parts[2], parts[3], parts[4][:-4])):            # satellite tiles: kept as fetched, asked of the host only when picked
                    got = basemap.store().imagery(int(parts[2]), int(parts[3]), int(parts[4][:-4]))
                    return self._send(200, got, "image/jpeg", cache=86400) if got else self._send(204)
                if parts[1] == "glyphs" and len(parts) == 4:                                          # the labels' glyphs, shipped with hydra
                    return self._send(200, basemap.glyph(parts[2], parts[3]), "application/x-protobuf", cache=86400)
                if parts[1] == "aspects" and len(parts) == 3 and parts[2].endswith(".json"):          # D5
                    from hydra.wiki.pages import geopost  # lazy: startup
                    try:
                        return self._send(200, json.dumps(geopost.read_aspects(wiki.root, parts[2][:-5], geomap._geo(wiki))).encode(), "application/json")
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "shape":                                                               # D5
                    from hydra.wiki.pages import geopost  # lazy: startup
                    try:
                        return self._send(200, json.dumps(geopost.read_shape((urllib.parse.parse_qs(url.query).get("key") or [""])[0])).encode(), "application/json", cache=3600)
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "within":                                                              # D5
                    from hydra.wiki.pages import geopost  # lazy: startup
                    qs = urllib.parse.parse_qs(url.query)
                    try:
                        return self._send(200, json.dumps(geopost.read_within((qs.get("key") or [""])[0], (qs.get("q") or [""])[0])).encode(), "application/json")
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "find":                                                                # Labels > Browse
                    from hydra.wiki.labels import labgeo  # lazy: startup
                    qs = urllib.parse.parse_qs(url.query)
                    try:
                        return self._send(200, json.dumps(labgeo.find(*[(qs.get(k) or [""])[0] for k in ("key", "q", "skip", "level")])).encode(), "application/json")
                    except ValueError as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "cached.json":                                                         # Local Geocaching: the outline of what is kept, per zoom band
                    return self._send(200, json.dumps(basemap.store().cached(), separators=(",", ":")).encode(), "application/json")
                if parts[1] == "basemap.json":
                    return self._send(200, json.dumps(basemap.store().status()).encode(), "application/json")
                if parts[1] == "assets" and len(parts) > 2:
                    got = basemap.store().asset("/".join(parts[2:]))
                    return self._send(200, got[0], got[1], cache=86400) if got else self._send(404, b"", "text/plain")
                if parts[1] == "vendor" and len(parts) == 3 and parts[2] in geomap.mapvendor.FILES:
                    f = geomap.mapvendor.DIR / parts[2]
                    if f.is_file():
                        ctype = {".mjs": "text/javascript", ".js": "text/javascript", ".css": "text/css"}.get(f.suffix, "text/plain")
                        body = f.read_bytes()                 # third-party files under fixed names (modules import one another by them): kept, but asked about each time
                        return self._send(200, body, ctype, etag='"' + assets.digest(body) + '"')
                return self._send(404, b"", "text/plain")
            if parts[0] in ("e", "talk") and len(parts) == 2:
                code, body = wiki.status(parts[1])
                if code == 301:
                    return self._send(301, location=(L.page if parts[0] == "e" else L.talk)(body))
                if code == 404:
                    return html_(wiki.frame(L, "Not found", "<h1>Not found</h1>"), 404)
                if parts[0] == "talk":
                    return html_(wiki.render_talk(L, body))
                return html_(wiki.page_cache(body)) if code == 200 else html_(wiki.render_gone(L, body), 410)
            if parts[0] == "c" and len(parts) == 3 and parts[1] in views.CAT_LABEL:
                return html_(wiki.render_cat(L, parts[1], parts[2]))
            if parts[0] == "media" and len(parts) == 2:
                store = media_store                          # /media/<sha256>.<ext>, served through the media interface
                meta = store.head(parts[1])
                if not meta:                                 # B117: else a picture Retrieve kept from a Wikipedia article
                    store = wikipull.media_store(root)
                    meta = store.head(parts[1])
                if meta and meta.name == parts[1]:
                    tag = f'"{meta.key}"'                   # the hash is the tag: a portrait is asked for once and kept by the window
                    seen = tag in (self.headers.get("If-None-Match") or "") and not assets.dev()
                    return self._send(200, b"" if seen else store.get(meta.key), meta.type, etag=tag)
            return html_(wiki.frame(L, "Not found", "<h1>Not found</h1>"), 404)

        def _drain_body(self):                       # read the body once, whatever a handler then refuses: an unread body
            try:                                     # makes the client's socket reset when the early reply goes out
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            if 0 < n <= 64 * 2**20:
                self.rfile = io.BytesIO(self.rfile.read(n))
            elif n > 0:
                self.close_connection = True
                self.rfile = io.BytesIO(b"")

        def do_POST(self):                           # every POST that may write takes the archive's write lock, here once
            route = urllib.parse.urlsplit(self.path).path
            if route.startswith("/labelling"):
                small.clear()                         # a labelling write may add a type or a source
            self._drain_body()
            if route in ("/favorites/act", "/chat/log", "/chat/clear", "/settings/key", "/ui/settings.json", "/notifications/seen", "/geo/geocaching", "/documents/retrieve"):    # a reader preference in .hydra/ui, a chat line on this machine: not archive writes, no lock
                return self._do_post()
            if route.endswith("/preview") or route in ("/suggest/cast", "/labelling/source", "/bazaar/registry", "/bazaar/install"):
                return self._do_post()       # these read; the ones that fetch take the lock themselves, for the writing only
            try:
                with writelock.hold(root, _tasks.process_holder("wiki")):
                    return self._do_post()
            except writelock.Busy as exc:
                return self._send(409, json.dumps(exc.payload).encode(), "application/json")

        def _do_post(self):                          # the Review page's decisions: this machine only
            reply = lambda code, data: self._send(code, json.dumps(data).encode(), "application/json")
            route = urllib.parse.urlsplit(self.path).path
            if route in tasksview.POSTS:
                return self._tasks_post(route, reply)
            if route == "/ui/settings.json":                                             # a reader's interface choices: this machine, no `writable` needed
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= uiprefs.MAX_BODY:
                        raise ValueError("bad request")
                    return reply(200, uiprefs.update(wiki.root, json.loads(self.rfile.read(size))))
                except (ValueError, AttributeError, OSError) as exc:
                    return reply(400, {"error": str(exc)})
            if route == "/geo/geocaching":                                                  # Local Geocaching: this machine's map data, no `writable` needed
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= geocaching.MAX_BODY:
                        raise ValueError("bad request")
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict):
                        raise ValueError("bad request")
                    return reply(200, geocaching.post(data))
                except (ValueError, AttributeError, OSError, TypeError) as exc:
                    return reply(400, {"error": str(exc)})
            if route == "/notifications/seen":                                           # the reader opened a list (notifications.py): this machine, no `writable` needed
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= 1024:
                        raise ValueError("bad request")
                    kinds = json.loads(self.rfile.read(size)).get("types")
                    if not isinstance(kinds, list):
                        raise ValueError("bad request")
                    notifications.seen(wiki.root, [str(k) for k in kinds])
                    return reply(200, notifications.state(wiki.root, writable))
                except (ValueError, AttributeError, OSError) as exc:
                    return reply(400, {"error": str(exc)})
            if route == "/documents/retrieve":                                           # Retrieve on a Wikipedia source: the person's click only; kept on this machine
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= 1024:
                        raise ValueError("bad request")
                    return reply(200, documentspage.start(wiki, str(json.loads(self.rfile.read(size)).get("b") or "")))     # {job}: GET /documents/progress?job= follows it (B124)
                except wikipull.Error as exc:
                    return reply(502, {"error": str(exc)})
                except (ValueError, AttributeError, OSError) as exc:
                    return reply(400, {"error": str(exc)})
            if route == "/favorites/act":                                                # a reader's list: this machine, no `writable` needed
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= 4096:
                        raise ValueError("bad request")
                    return reply(200, {"ids": favorites.act(wiki.root, wiki.pages, json.loads(self.rfile.read(size)))})
                except (ValueError, AttributeError, OSError) as exc:
                    return reply(400, {"error": str(exc)})
            if route == "/settings/key":                                                 # CK1: a model's key goes to this machine's keystore, from this page only
                at = self.server.server_address[1]
                own = (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")
                ref = self.headers.get("Origin") or self.headers.get("Referer") or ""
                if (self.headers.get("X-Hydra-Review") != "1" or self.headers.get("Host") not in own
                        or urllib.parse.urlsplit(ref).netloc not in own):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= 4096:
                        raise ValueError("bad request")
                    data = json.loads(self.rfile.read(size))
                    name = data.get("name")
                    if name not in chatconf.key_names():
                        raise ValueError("No model uses that key")
                    if data.get("remove"):
                        secrets.unset(name)
                    else:
                        secrets.set(name, data.get("value"))
                    return reply(200, {"name": name, "present": secrets.has(name)})
                except (ValueError, AttributeError, OSError, TypeError, secrets.SecretsError) as exc:
                    return reply(400, {"error": str(exc)})
            if route in ("/chat/log", "/chat/attach", "/chat/clear"):                    # AK-chat: this machine's chat sessions; Attach copies one into the archive; Clear ends the session
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")
                        or (route == "/chat/attach" and not writable)):
                    return reply(403, {"error": "Not from this wiki"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 0 < size <= 16384:
                        raise ValueError("bad request")
                    data = json.loads(self.rfile.read(size))
                    if route == "/chat/log":
                        return reply(200, {"sid": chatstore.append(wiki.root, data.get("b"), data)})
                    if route == "/chat/clear":
                        return reply(200, {"closed": chatstore.close(wiki.root, data.get("b"))})
                    return reply(200, {"path": chatstore.attach(wiki.root, data.get("b"))})
                except (ValueError, AttributeError, OSError, TypeError) as exc:
                    return reply(400, {"error": str(exc)})
            if route in GEO_POSTS:                                                       # D5
                return self._geo_post(route, reply)
            if route in LAYER_POSTS:                                                     # L1
                return self._layer_post(route, reply)
            if route in LABEL_POSTS:                                                     # D9
                return self._label_post(route, reply)
            if route in ARCHIVE_POSTS:
                return self._archive_post(route, reply)
            if route.startswith("/bazaar/"):                                             # D12: one block
                return self._bazaar_post(route, reply)
            if route in ARTICLE_POSTS:
                return self._article_post(route, reply)
            if route in SUGGEST_POSTS:                                                   # D2: one block
                return self._suggest_post(route, reply)
            if route not in ("/review/answer", "/review/reset", "/symbology/set", "/symbology/upload", "/collections/act", "/entity/act"):
                return reply(404, {"error": "Not found"})
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"          # a header no other site can send
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take decisions"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= (400_000 if route == "/symbology/upload" else 64_000 if route == "/symbology/set" else 4096):
                    raise ValueError("that file is too big" if route == "/symbology/upload" else "bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("bad request")
                import hydra.wiki.pages.reviewqueue as reviewqueue, hydra.wiki.look.symbology as symbology, hydra.wiki.look.symrules as symrules  # lazy: startup
                with lock:
                    if route == "/entity/act":                       # the action button's quick changes (entityact.py)
                        from hydra.wiki.pages import entityact  # lazy: startup
                        try:
                            out = entityact.act(wiki.root, wiki, data)
                        except entityact.Refused as exc:
                            return reply(400, {"error": str(exc)})
                        reload()
                        return reply(200, {"ok": True, **out})
                    if route == "/collections/act":                  # the Collections page's side panel (collectionact.py)
                        try:
                            out = collectionact.act(wiki.root, data)
                        except collectionact.Refused as exc:
                            return reply(400, {"error": str(exc)})
                        if "said" in out:
                            reload()
                        return reply(200, {"ok": True, **out})
                    if route == "/review/reset":                     # the Review page's Reset (reviewreset.py); `preview` only counts
                        from hydra.wiki.pages import reviewreset  # lazy: startup
                        if data.get("preview") is True:
                            return reply(200, {"ok": True, "count": len(reviewreset.keys(wiki.root))})
                        count = reviewreset.reset(wiki.root)
                        reload()
                        return reply(200, {"ok": True, "count": count, "cards": reviewqueue.cards(wiki.root), "done": reviewqueue.decided(wiki.root)})
                    if route == "/symbology/upload":                  # a dropped .svg / .png becomes the entry's own icon
                        import base64
                        try:
                            raw = base64.b64decode(str(data.get("data") or ""), validate=True)
                        except ValueError:
                            raise ValueError("that file could not be read")
                        out = {"ok": True, "icon": symbology.upload(wiki.root, data.get("file"), data.get("key"), data.get("name"), raw)}
                        if data.get("path"):                          # a rule that exists: set its icon now; a new one keeps it in its draft
                            out["said"] = symrules.set_(wiki.root, data["file"], data["key"], data["path"], out["icon"])
                        reload()
                        out["model"] = symbology.model(wiki)
                    elif route == "/symbology/set":
                        act = data.get("act") or "set"             # set (the keys), override (copy the default), revert (the last change back)
                        if act == "override":
                            said = symrules.override(wiki.root, data.get("file"), data.get("key"))
                        elif act == "revert":
                            said = symrules.revert(wiki.root, data.get("file"))
                        else:
                            said = symrules.set_(wiki.root, data.get("file"), data.get("key"), data.get("path", ""), data.get("value"))
                        reload()
                        out = {"ok": True, "said": said, "model": symbology.model(wiki)}
                    else:                                            # the answer is written now; its rebuild runs behind the reader (reviewjob.py)
                        got = review_jobs().answer(data.get("key"), data.get("choice"))
                        if got.pop("reload", False):
                            threading.Thread(target=reload_now, name="hydra-review-reload", daemon=True).start()
                        out = {"ok": True, **got}                    # the queue comes from /review/state, once the page asks
                return reply(200, out)
            except (ValueError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(exc).removeprefix("hydra: ")})

        # ---- D9: the Labelling page previews and applies (one block) ----
        def _label_post(self, route, reply):
            from hydra.wiki.labels import labelling  # lazy: startup
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536))     # read it, so the client is not cut off
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 320 * 1024:                     # a drawn shape rides along (geopost's own limit)
                    raise labels.LabelError("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise labels.LabelError("bad request")
                if route == "/labelling/source":                  # L7: keep a web page as a source, then cite it
                    out = labelling.add_source(wiki.root, data)       # fetches first, takes the write lock only to write
                    with lock:
                        reload()
                    return reply(200, {"ok": True, **out})
                if route == "/labelling/new":                     # LV5-N: make an entity (labnew.create), one history step
                    from hydra.wiki.labels import labnew  # lazy: startup
                    with lock:
                        out = labnew.create(wiki.root, data)
                        reload()
                    return reply(200, {"ok": True, **out})
                with lock:
                    if route == "/labelling/preview":
                        return reply(200, {"ok": True, **labelling.preview(wiki.root, data)})
                    out = labelling.apply(wiki.root, data)
                    reload()
                return reply(200, {"ok": True, **out})
            except (labels.LabelError, ValueError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(getattr(exc, "code", None) if isinstance(exc, SystemExit) else exc).removeprefix("hydra: ")})
            except Exception as exc:                          # a failed Wikidata call, a record the checks refused
                return reply(400, {"error": str(exc).removeprefix("hydra: ")[:300]})

        # ---- D5: the Atlas card writes one aspect of an entry (one block) ----
        def _geo_post(self, route, reply):
            from hydra.wiki.pages import geopost  # lazy: startup
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= (320 * 1024 if route in ("/geo/draw", "/geo/redraw") else 64 * 1024 if route == "/geo/site" else 4096):
                    raise geopost.Refused("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise geopost.Refused("bad request")
                act = {"/geo/site": geopost.site, "/geo/primary": geopost.primary, "/geo/draw": geopost.draw,
                       "/geo/redraw": geopost.redraw, "/geo/repoint": geopost.repoint}[route]
                for attempt in (0, 1):                  # a file busy for a moment (a build, a sync) is tried once more
                    try:
                        with lock:
                            out = act(wiki.root, data)
                            if data.get("confirm"):
                                reload()
                        break
                    except OSError:
                        if attempt:
                            raise
                        time.sleep(0.4)
                return reply(200, out)
            except (geopost.Refused, ValueError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(exc).removeprefix("hydra: ")})

        # ---- L1: archive layers on the Atlas (one block) ----
        def _layer_post(self, route, reply):
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= glayers.MAX_BYTES + 64 * 1024:
                    raise glayers.Refused(f"The file is over {glayers.MAX_BYTES // 2**20} MB." if size else "bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise glayers.Refused("bad request")
                with lock:
                    if route == "/geo/layer/add":
                        out = glayers.add(wiki.root, data.get("geojson"), data.get("name"), data.get("attribution"), data.get("licence"))
                    else:
                        out = {"removed": glayers.remove(wiki.root, str(data.get("id") or ""))}
                    reload()
                return reply(200, {"ok": True, **out})
            except (glayers.Refused, ValueError, OSError) as exc:
                return reply(400, {"error": str(exc)})

        # ---- D6, D7: the archive's own settings and an entry's photo (one block) ----
        def _archive_post(self, route, reply):
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 2 * ac.MAX_BYTES + 2 * 2**20:
                    raise ac.Refused("The file is too large.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ac.Refused("bad request")
                img = lambda k: (base64.b64decode(str(data[k]).split(",", 1)[-1]) if data.get(k) else None)
                img_of = lambda d, k: (base64.b64decode(str(d[k]).split(",", 1)[-1]) if isinstance(d, dict) and d.get(k) else None)
                root_ = wiki.root
                with lock:
                    if route == "/archive/text":
                        ac.set_name(root_, data.get("name"))
                        ac.set_header(root_, data.get("title"), data.get("sub"))
                        ac.rebuild(root_)
                    elif route == "/archive/save":                      # D15: the whole Archive page, one history step
                        lg, cd, art = data.get("logo"), data.get("card"), data.get("art")
                        fl = data.get("fields") or {}
                        renamed = fl.get("name") is not None and ac._clean(fl["name"], 80) != ac.read(root_)["name"]
                        again = ac.save(root_, data.get("fields") or {},
                                        "clear" if lg == "clear" else ((img_of(lg, "png") or b"", img_of(lg, "original")) if lg else None),
                                        "clear" if cd == "clear" else ({"image": img_of(cd, "image"), "focus": cd.get("focus"),
                                                                        "title_over": cd.get("title_over")} if cd else None),
                                        art=("clear" if art == "clear" else img("art")) if art else None)
                        if again:                                       # a header alone moves no place: the located places stay
                            ac.rebuild(root_, places_unchanged=not renamed)
                    elif route == "/archive/logo":
                        ac.set_logo(root_, img("png") or b"", img("original"))
                    elif route == "/archive/card":
                        ac.set_card(root_, img("image"), data.get("focus") or (50, 50), data.get("title_over"))
                    elif route == "/archive/clear":
                        {"logo": ac.clear_logo, "card": ac.clear_card}[data.get("what")](root_)
                    else:                                               # /photo
                        page = wiki.pages.get(str(data.get("body") or ""))
                        if not page:
                            raise ac.Refused("No such entry.")
                        mine = [m.split("/", 1)[1] for m in page.get("members") or () if m.startswith("self/")]   # this archive's records of it
                        ac.add_photo(root_, page["schema"], page["title"], img("image") or b"",
                                     str(data.get("kind") or ac.upload_kind(page["schema"])), mine)
                        ac.rebuild(root_, places_unchanged=True)
                    reload()
                return reply(200, {"ok": True})
            except (ac.Refused, ValueError, KeyError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(exc).removeprefix("hydra: ")})

        # ---- D11: an entry's article sections (one block) ----
        def _article_post(self, route, reply):
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= articles.MAX_TEXT * 4 + 4096:
                    raise articles.Refused("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise articles.Refused("bad request")
                body, root_ = str(data.get("body") or ""), wiki.root
                if body not in wiki.pages:
                    raise articles.Refused("No such entry.")
                sid = str(data.get("id") or "")
                with lock:
                    if route == "/article/preview":
                        return reply(200, {"ok": True, "html": articleview.markdown(
                            str(data.get("text") or "")[:articles.MAX_TEXT], articleview.Notes(wiki, Links(static=False), wiki.pages[body]).mark)})
                    if route == "/article/add":
                        articles.add(root_, body, data.get("heading"), data.get("text"))
                    elif route == "/article/edit":
                        articles.edit(root_, body, sid, data.get("heading"), data.get("text"))
                    elif route == "/article/move":
                        articles.move(root_, body, sid, -1 if int(data.get("delta") or 0) < 0 else 1)
                    else:
                        articles.delete(root_, body, sid)
                return reply(200, {"ok": True})
            except (articles.Refused, ValueError, KeyError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(exc).removeprefix("hydra: ")})

        # ---- D2: the Suggestions panel (one block) ----
        def _suggest_post(self, route, reply):
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 8192:
                    raise ValueError("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("bad request")
                body, sid = str(data.get("body") or ""), str(data.get("id") or "")
                if body not in wiki.pages:
                    raise ValueError("No such entry.")
                if route == "/suggest/cast":                  # a probe may ask an outside source: only here, only on this click
                    return reply(200, {"ok": True, **sv.view(wiki.root, body, sid, str(data.get("query") or "") or None)})
                if route == "/suggest/preview":               # D18: what Delete or Reset would do, before it is asked
                    return reply(200, {"ok": True, **sv.preview(wiki.root, body, str(data.get("op") or ""), sid, data.get("forget") is not False)})
                with lock:
                    if route == "/suggest/apply":
                        out = sv.apply(wiki.root, body, sid, data.get("picks") if isinstance(data.get("picks"), dict) else {})
                    elif route == "/suggest/hide":
                        out = sv.hide(wiki.root, body, sid, data.get("on") is not False)
                    elif route == "/suggest/delete":
                        out = sv.delete(wiki.root, body, sid)
                    elif route == "/suggest/reset":
                        out = sv.reset(wiki.root, body)
                    elif route == "/suggest/purge":
                        out = sv.purge(wiki.root, body, data.get("forget") is not False)
                    else:
                        out = sv.dismiss(wiki.root, body, sid)
                    reload()
                return reply(200, {"ok": True, "said": out if isinstance(out, (dict, list, str)) else str(out)})
            except (Exception, SystemExit) as exc:        # a probe's network failure is a message, not a crash
                return reply(400, {"error": str(getattr(exc, "code", None) if isinstance(exc, SystemExit) else exc).removeprefix("hydra: ")})

        # ---- B-sessions: the Tasks page's Release, previewed first ----
        def _tasks_post(self, route, reply):
            at = self.server.server_address[1]
            reads = route in ("/tasks/launch/preview", "/tasks/trace/preview")      # these only read: the command a recipe would run, a task's trace
            if ((not writable and not reads) or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 4096:
                    raise ValueError("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("bad request")
                tid = str(data.get("id") or "")
                if route == "/tasks/launch/preview":
                    return reply(200, tasksview.launch(wiki.root, data))
                if route == "/tasks/trace/preview":
                    return reply(200, tasksview.trace(wiki.root, tid))
                if route == "/tasks/preview":
                    return reply(200, tasksview.preview(wiki.root, tid))
                with lock:
                    out = tasksview.release(wiki.root, tid)
                return reply(200, out)
            except (_tasks.TaskError, ValueError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(getattr(exc, "code", None) if isinstance(exc, SystemExit) else exc).removeprefix("hydra: ")})

        # ---- D12: the Bazaar's previews and installs (one block) ----
        def _bazaar_post(self, route, reply):
            at = self.server.server_address[1]
            if (route not in bazaar.POSTS or not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= (bazaar.COVER_POST if route == "/bazaar/cover" else 4096):
                    raise ValueError("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("bad request")
                with lock:
                    out = bazaar.act(wiki.root, route, data)
                    if route in ("/bazaar/install", "/bazaar/remove"):
                        reload()
                return reply(200, out)
            except (pk.PackageError, ValueError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(exc).removeprefix("hydra: ")})

        def log_message(self, fmt, *args):
            pass

    class Server(ThreadingHTTPServer):
        closed = False

        def server_close(self):                       # the archive's kept values go with its last server
            super().server_close()
            if not self.closed:
                self.closed = True
                gencache.release(root)
                gworker.disable()

    try:
        httpd = Server((host, port), Handler)
    except BaseException:
        gencache.release(root)
        gworker.disable()
        raise
    def reload_now():                                # the desktop swaps in a build made behind the reader (P6)
        with lock:
            reload()
    httpd.reload_now = reload_now
    httpd.current = lambda: wiki
    served.append(httpd.server_port)
    warm_up(httpd.server_port)
    return httpd, wiki
