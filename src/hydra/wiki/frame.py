"""wiki/frame.py — `Frame`: the page around every page. The rail (its groups, icons and the page you are on), the brand,
the stylesheet's address, the head and the scripts, the banners under a title, the state and flag words, the Selected
card's data, and the link to another entry. `Wiki` (site.py) takes it as a mixin: every page is drawn inside
`self.frame(...)`.
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
from pathlib import Path

from hydra.schema import dates, loader as hschema
from hydra.archive import layout
from hydra.universe import layer as U
from hydra.wiki.views import facts as wfacts, pagectx
from hydra.wiki.pages import archiveconf, doctrace
from hydra.wiki.look import assets, flags, icons, rarity
from hydra.wiki.links import Links

e = html.escape


# Moving between pages fades; the opt-in must be inline: in wiki.css it can arrive after the page is first revealed, and the
# browser then skips the fade ("ViewTransition opt-in disabled"). The menu column stays where it is.
# B5: the icon of each rail entry (Tabler outline, or Lucide where it already shipped), shown when a group is switched to icons
RAIL_ICON = {"Collections": "tabler-folders", "Timeline": "timeline", "Org Chart": "sitemap", "Financial": "tabler-chart-sankey", "Graph": "affiliate",
             "Atlas": "map-2", "Rolodex": "tabler-address-book", "Messaging": "tabler-mailbox", "Sources": "tabler-book-2", "Bazaar": "building-store",
             "Documents": "tabler-files", "Review": "tabler-eye-check", "Labels": "tabler-highlight", "Symbology": "icons", "Tasks": "list-check",
             "History": "history"}


# The live wiki's pages: a link the reader rests on (about 200 ms) is drawn in the background (Chromium's speculation
# rules; the desktop's WebView2 is Chromium), so the click shows it at once. Only the wiki's own pages: never the map's
# files, media, downloads, a new tab, or anything marked `no-prerender`.
PRERENDER = ('<script type=speculationrules>' + json.dumps({"prerender": [{"where": {"and": [
    {"href_matches": "/*"},
    {"not": {"href_matches": "/(geo|media|theme|card|_desktop|export|download|bazaar|photo|archive)/*"}},
    {"not": {"selector_matches": "[download], [target=_blank], .no-prerender"}}]}, "eagerness": "moderate"}]})
    + '</script>')
# B64: the top bar, the menu column and the embedded rail stay still while only the page fades. Each has its own name and its group,
# old and new images do not animate (the old one stays until the new page's own is there: the bar and rail are mounted by scripts,
# a moment after the first paint, so on the new page they can be missing at the swap, and a hidden old image blinked the bar out).
STILL = ("menu", "hydra-windowbar", "hydra-scroll-fade", "hydra-act")
VT = ("@view-transition{navigation:auto}header.site{view-transition-name:menu}#hydra-act{view-transition-name:hydra-act}"
      + "".join(f"::view-transition-group({n}),::view-transition-old({n}),::view-transition-new({n}){{animation:none;mix-blend-mode:normal}}" for n in STILL) +
      "::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation-duration:.12s}"
      "@media (prefers-reduced-motion:reduce){::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none}}")

# the reader's own theme (Settings), laid over the archive's: its variables come from /theme/<name>.css. A theme
# with one mode only (a VS Code theme) sets the mode too, so the map draws the right basemap under it.
THEME_PICK = ("<script>try{var t=hydraPrefs.get('hydra-theme'),m=hydraPrefs.get('hydra-theme-mode');"
              "if(t){document.write('<link rel=stylesheet id=hydra-theme href=\"/theme/'+encodeURIComponent(t)+'.css\">');"
              "document.documentElement.setAttribute('data-theme',t);if(m)document.documentElement.setAttribute('data-mode',m)}}catch(e){}</script>")


class Frame:
    def banners(self, L: Links, p) -> str:
        """Cleanup banners, as Wikipedia's: no sources; facts that cannot all be true."""
        out = []
        if not any(ci["docs"] or ci["urls"] for ci in p["citations"]):
            out.append("<div class='banner cite m-only'><b>This entity cites no sources.</b> Its records name no document "
                       "and no link; add a source to them so a reader can check it.</div>")
        msgs = list(dict.fromkeys(m for ci in p["citations"] if ci["member"] == U.SELF
                                  for m in self.facts.get(ci["record"], ())))
        if msgs:
            out.append("<div class='banner facts m-only'><b>Facts on this entity cannot all be true.</b> Check them "
                       "against the sources:<ul>" + "".join(f"<li>{e(m)}</li>" for m in msgs) + "</ul></div>")
        return "".join(out)

    def brand(self) -> tuple[str, str]:
        """(name, subtitle) the site shows: wiki.yaml `title:` — text, or {text, sub} — else the archive's title."""
        tconf = self.conf.get("title")
        if isinstance(tconf, dict):
            return tconf.get("text") or self.report["title"], tconf.get("sub") or ""
        return tconf or self.report["title"], ""

    def brand_file(self, name: str) -> str:
        """D6: the stamp of a file in .hydra/resources/brand/ (for a cache-busting address), "" when it is not there."""
        f = Path(self.root) / layout.RESOURCES_DIR / "brand" / name
        return str(f.stat().st_mtime_ns // 1000) if f.is_file() else ""

    sheet_of = None                          # serve() sets it: a function -> the stylesheet's bytes (theme variables + wiki.css)

    def sheet_href(self, L: Links) -> str:
        """The stylesheet's address: a hashed, year-cached file on the live wiki, the written wiki.css in the static site."""
        if L.static or not self.sheet_of:
            return L.asset("wiki.css")
        data = self.sheet_of()
        h = assets.digest(data)
        if len(assets.SHEETS) > 40:
            assets.SHEETS.clear()
        assets.SHEETS[h] = data
        return f"/a/wiki.{h}.css"

    def frame(self, L: Links, title: str, inner: str, extra_head: str = "") -> str:
        live = not L.static

        def group(head: str, links) -> str:
            """A heading button and its entries, once as a text list and once as icon buttons (the rail's choice, per group, picks which shows).
            A link is (title, url, class); `soon(title, what)` is a planned page: grayed out, no link."""
            items, tiles = [], []
            for ln in links:
                if ln[0] == "~":
                    if live:
                        items.append(f"<span class=soon aria-disabled=true title='Planned: {e(ln[2])}'>{ln[1]}<i>Soon</i></span>")
                        tiles.append(f"<span class=soon aria-disabled=true data-tip='Planned: {e(ln[2])}'>{icons.svg(self.root, RAIL_ICON.get(ln[1], 'circle-dashed'), 17)}<span class=tl>{ln[1]}</span></span>")
                    continue
                t, u, c = ln
                if u:
                    cur = " aria-current=page" if t == title or t == "Graph" and title == "Radial" or t == "Timeline" and title in ("Years", "Timeline")                         or t == "History" and title == "Maintenance" else ""
                    items.append(f"<a href='{e(u)}'{' class=' + c if c else ''}{cur}>{t}</a>")
                    tiles.append(f"<a href='{e(u)}' data-tip='{t}' aria-label='{t}'{cur}>{icons.svg(self.root, RAIL_ICON.get(t, 'circle-dashed'), 17)}<span class=tl>{t}</span></a>")
            if not items:
                return ""
            key = re.sub(r"[^a-z]+", "-", head.lower()).strip("-")
            return (f"<div class=navgroup data-g='{key}'><h2><button class=rg type=button data-g='{key}' aria-pressed=false onclick='hydraRail(this)'>{head}</button></h2>"
                    f"<script>hydraRailGroup(document.currentScript.parentNode)</script>"
                    f"<div class=rl>{''.join(items)}</div><div class=ri>{''.join(tiles)}</div></div>")
        soon = lambda name, what: ("~", name, what)
        # grouped by what a reader is doing; the grayed entries are planned (docs/plans), not yet built
        quick = "".join(                                                     # R3-rail: Main Page, Browse, Random Page as icon buttons
            f"<a href='{e(u)}' data-tip='{t}' aria-label='{t}'{' aria-current=page' if title == t else ''}>{icons.svg(self.root, ic, 17)}</a>"
            for t, u, ic in (("Main Page", L.home(), "house"), ("Browse", live and "/browse", "library"),
                             ("Random Page", live and "/random", "shuffle")) if u)
        # the work on the material first, then the charts drawn from it, then the archive's own upkeep (owner, 2026-11-19)
        nav = (group("Notebook", [("Collections", live and "/collections", ""), ("Sources", live and "/sources", ""),
                                  ("Rolodex", live and "/domains", ""),
                                  ("Review", live and "/review", "review"), ("Labels", live and "/labelling", ""),
                                  ("Documents", live and "/documents", ""),
                                  soon("Messaging", "letters and other correspondence, with their text and the original PDF")])
               + group("Charts", [("Timeline", L.timeline() or (self.years and L.years()), ""),
                                  ("Org Chart", (self.listed if live else self.on_org) and L.org(), ""),   # live: the cards (orgchart.py); static: the classic chart
                                  soon("Financial", "money, stakes and payments drawn as flows between holders"),
                                  ("Graph", self.listed and L.chart(), ""),
                                  ("Atlas", L.map(), "") if live else soon("Atlas", "where entities are, over a basemap")])
               + group("Archive", [("Symbology", live and "/symbology", ""),
                                   ("Bazaar", live and "/bazaar", ""),
                                   ("History", L.changes() or live and "/maintenance", "")]))   # rail-fit: History and Maintenance are one entry
        ttext, tsub = self.brand()
        logo = self.brand_file("logo.png")                                  # D6: the rail image, when the archive has one
        edit = not L.static and self.writable                                # the footer's cog opens the Archive page on a live, writable wiki
        ri = self.conf.get("rail_image")
        circle = isinstance(ri, dict) and ri.get("shape") == "circle"
        tv = archiveconf.title_vars(self.conf.get("title_style"))              # R4-rail: the title's type, through CSS variables
        shade = archiveconf._shade(ri)                                         # B46: the rail's bookmark: a header of fixed size, shaded, with the icon and name
        art = archiveconf._art(self.root, ri)
        bar = (f"<div class='bar bm{' art' if art else ''}{' sub' if tsub else ''}' data-shade={shade}>"
               + (f"<img class=bm-art src='{L.asset('brand/' + art)}?v={self.brand_file(art)}' alt=''>" if art else ""))
        brand = (f"<a class='brand withlogo{'' if logo else ' emblem'}{' round' if logo and circle else ''}' href='{L.home()}'"
                 + (f" style='{tv}'" if tv else "") + ">"
                 + (f"<img class=logo src='{L.asset('brand/logo.png')}?v={logo}' alt=''>" if logo else
                    f"<span class='logo emblem' aria-hidden=true>{icons.svg(self.root, icons.EMBLEM, 40)}</span>")   # AN1: no logo: Hydra's tome tile
                 + ("" if logo else f"<span class=mono aria-hidden=true>{icons.svg(self.root, icons.EMBLEM, 20)}</span>")   # the folded rail's mark: the tome emblem until the archive has a logo
                 + f"<span class=bt><b title='{e(ttext)}'>{e(ttext)}</b>" + (f"<i>{e(tsub)}</i>" if tsub else "") + "</span></a>")
        menu = ("<button class=menu type=button aria-label=Menu aria-expanded=false aria-controls=site "
                "onclick=\"var h=document.getElementById('site');this.setAttribute('aria-expanded',h.classList.toggle('open'))\">"
                "<span></span></button>")
        fold = ("<button class=fold type=button onclick='hydraFold(this)' data-tip='Fold the rail' aria-label='Fold the rail' aria-pressed=false>"
                f"<span class=to-thin>{icons.svg(self.root, 'panel-left-close', 17)}</span>"
                f"<span class=to-wide>{icons.svg(self.root, 'panel-left-open', 17)}</span></button>")
        tools = ("<div class=tools><div class=row>" + fold                       # R4-rail: the fold, Archive settings (live, writable) and Settings
                 + (f"<a class=cog href='/settings/archive' data-tip='Archive settings' aria-label='Archive settings'>{icons.svg(self.root, 'book-cog', 17)}</a>" if edit else "")
                 + (f"<a href='/settings' data-tip='Settings' aria-label='Settings'{' aria-current=page' if title == 'Settings' else ''}>{icons.svg(self.root, 'sliders-horizontal', 17)}</a>" if live else "")
                 + "</div></div>")
        return (f"<!DOCTYPE html><html lang=en data-flag='{flags.SETTING}'><head><meta charset=utf-8>"
                f"<meta name=viewport content='width=device-width,initial-scale=1'>"
                f"<title>{e(title)} · {e(self.report['title'])}</title>"
                f"<style>{VT}</style><link rel=stylesheet href='{self.sheet_href(L)}'>{assets.sheet('minirail.css')}"       # render-blocking, in <head>: no page paints unstyled
                f"{'' if L.static else '<script src=/ui/settings.js></script>'}<script>{assets.script('prefs.js')}</script>"      # the reader's saved choices, before any script reads one
                f"<script>{assets.script('mode.js')}</script><script>{assets.script('rail.js')}</script>"    # small, and must run before the first paint
                f"{'' if L.static else THEME_PICK + PRERENDER}{assets.tag('minirail.js')}{assets.tag('act.js')}{'' if L.static else assets.tag('notify.js')}{assets.tag('zoom.js')}{assets.tag('cardcfg.js')}{assets.tag('hidelinks.js')}{assets.tag('offsite.js')}{assets.tag('menutop.js')}{assets.tag('scrollline.js')}{assets.tag('portraitlag.js')}{assets.tag('tooltip.js')}{'' if L.static else assets.tag('taskbar.js') + assets.tag('windowbar.js')}"
                f"{extra_head}</head><body>"
                f"<header class=site id=site>{bar}{brand}{menu}</div>"
                f"<form class=find action='{L.search()}' role=search><button class=find-ic type=button data-tip=Search aria-label=Search onclick='hydraFind(this)'>{icons.svg(self.root, 'search', 17)}</button>"
                "<input name=q type=search placeholder='Search...' aria-label=Search title='Press / to search'></form>"
                f"<div class=quick role=navigation aria-label='Main links'>{quick}</div>"
                f"<nav aria-label=Site>{nav}</nav>{tools}</header>"
                f"<div class=page><main>{inner}</main>"
                f"</div></body></html>")

    STATE = {"c": ("Unreviewed", "a draft id: it can still change when records are added"),
             "p": ("Published", "this address is kept from now on"),
             "d": ("Reviewed", "a person decided which records this entity is made of")}
    FLAG = {"stale": "needs re-review", "conflict": "sources disagree", "redirected": "merged",
            "orphaned": "records gone"}
    FLAG_WHY = {"stale": "a decision about this entity was made on different records than it holds now",
                "conflict": "its sources disagree about a value", "orphaned": "no member holds its records any more"}

    CARD_SKIP = {"fileName", "mimeType", "contentHash", "fileSize", "processingAgent", "geometry", "sourceUrl",
                 "retrievedAt", "keywords", "precision", "summary", "indexText"}

    def card(self, L: Links, body: str) -> dict | None:
        """What a view's Selected card shows of an entry beyond the view's own data: its portrait (or logo) and
        every filled row of its infobox, as text and links. GET /card/<body>.json."""
        p = self.pages.get(body)
        if not p:
            return None
        no_wd = pagectx.reader_hides(self.root, "wikidata")
        lead = [v for v in p.get("lead") or () if str(v).strip() and not (no_wd and v in (p.get("lead_wd") or ()))]
        facts = [[lab, [[str(v), None] for v in vs]] for lab, vs in
                 (("Name", [p.get("title")]), ("Aliases", p.get("aliases") or ())) if any(str(v or "").strip() for v in vs)]    # B148: every filled property, name first
        pdefs = hschema.resolve(p["schema"])["props"] if p.get("schema") in hschema.SCHEMA else {}
        for row in p.get("infobox") or ():
            if row["prop"] in self.CARD_SKIP or not row.get("values"):
                continue
            vals = []
            kind = pagectx.STD.kind_of(p.get("schema") or "", row["prop"], (pdefs.get(row["prop"]) or {}).get("type") or row.get("type"))
            for v in [v for v in row["values"] if not (no_wd and pagectx.from_wikidata(p, v.get("cites")))]:     # B98: Wikidata enrichments hidden
                if v.get("h") and v["h"] in self.pages:
                    vals.append([self.title(v["h"]), v["h"]])
                elif v.get("value") not in (None, "") and str(v["value"]).strip():
                    raw = str(v["value"])
                    if kind == "country":                  # a flag and the country's name, as the infobox shows it
                        vals.append([pagectx.country(raw), None, pagectx.country_html(raw)])
                    elif kind:
                        vals.append([pagectx.coded(kind, raw), None])
                    else:
                        vals.append([dates.show(raw, v.get("approx")) if row.get("type") == "date" else raw, None])
            if vals:
                facts.append([row.get("label") or row["prop"], vals])
        for lab, vs in (("Description", lead), ("Notes", [n for n in p.get("notes") or () if str(n).strip()])):
            if vs:
                facts.append([lab, [[" ".join(str(v).strip() for v in vs), None]]])      # text: one value, the client cuts it to two lines
        img = pagectx.images(p, small=False)
        r = rarity.of(self, body)
        try:
            trace = doctrace.of_entity(self, body)
        except Exception:
            trace = []
        return {"trace": trace, "facts": facts, "img": L.asset(img[0]["path"]) if img else None, "groups": self._card_groups(L, body, p),
                "fx": wfacts.of(self, body), **({"rar": rarity.mark(self, r, 18), "rline": rarity.said(self, p, r)} if r else {})}

    def _card_groups(self, L: Links, body: str, p: dict) -> list[dict]:
        """BD4: the entry's relations for the Selected card of every view, grouped by what the other end is called
        (Occupancy, Mother, Father...): [{label, t: link type, colour, rows: [{b, t, s, href}]}]."""
        colours = {str(k): str(v) for k, v in (self.conf.get("link_colours") or {}).items()}
        by: dict = {}
        for r in p.get("relations") or ():
            o = r.get("other")
            if not o or o == body or o not in self.pages:
                continue
            label = r.get("verb") or r["edge"]
            g = by.setdefault((r["edge"], label), {"label": label, "t": r["edge"], "colour": colours.get(r["edge"]), "rows": []})
            if all(x["b"] != o for x in g["rows"]):
                g["rows"].append({"b": o, "t": self.title(o), "s": self.pages[o]["schema"], "href": L.page(o)})
        for g in by.values():
            g["rows"].sort(key=lambda x: x["t"].lower())
        return list(by.values())

    def a(self, L: Links, body) -> str:
        """A link to a page. `body` may also be a relation end or a value that names no page:
        a stub is a red link (a name with no record yet), an unresolved name is marked."""
        if isinstance(body, dict):
            if body.get("other") or body.get("h"):
                return self.a(L, body.get("other") or body.get("h"))
            name = body.get("name") or body.get("value") or ""
            if body.get("red"):
                return (f"<a class=new title='no record yet: graduate it with hydra-ctl stubs graduate' "
                        f"href='{L.search()}?q={urllib.parse.quote(name)}'>{e(name)}</a>")
            return f"<span class=unresolved title='names several records, or none: review it'>{e(name)}</span>"
        if body not in self.pages:               # not emitted (a state left out): its name, no link
            return f"<span>{e(self.title(body))}</span>"
        if body not in self.listed:              # context (scope.yaml): named, not linked
            return f"<span title='outside this archive&#39;s scope'>{e(self.title(body))}</span>"
        return f"<a href='{L.page(body)}'>{e(self.title(body))}</a>"

    @staticmethod
    def sup(ns) -> str:
        return "".join(f"<sup><a href='#cite-{n}'>[{n}]</a></sup>" for n in ns)

    @staticmethod
    def stack(w: int, o: int, n: int, cls: str = "") -> str:
        """A bar of records: resting on Wikipedia alone, on other sources, on none."""
        t = (w + o + n) or 1
        seg = lambda k, v, label: f"<i class={k} style='width:{v / t * 100:.2f}%' title='{label}: {v:,}'></i>" if v else ""
        return f"<span class='stack {cls}'>{seg('w', w, 'Wikipedia only')}{seg('o', o, 'Other sources')}{seg('n', n, 'No source')}</span>"
