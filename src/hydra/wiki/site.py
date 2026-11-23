"""site.py — a small Wikipedia-shaped reader over `universe/.parsed/`.

    serve   a local preview (stdlib http.server), searching server side
    site    static HTML: one file per H, plus a search page that reads search.json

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
import difflib
import gzip
import hashlib
import html
import io
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
from collections import Counter, defaultdict
from functools import cached_property, lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hydra.identity import types as htypes

from hydra import collmeta, dates, layout, schema as hschema
from hydra.universe import hid
from hydra.universe import layer as U
from hydra.wiki import assets, badges, chips, declared, deals, favorites, flags, geomap, icons, idents, landing, panel, readers, roles, tasksview, themes, uiprefs, views, visuals  # noqa: F401  (deals, idents add sections and rows)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", html.unescape(text).lower()).strip("-")


def _plural(word: str) -> str:
    """An English plural for a section or verb: "Family" -> "Families", "member of" -> "members"."""
    w = word.strip()
    if w.endswith(("s", "x", "z", "ch", "sh")):
        return w + "es"
    return w[:-1] + "ies" if w.endswith("y") and len(w) > 1 and w[-2] not in "aeiou" else w + "s"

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

# A theme is colours and a few shapes. Body text is always `ink`: colour is for links (close to the ink),
# for small accents (icons, bars, chips) and for the header, never for ordinary text.
_SANS = "system-ui,-apple-system,'Segoe UI',sans-serif"
_CLASSIC = {"panel": "var(--soft)", "accent": "var(--link)", "accent2": "var(--warnline)", "headink": "var(--ink)",
            "radius": "4px", "shadow": "none", "serif": "var(--sans)", "sans": _SANS, "tint": "var(--head)",
            "th": "var(--head)"}
# `th`: the light surface of table headers, bars and bands (not the header: in dune that one is dark)
_SHORE = {"accent": "#c87a4f", "accent2": "#e89b68", "red": "#b2452b", "radius": "12px", "sans": _SANS, "th": "var(--soft)",
          "serif": "var(--sans)"}
THEMES = {
    "shore": {**_SHORE, "bg": "#fbf8f5", "ink": "#1d2624", "muted": "#6b7471", "line": "#e7dcd4", "soft": "#f6efe9",
              "head": "#ffffff", "headink": "#1d2624", "link": "#0f4a44", "visited": "#2a6560", "warn": "#fbeee4",
              "warnline": "#d98a58", "chip": "#eef2f4", "chip_c": "#f9e2d2", "chip_d": "#dcebe8", "input": "#ffffff",
              "panel": "#ffffff", "tint": "#f9ece4", "shadow": "0 1px 2px rgba(15,74,68,.05),0 4px 14px rgba(15,74,68,.04)"},
    "dune": {**_SHORE, "bg": "#f6ede7", "ink": "#22201d", "muted": "#74675f", "line": "#e6d2c6", "soft": "#f1e3da",
             "head": "#fffaf7", "headink": "#22201d", "link": "#1b5e52", "visited": "#3d6f66", "warn": "#f9e6d8",
             "warnline": "#c87a4f", "chip": "#efe0d6", "chip_c": "#f6d7c2", "chip_d": "#d7e7e3", "input": "#fffaf7",
             "panel": "#fffaf7", "tint": "#e6b9a6", "shadow": "0 1px 3px rgba(60,35,20,.06)"},
    "tide": {**_SHORE, "bg": "#f3f6f8", "ink": "#1b2427", "muted": "#64727a", "line": "#d6e1e7", "soft": "#eaf0f3",
             "head": "#ffffff", "headink": "#1b2427", "link": "#1f5d57", "visited": "#2a7570", "warn": "#fbefe6",
             "warnline": "#e89b68", "chip": "#e3ebef", "chip_c": "#f8e1d1", "chip_d": "#d9ebe8", "input": "#ffffff",
             "panel": "#ffffff", "tint": "#d6e1e7", "radius": "8px", "serif": "var(--sans)",
             "shadow": "0 1px 2px rgba(27,36,39,.05)"},
    "tan": {**_CLASSIC, "bg": "#f7f1e5", "ink": "#2e2619", "muted": "#6e604b", "line": "#cbbb9b", "soft": "#efe5d1",
            "head": "#e6d8bb", "link": "#8a4a12", "visited": "#6d3c14", "red": "#b3341f", "warn": "#f6e4bd",
            "warnline": "#c8902a", "chip": "#e3d3b2", "chip_c": "#f3dfb2", "chip_d": "#d6e3c3", "input": "#fbf7ef"},
    "light": {**_CLASSIC, "bg": "#ffffff", "ink": "#202122", "muted": "#54595d", "line": "#a2a9b1", "soft": "#f8f9fa",
              "head": "#eaecf0", "link": "#3366cc", "visited": "#6b4ba1", "red": "#d73333", "warn": "#fef6e7",
              "warnline": "#ffcc33", "chip": "#eaecf0", "chip_c": "#fff3cd", "chip_d": "#d5fdf4", "input": "#ffffff"},
}
DEFAULT_THEME = "dune"

# Each palette theme's dark mode: the same accents, lightened to read on a dark ground; text plain and light.
_DARK = {"red": "#e07a63", "warnline": "#c87a4f", "accent": "#e09a6f", "accent2": "#e8a87a",
         "shadow": "0 1px 2px rgba(0,0,0,.35)"}
DARK = {
    "shore": {**_DARK, "bg": "#121a19", "ink": "#e9e3dd", "muted": "#9aa5a1", "line": "#2b3734", "soft": "#1e2a27",
              "head": "#141e1c", "headink": "#e9e3dd", "link": "#86c9bd", "visited": "#a3d3ca", "warn": "#2f231a",
              "chip": "#243330", "chip_c": "#3b2b21", "chip_d": "#1f3733", "input": "#18221f", "panel": "#18221f",
              "tint": "#1d2b28"},
    "dune": {**_DARK, "bg": "#141618", "ink": "#ece8e3", "muted": "#9a9fa3", "line": "#2c3135", "soft": "#1e2225",
             "head": "#1b2022", "headink": "#ece8e3", "link": "#84c7bb", "visited": "#a3cfc6", "warn": "#29282a",
             "chip": "#252a2d", "chip_c": "#2e2c29", "chip_d": "#1f302d", "input": "#191c1e", "panel": "#1a1d20",
             "tint": "#222a29", "wash": "#8fa3b8",
             "accent": "#9db4cc", "accent2": "#d9b872", "warnline": "#d9b872"},
    "tide": {**_DARK, "bg": "#11171d", "ink": "#e3e9ee", "muted": "#93a3ad", "line": "#2a3540", "soft": "#1d2731",
             "head": "#161e26", "headink": "#e3e9ee", "link": "#7fc6bc", "visited": "#9fd3cb", "warn": "#2e241c",
             "chip": "#222d38", "chip_c": "#3a2c22", "chip_d": "#1d3533", "input": "#18212a", "panel": "#18212a",
             "tint": "#1f2c37"},
}


def _vars(t: dict) -> str:
    return "".join(f"--{k.replace('_', '-')}:{v};" for k, v in t.items())


FONT_KEYS = {"heading": "serif", "body": "sans"}       # wiki.yaml theme.fonts -> the variables they set


def css(theme: str = DEFAULT_THEME, custom: dict | None = None) -> str:
    """The theme's variables, then the stylesheet."""
    return theme_vars(theme, custom) + "\n" + assets.text("wiki.css")


def theme_vars(theme: str = DEFAULT_THEME, custom: dict | None = None) -> str:
    """The theme's colours; with a dark mode, used when the system asks for dark (unless the reader chose
    light) or when the reader chose dark (`data-mode` on <html>, set by the header switch or ?mode=).
    `custom`: wiki.yaml `theme:` over it: `fonts` {heading, body}, `radius`, and any variable under
    `light` / `dark` (bg, ink, muted, line, soft, panel, head, headink, link, accent, accent2, tint...).
    """
    name = theme if theme in THEMES else DEFAULT_THEME
    c = custom if isinstance(custom, dict) else {}
    shared = {FONT_KEYS[k]: v for k, v in (c.get("fonts") or {}).items() if k in FONT_KEYS and v}
    if c.get("radius"):
        shared["radius"] = c["radius"]
    light = {**THEMES[name], **shared, **{k: v for k, v in (c.get("light") or {}).items() if v}}
    out = ":root{" + _vars(light) + "color-scheme:light}\n"
    if name in DARK or c.get("dark"):
        dark = _vars({**light, **DARK.get(name, {}), **shared, **{k: v for k, v in (c.get("dark") or {}).items() if v}})
        dark += "color-scheme:dark"
        out += (f"@media (prefers-color-scheme:dark){{:root:not([data-mode=light]){{{dark}}}}}\n"
                f":root[data-mode=dark]{{{dark}}}\n")
    return out


# Moving between pages fades; the opt-in must be inline: in wiki.css it can arrive after the page is first revealed, and the
# browser then skips the fade ("ViewTransition opt-in disabled"). The menu column stays where it is.
# B5: the icon of each rail entry (Tabler outline, or Lucide where it already shipped), shown when a group is switched to icons
RAIL_ICON = {"Collections": "stack-2", "Timeline": "timeline", "Org Chart": "sitemap", "Graph": "affiliate",
             "Atlas": "map-2", "Rolodex": "tabler-id-badge-2", "Communications": "mail", "Sources": "books", "Bazaar": "building-store",
             "Documents": "file-text", "Review": "checklist", "Labels": "tags", "Symbology": "icons", "Tasks": "list-check",
             "History": "history"}


# The live wiki's pages: a link the reader rests on (about 200 ms) is drawn in the background (Chromium's speculation
# rules; the desktop's WebView2 is Chromium), so the click shows it at once. Only the wiki's own pages: never the map's
# files, media, downloads, a new tab, or anything marked `no-prerender`.
PRERENDER = ('<script type=speculationrules>' + json.dumps({"prerender": [{"where": {"and": [
    {"href_matches": "/*"},
    {"not": {"href_matches": "/(geo|media|theme|card|_desktop|export|download|bazaar|photo|archive)/*"}},
    {"not": {"selector_matches": "[download], [target=_blank], .no-prerender"}}]}, "eagerness": "moderate"}]})
    + '</script>')
VT = ("@view-transition{navigation:auto}header.site{view-transition-name:menu}"
      "::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation-duration:.12s}"
      "@media (prefers-reduced-motion:reduce){::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none}}")

# the reader's own theme (Settings), laid over the archive's: its variables come from /theme/<name>.css. A theme
# with one mode only (a VS Code theme) sets the mode too, so the map draws the right basemap under it.
THEME_PICK = ("<script>try{var t=hydraPrefs.get('hydra-theme'),m=hydraPrefs.get('hydra-theme-mode');"
              "if(t){document.write('<link rel=stylesheet id=hydra-theme href=\"/theme/'+encodeURIComponent(t)+'.css\">');"
              "document.documentElement.setAttribute('data-theme',t);if(m)document.documentElement.setAttribute('data-mode',m)}}catch(e){}</script>")

FLAG_TEXT = {"stale": "A decision about this entity was made on different records than it holds now: it needs re-review.",
             "conflict": "Its sources disagree about {what}.",
             "orphaned": "No member holds its records any more."}


class Links:
    """Where a link goes: the live server's routes, or the static site's flat files."""

    def __init__(self, static: bool):
        self.static = static

    def page(self, body):
        return f"e-{body}.html" if self.static else f"/e/{body}"

    def talk(self, body):
        return f"talk-{body}.html" if self.static else f"/talk/{body}"

    def cat(self, kind, key):
        return f"c-{kind}-{re.sub(r'[^A-Za-z0-9_.-]', '_', key)}.html" if self.static \
            else f"/c/{kind}/{urllib.parse.quote(key, safe='')}"

    def home(self):
        return "index.html" if self.static else "/"

    def search(self):
        return "search.html" if self.static else "/search"

    def name(self, key):
        return f"n-{_slug(key)}.html" if self.static else f"/n/{urllib.parse.quote(key, safe='')}"

    def year(self, y):
        return f"y-{y}.html" if self.static else f"/y/{y}"

    def years(self):
        return "years.html" if self.static else "/years"

    def timeline(self, body=None):               # the timeline (vis-timeline): live only, and only when its library is shipped
        from hydra.wiki import timelineview
        if self.static or not timelineview.available():
            return None
        return "/timeline" + (f"?focus={urllib.parse.quote(body)}" if body else "")

    def radial(self, body=None):                 # the radial view; a body centres it on that entry
        return ("radial.html" if self.static else "/radial") + (f"#{body}" if body else "")

    def org(self, body=None):                    # the org chart; a body opens the tree that holds it
        return ("org.html" if self.static else "/org") + (f"#{body}" if body else "")

    def graph(self, body=None):                  # the directed graph: live only (it needs d3); a body focuses it
        return None if self.static else "/graph?open=1" + (f"&focus={urllib.parse.quote(body)}" if body else "")   # open=1: the mode last used (graphmode.js)

    def chart(self, body=None):                  # the one Graph shortcut: the remembered mode on the live wiki, the radial on the static site
        return self.graph(body) or self.radial(body)

    def map(self, body=None):                    # the map: live only (the static site has no tile server)
        return None if self.static else "/atlas" + (f"#{body}" if body else "")

    def browse(self):                            # the static site has no browse page: the index stands in
        return "index.html" if self.static else "/browse"

    def asset(self, rel):
        return rel if self.static else f"/{rel}"

    def change(self, sid):                       # a change's review page: the live wiki only
        return None if self.static else f"/changes/{sid}"

    def changes(self):
        return None if self.static else "/changes"


class _ConfigGate:
    """Readers (a request rendering) and one writer (a Wiki re-applying the module-level badge, role, flag, icon, section
    and lead config): the writer waits for the readers in flight and holds new ones off, so a GET never sees the
    registries half cleared. A thread already reading does not wait for itself."""
    def __init__(self):
        self._c, self._readers, self._writing, self._local = threading.Condition(), 0, False, threading.local()

    def read(self):
        gate = self

        class _R:
            def __enter__(s):
                if getattr(gate._local, "depth", 0):
                    gate._local.depth += 1
                    return
                with gate._c:
                    while gate._writing:
                        gate._c.wait()
                    gate._readers += 1
                gate._local.depth = 1

            def __exit__(s, *exc):
                gate._local.depth -= 1
                if not gate._local.depth:
                    with gate._c:
                        gate._readers -= 1
                        gate._c.notify_all()
        return _R()

    def write(self):
        gate = self

        class _W:
            def __enter__(s):
                with gate._c:
                    while gate._writing:
                        gate._c.wait()
                    gate._writing = True
                    if not getattr(gate._local, "depth", 0):
                        while gate._readers:
                            gate._c.wait()

            def __exit__(s, *exc):
                with gate._c:
                    gate._writing = False
                    gate._c.notify_all()
        return _W()


CONFIG_GATE = _ConfigGate()


class Wiki:
    writable = False                     # the live server sets it: the archive may be written from the browser (D6, D7)

    def __init__(self, root, states=("c", "p", "d")):
        self.root = Path(root)
        hschema.load(self.root)
        self.pages = {p["body"]: p for p in U.read_parsed(root, "pages.jsonl") if p["state"] in states}
        from hydra import enrichlog                        # D18: what a person hid (hide-<H body>.<id>) is left out of every page
        self.pages = enrichlog.suppress(root, self.pages)
        from hydra.sourcetitle import scrub                 # a scraped page title holds its icons' and menus' names: shown without them
        for p in self.pages.values():
            if isinstance(p.get("title"), str) and len(p["title"]) > 30:
                p["title"] = scrub(p["title"])
        # in scope (scope.yaml): listed and linked. Context pages still open at their address,
        # but are named as text elsewhere and listed nowhere
        self.listed = {b for b, p in self.pages.items() if (p.get("scope") or {}).get("in", True)}
        self.canon = {r["body"]: r for r in U.read_parsed(root, "canon.jsonl")}
        self.report = U.read_parsed(root, "report.json")
        self.generation = str((self.report or {}).get("build_id") or "")     # G13: the pages build this wiki reads (P2)
        self.conf = self._conf()
        from hydra.wiki import conf as wconf, reg as wreg
        self.coll_conf = wconf.collection_conf(self.root, self.conf)
        self.reg = wreg.Reg(self.conf)
        self.regs = {name: wreg.Reg(c) for name, c in self.coll_conf.items()}
        _ = self.kin, self.keyconf, self.vocab, self.capacity, self.groups
        with CONFIG_GATE.write():                           # requests in flight finish first; none reads it half applied
            roles.configure(self.conf.get("roles"))
            declared.register(self.conf.get("define"))
            flags.configure(self.conf.get("flags"))
            icons.configure(self.conf.get("icons"))
            badges.configure(self.conf.get("badge_rules"), self.conf.get("derived_badges", True), self.conf.get("_archive_badge_rules"))
            views.configure_lead(self.conf.get("lead"))
        self.search_rows = [r for r in U.read_parsed(root, "search.json") if r["b"] in self.pages]
        self.back = defaultdict(set)
        self.back_by = defaultdict(lambda: defaultdict(set))       # page -> {the field that names it: the pages naming it}
        for b, p in self.pages.items():
            for box in p["infobox"]:
                for v in box["values"]:
                    if v.get("h") and v["h"] != b:
                        self.back[v["h"]].add(b)
                        self.back_by[v["h"]][box.get("label") or box["prop"]].add(b)
        self.names = defaultdict(list)          # a name as searched -> every page with that title
        for b, p in sorted(self.pages.items(), key=lambda kv: kv[1]["title"]):
            if b in self.listed:
                self.names[self.name_key(p["title"])].append(b)
        self.tx = defaultdict(list)             # deal body -> [(page body, relation)]: records that name it, at their source end
        for b, p in self.pages.items():
            for r in p["relations"]:
                if r.get("side") == "source":
                    for t in deals.deals_of(r):
                        self.tx[t].append((b, r))
        self.by_key = {f"{k['ns']}:{k['key']}": b for b, p in self.pages.items() for k in p.get("keys") or ()}
        from hydra import standards
        views.STD = standards.load(self.root)           # this archive's labels and demonyms over ISO's
        self.years = self._years()
        self.facts = self._facts()
        self.cats = defaultdict(set)
        self.page_cats = {}
        for b, p in self.pages.items():
            self.page_cats[b] = views.categories(p, views.Ctx(self, None, p))
            for kind, key in self.page_cats[b] if b in self.listed else ():
                self.cats[(kind, key)].add(b)
            if b in self.listed:
                self.cats[("type", p["schema"])].add(b)   # /c/type/<schema>: every entry of a kind

    @cached_property
    def on_org(self) -> set:
        """The pages the org chart shows: its bodies and the people on their cards."""
        from hydra.wiki import org
        return set(org.model(self, Links(static=False))["ents"])

    def first(self, body, prop):
        """A page's first value of a property (a date, an amount): the value, or its H."""
        for box in (self.pages.get(body) or {}).get("infobox") or []:
            if box["prop"] == prop and box["values"]:
                v = box["values"][0]
                return v.get("value") or v.get("h")
        return None

    @property
    def capacity(self) -> dict:
        """.hydra/rules/capacity.yaml: the archive's own, else the one hydra ships."""
        if not hasattr(self, "_capacity"):
            import yaml
            from hydra import resources
            f = self.root / layout.CAPACITY
            f = f if f.is_file() else resources.TEMPLATE / layout.CAPACITY
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
            self._capacity = doc if isinstance(doc, dict) else {}
        return self._capacity

    def _rules(self, rel: str) -> dict:
        """A rules file: the archive's own, else the one hydra ships; {} when neither parses."""
        import yaml
        from hydra import resources
        f = self.root / rel
        f = f if f.is_file() else resources.TEMPLATE / rel
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
        return doc if isinstance(doc, dict) else {}

    @cached_property
    def kin(self):
        """.hydra/rules/kinship.yaml: what each Family word says."""
        from hydra import kinship
        return kinship.load(self.root)

    @property
    def groups(self) -> dict:
        """.hydra/rules/groups.yaml `groups`: {name: {label, via, match, category, box}}."""
        if not hasattr(self, "_groups"):
            g = self._rules(layout.GROUPS).get("groups") or {}
            self._groups = {str(k): v for k, v in g.items() if isinstance(v, dict)}
        return self._groups

    def body_of_record(self, rid: str):
        """A record id as a collection writes it (`hrs-frankel`, or `saud:hrs-frankel`) -> its page, or None."""
        if not hasattr(self, "_rec_body"):
            idx = {}
            for b, row in self.canon.items():
                if row.get("redirect"):
                    continue
                for m in row.get("members") or ():
                    ref = m.split("/", 1)[-1]
                    idx.setdefault(ref, b)
                    idx.setdefault(ref.split(":", 1)[-1], b)
            self._rec_body = idx
        return self._rec_body.get(rid) or self._rec_body.get(str(rid).split(":", 1)[-1])

    def render_change(self, L: Links, sid: str) -> str:
        """One change, to review: what it did, and every record it added, corrected or removed, linked."""
        from hydra import history
        try:
            d = history.describe(self.root, history.resolve(self.root, sid))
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

        from hydra import schema as hschema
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
            now, before = history.records_at(self.root, d["sid"], c["path"]), history.records_at(self.root, parent, c["path"])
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

    @property
    def provenance(self) -> dict:
        if not hasattr(self, "_prov"):
            from hydra import provenance
            self._prov = provenance.report(self.root, top=40)
        return self._prov

    @cached_property
    def source_catalog(self):
        from hydra.wiki import sourcebrowser
        return sourcebrowser.catalog(self)

    @staticmethod
    def stack(w: int, o: int, n: int, cls: str = "") -> str:
        """A bar of records: resting on Wikipedia alone, on other sources, on none."""
        t = (w + o + n) or 1
        seg = lambda k, v, label: f"<i class={k} style='width:{v / t * 100:.2f}%' title='{label}: {v:,}'></i>" if v else ""
        return f"<span class='stack {cls}'>{seg('w', w, 'Wikipedia only')}{seg('o', o, 'Other sources')}{seg('n', n, 'No source')}</span>"

    def render_collections(self, L: Links) -> str:
        """The archive by collection: what each holds and how well it is sourced."""
        from hydra.wiki import collectionpage
        return self.frame(L, "Collections", collectionpage.render(self, L))

    def render_domains(self, L: Links) -> str:
        """The entries by facets: status, role, house, organisation, born in, country, evidence (domainspage.py)."""
        from hydra.wiki import domainspage
        return self.frame(L, "Rolodex", domainspage.render(self, L))

    def render_sources(self, L: Links) -> str:
        """The sources by outlet, a rail of their kinds and the two gaps, a side panel (sourcespage.py)."""
        from hydra.wiki import sourcespage
        return self.frame(L, "Sources", sourcespage.render(self, L))

    def palette_picker(self) -> str:
        """Every theme as a small card with its colours; the reader's pick is kept in their browser."""
        rows = themes.listing(self.root)
        kind = {"builtin": "Hydra", "file": "Theme file", "vscode": "VS Code"}

        def card(r):
            sw = "".join(f"<i style='background:{e(c)}'></i>" for c in r["sw"] if c)
            sub = kind[r["kind"]] + (" · " + r["from"] if r["from"] else "") + (" · " + r["mode"] if r["mode"] else "")
            return (f"<button type=button class=pal data-theme='{e(r['name'])}' data-mode='{e(r['mode'])}' aria-pressed=false>"
                    f"<span class=sw>{sw}</span><b>{e(r['label'])}</b><small>{e(sub)}</small></button>")
        groups = {}
        for r in rows:
            groups.setdefault(r["kind"], []).append(r)
        body = ("<button type=button class=pal data-theme='' data-mode='' aria-pressed=false><span class=sw></span>"
                "<b>The archive's</b><small>wiki.yaml, or --theme</small></button>"
                + "".join(card(r) for r in groups.get("builtin", []) + groups.get("file", [])))
        vsc = groups.get("vscode", [])
        more = (f"<details class=pal-more><summary>VS Code themes <small>{len(vsc)}</small></summary>"
                "<input type=search class=pal-q placeholder='Find a theme…' aria-label='Find a VS Code theme'>"
                f"<div class=pals>{''.join(card(r) for r in vsc)}</div></details>") if vsc else ""
        return f"<div class=palette><div class=pals>{body}</div>{more}</div>{assets.tag('palette.js')}"

    def render_settings(self, L: Links) -> str:
        """Settings: what a reader can set for this browser, and what the archive's own wiki.yaml holds."""
        seg = lambda key, attr, default, options, clear="": (
            f"<div class=seg data-key='{key}' data-attr='{attr}' data-default='{default}'{f' data-clear=1' if clear else ''} role=group>"
            + "".join(f"<button type=button data-v='{v}' aria-pressed=false>{e(lab)}</button>" for v, lab in options) + "</div>")
        row = lambda name, note, ctl: (f"<div class=setting><div class=lbl><b>{e(name)}</b><span class=meta>{e(note)}</span></div>{ctl}</div>")
        mine = "".join([
            row("Theme", "Follow your system, or pick one.", seg("hydra-mode", "data-mode", "", [("", "System"), ("light", "Light"), ("dark", "Dark")], clear="1")),
            row("Palette", "The archive's, or another: hydra's, a theme file, or an installed VS Code theme.", self.palette_picker()),
            row("Flags", "How a country's flag is drawn beside its name.",
                seg("hydra-flag", "data-flag", flags.SETTING, [("circle", "Circle"), ("rect", "Rectangle"), ("square", "Square"), ("none", "None")])),
            row("Density", "How much room tables and lists take.",
                seg("hydra-density", "data-density", "comfortable", [("comfortable", "Comfortable"), ("compact", "Compact")])),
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
            row("Rail", "Where the action button and its rail sit.",
                seg("hydra-minirail", "", "", [("", "Floating"), ("embedded", "Embedded")], clear="1")),
            row("Suggestions", "The strip under an entry's infobox that offers casts, probes and links.",
                seg("hydra-suggestions", "data-suggestions", "1", [("1", "Shown"), ("0", "Hidden")])),
            row("Editor view", "Show the notes and tools for people who keep the archive.",
                seg("hydra-review", "data-review", "0", [("0", "Off"), ("1", "On")])),
        ])
        js = ("<script>(function(){function apply(attr,v){var r=document.documentElement;if(!attr)return;"
              "if(attr==='data-review'?v!=='1':(attr==='data-mode'&&!v)||(attr==='data-menu'&&!v)||(attr==='data-scrollline'&&!v)||(attr==='data-barline'&&!v))r.removeAttribute(attr);else r.setAttribute(attr,v)}"
              "[].forEach.call(document.querySelectorAll('.seg[data-key]'),function(g){var key=g.dataset.key,attr=g.dataset.attr,def=g.dataset.default;"
              "function cur(){var v=null;try{v=hydraPrefs.get(key)}catch(e){}return v===null?def:v}"
              "function mark(){var c=cur();[].forEach.call(g.querySelectorAll('button'),function(b){b.setAttribute('aria-pressed',String(b.dataset.v===c))})}"
              "g.addEventListener('click',function(ev){var b=ev.target.closest('button');if(!b)return;var v=b.dataset.v;"
              "try{if(g.dataset.clear&&!v)hydraPrefs.remove(key);else hydraPrefs.set(key,v)}catch(x){}"
              "apply(attr,v);mark();if(key==='hydra-minirail'&&window.HydraMini)HydraMini.mode();if(key==='hydra-flag'&&window.hydraFlags)hydraFlags();if(key==='hydra-menu'&&window.hydraMenuTop)hydraMenuTop()});mark()})})();</script>")
        from hydra import chatconf, secrets
        keyed: dict = {}                                  # one row per key: the three Claude models share one
        for m in chatconf.models():
            if m["key"]:
                keyed.setdefault(m["key"], {"anthropic": "Anthropic", "google": "Google"}.get(m.get("provider"), m["label"]))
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
        body = ("<h1>Settings</h1>"
                + "<section class=panel><h2>This browser</h2>" + mine + "</section>" + js
                + (f"<section class=panel><h2>Connections</h2>{conn}</section>{cjs}" if conn else ""))
        return self.frame(L, "Settings", body)

    def render_archive_settings(self, L: Links) -> str:
        """D15: /settings/archive, the Archive page: what belongs to the archive and is versioned; the image slots draw the rail head and the front header."""
        from hydra.wiki import archiveconf, themes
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
        rows = []
        for (kind, key), bodies in self.cats.items():
            raw = key.partition("/")[2] or key
            if kind != "collection" or raw.startswith(layout.SOURCE_COLLECTION):
                continue
            ct = collmeta.collection_title(self.root, raw)
            n = sum(1 for b in bodies if b in self.pages)
            rows.append((-n, ct if ct != raw else raw.replace("-", " ").replace("_", " ").capitalize(), raw, n))
        colls = ("<section class='panel ac-cl'><h2>Collections</h2><ul class=ac-colls>"
                 + "".join(f"<li><b>{e(t)}</b><i>{e(r)}</i><span>{n}</span></li>" for _, t, r, n in sorted(rows)) + "</ul></section>")
        btns = (f"<button type=button class='ac-btn add'>{ic('image', 15)}Add image</button>"
                "<button type=button class='ac-btn rep'>Replace</button><button type=button class='ac-btn rm'>Remove</button>")
        tick = self.brand_file("logo.png")
        c = d["card"] or {}
        fx, fy = (c.get("focus") or [50, 50])[:2]
        ctick = self.brand_file(c.get("file") or "")
        csrc = f"/brand/{e(c['file'])}?v={ctick}" if c.get("file") and ctick else ""
        over = bool(c.get("title_over")) and bool(csrc)
        lsrc = f"/brand/logo.png?v={tick}" if d["logo"] else ""
        ttl = d["title"] or d["name"]
        h1 = f"<h1>Welcome to {e(ttl)}</h1>"
        about = f"<p class=about>{e(d['about'])}</p>" if d["about"] else "<p class=about></p>"
        desc = f"<p class=desc>{e(d['description'])}</p>" if d["description"] else "<p class=desc></p>"
        images = ("<section class='panel ac-im'><h2>Images</h2><div class=ac-slots>"
                  f"<div id=ac-logo class='ac-slot{' has' if d['logo'] else ''}' data-shape={d['rail_shape']}><span class=lbl>Rail image</span>"
                  f"<header class=ac-rail><span class='brand withlogo{' round' if d['rail_shape'] == 'circle' else ''}'>"
                  f"<span class='drop sq' tabindex=0 role=button aria-label='Rail image'>{ic('image', 18)}"
                  f"<img class=cur alt='' src='{lsrc}'><canvas class=cv width=96 height=96></canvas></span>"
                  f"<span class=bt><b>{e(ttl)}</b><i>{e(d['sub'])}</i></span></span></header>"
                  "<input type=file accept='image/*' hidden>"
                  "<div class=acts>" + btns + "<div class=seg role=group aria-label='Rail image shape'>"
                  "<button type=button data-v=square aria-pressed=false>Square</button>"
                  "<button type=button data-v=circle aria-pressed=false>Circle</button></div></div>"
                  "<div class=stage><img alt=''><div class=crop><i class=grip></i></div></div></div>"
                  f"<div id=ac-card class='ac-slot{' has' if csrc else ''}' data-over={int(over)}><span class=lbl>Header card</span>"
                  "<section class='hero front withcard'>"
                  f"<div class='hcard drop wide{' over' if over else ''}' tabindex=0 role=button aria-label='Header card' data-focus='[{fx},{fy}]'>"
                  f"{ic('image', 28)}<img alt='' src='{csrc}'><i class=dot></i>" + (h1 if over else "") + "</div>"
                  + ("" if over else h1) + about + desc + "</section>"
                  "<input type=file accept='image/*' hidden>"
                  "<div class=acts>" + btns + "<div class=seg role=group aria-label='Title over the image'>"
                  "<button type=button data-v=0 aria-pressed=false>Title under</button>"
                  "<button type=button data-v=1 aria-pressed=false>Title over</button></div></div></div></div></section>")
        bar = ("<div class=ac-bar><span class=say role=status></span><button type=button class='ac-btn' id=ac-discard disabled>Discard</button>"
               "<button type=button class='ac-btn primary' id=ac-save disabled>Save</button></div>")
        return self.frame(L, "Archive", "<div class=ac-head><h1>Archive</h1>" + bar + "</div><div class=ac-wrap><div class=ac-main>"
                          + identity + title_style_group + "</div><div class=ac-col>" + images + colls + "</div></div>"
                          f"{assets.tag('archiveconf.js')}")

    def render_groups(self, L: Links) -> str:
        """Every group (houses, parties...) with its size: the page the main page's group portal opens."""
        from hydra.wiki import landing as ld
        label = next((g.get("label") for g in self.groups.values() if g.get("label")), "Group")
        panel = re.sub(r"<h2>.*?</h2>", "", ld.groups(self, L), count=1, flags=re.S)
        return self.frame(L, f"{label}s", f"<h1>{e(label)}s</h1>{panel}")

    def render_current(self, L: Links) -> str:
        """Every post whose last term is open, with its holder: the page "All N" on the main page opens."""
        from hydra.wiki import landing as ld
        return self.frame(L, "Officeholders", f"<h1>Officeholders</h1>{ld.current(self, L, limit=10 ** 6)}")

    def render_changes(self, L: Links) -> str:
        from hydra import history
        from hydra.wiki import landing as ld
        try:
            saves = history.saves(self.root, 60) if history.enabled(self.root) else []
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
        from hydra import history
        from hydra.wiki import landing as ld
        cache = self.__dict__.setdefault("_described", {})

        def desc(sid):
            if sid not in cache:
                try:
                    cache[sid] = history.describe(self.root, sid)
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

    @cached_property
    def keyconf(self) -> dict:
        """.hydra/rules/keys.yaml: the namespaces of the keys entries carry."""
        from hydra import keys
        return keys.load(self.root)

    def page_of_key(self, value: str):
        """`wikidata:Q57340` (written any way the namespace compares equal) -> its page's body, or None."""
        from hydra import keys
        k = keys.text(self.keyconf, value)
        return self.by_key.get(k) if k else None

    @cached_property
    def vocab(self) -> dict:
        """.hydra/rules/vocabularies.yaml: what each status and capacity word means."""
        from hydra import vocab
        return vocab.load(self.root)

    def _conf(self) -> dict:
        """`wiki.yaml` in the archive folder, when there is one: what the reader may rearrange.
        Read so far: `chips` (which labels under the title, in order), `badges` (a token's wording; null hides it),
        `sections`, `navboxes`, `layout` (`column` (the default): an entry's side box keeps a column of its own, with the Suggestions strip pinned at the bottom of the window while the infobox scrolls under it; both float in the page where the window is narrow), `landing` (the main page's sections, in order), `panel` (an entry's views and
        their buttons: a list of {label, icon, sections, titles}; see panel.py), `about`, `view` (the view a project opens at: wiki, radial...; desktop_new.VIEWS), `radial` (what its filters start with; see radial.py), and `theme`:
            theme:
              base: dune                      # shore | dune | tide | tan | light, a theme file's or a VS Code theme's name (wiki/themes.py; `--theme` overrides)
              fonts: {heading: "Georgia, serif", body: "system-ui, sans-serif"}
              radius: 12px
              light: {link: "#0f4a44", accent: "#c87a4f"}      # any colour variable of the theme
              dark: {bg: "#1b1614"}"""
        from hydra.wiki import conf as wconf
        return wconf.conf_doc(self.root)

    @staticmethod
    def _coll_names(p) -> list:
        """The collection keys a page (or one of its relation rows) can match: `cits`, `member/cits`."""
        coll = (p or {}).get("collection") or ""
        return [n for x in (coll if isinstance(coll, list) else [coll])
                for n in (x, x.rsplit("/", 1)[-1]) if n]

    def conf_for(self, p) -> dict:
        """The config a page renders with: the archive's, plus its collection's `wiki:` overrides
        in hydra.yaml (`collections: {name: {wiki: {...}}}`)."""
        for n in self._coll_names(p):
            if n in self.coll_conf:
                return self.coll_conf[n]
        return self.conf

    def reg_for(self, p):
        """The compiled lookups (roles/icons/badges) for a page: its collection's, else the base conf's."""
        for n in self._coll_names(p):
            if n in self.regs:
                return self.regs[n]
        return self.reg

    @staticmethod
    def name_key(title: str) -> str:
        return htypes.norm_text(title)

    def _years(self) -> dict:
        """{year: [(kind, person, post)]}: births, deaths, offices taken and left."""
        out = defaultdict(list)
        for b, p in self.pages.items():
            if p["schema"] != self.reg_for(p).roles.PERSON or b not in self.listed:
                continue
            c = views.Ctx(self, None, p)
            for prop, kind in (("birthDate", "births"), ("deathDate", "deaths")):
                y = views.year(c.first(b, prop))
                if y:
                    out[y].append((kind, b, None))
            for r in c.rels(p, c.reg.roles.TENURE, "source"):
                for prop, kind in (("startDate", "took"), ("endDate", "left")):
                    y = views.year(r.get(prop) or (r.get("date") if kind == "took" else None))
                    if y:
                        out[y].append((kind, b, r.get("other") or r.get("name")))
        return {y: list(dict.fromkeys(ev)) for y, ev in out.items()}

    def _facts(self) -> dict:
        """{record id: [message]}: the archive build's `facts.*` findings, keyed by the record they are about."""
        import yaml
        f = self.root / layout.BUILD_YAML
        doc = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}
        out = defaultdict(list)
        for i in doc.get("issues") or []:
            if str(i.get("code", "")).startswith("facts.") and i.get("where"):
                out[i["where"]].append(i["message"])
        return out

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

    def title(self, body, qualified: bool = True):
        """A page's title, with its qualifier when another page shares the title."""
        if isinstance(body, dict):                   # a relation end, or a value
            if body.get("other") or body.get("h"):
                return self.title(body.get("other") or body.get("h"), qualified)
            return body.get("name") or body.get("value") or ""
        p = self.pages.get(body)
        if p:
            return f"{p['title']} ({p['qualifier']})" if qualified and p.get("qualifier") else p["title"]
        return (self.canon.get(body) or {}).get("title") or f"H-{body}"

    def status(self, ref: str) -> tuple[int, str]:
        """-> (http status, body): 200 a page, 301 go to body, 410 a tombstone, 404 none."""
        try:
            body = hid.body(urllib.parse.unquote(ref))
        except ValueError:
            return 404, ref
        if body != ref:
            return 301, body
        if body in self.pages:
            return 200, body
        row = self.canon.get(body)
        if row and row.get("redirect"):
            seen, t = set(), row["redirect"]
            while t in self.canon and self.canon[t].get("redirect") and t not in seen:
                seen.add(t)
                t = self.canon[t]["redirect"]
            return 301, t
        if row and "orphaned" in row["flags"]:
            return 410, body
        return 404, body

    # ---------------------------------------------------------------- rendering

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
                        tiles.append(f"<span class=soon aria-disabled=true data-tip='Planned: {e(ln[2])}'>{icons.svg(self.root, RAIL_ICON.get(ln[1], 'circle-dashed'), 17)}</span>")
                    continue
                t, u, c = ln
                if u:
                    cur = " aria-current=page" if t == title or t == "Graph" and title == "Radial" or t == "Timeline" and title in ("Years", "Timeline")                         or t == "History" and title == "Maintenance" else ""
                    items.append(f"<a href='{e(u)}'{' class=' + c if c else ''}{cur}>{t}</a>")
                    tiles.append(f"<a href='{e(u)}' data-tip='{t}' aria-label='{t}'{cur}>{icons.svg(self.root, RAIL_ICON.get(t, 'circle-dashed'), 17)}</a>")
            if not items:
                return ""
            key = re.sub(r"[^a-z]+", "-", head.lower()).strip("-")
            return (f"<div class=navgroup data-g='{key}'><h2><button class=rg type=button data-g='{key}' aria-pressed=false onclick='hydraRail(this)'>{head}</button></h2>"
                    f"<div class=rl>{''.join(items)}</div><div class=ri>{''.join(tiles)}</div></div>")
        soon = lambda name, what: ("~", name, what)
        # grouped by what a reader is doing; the grayed entries are planned (docs/plans), not yet built
        quick = "".join(                                                     # R3-rail: Main Page, Browse, Random Page as icon buttons
            f"<a href='{e(u)}' data-tip='{t}' aria-label='{t}'{' aria-current=page' if title == t else ''}>{icons.svg(self.root, ic, 17)}</a>"
            for t, u, ic in (("Main Page", L.home(), "house"), ("Browse", live and "/browse", "library"),
                             ("Random Page", live and "/random", "shuffle")) if u)
        # the work on the material first, then the charts drawn from it, then the archive's own upkeep (owner, 2026-11-19)
        nav = (group("Notebook", [("Collections", live and "/collections", ""), ("Sources", live and "/sources", ""),
                                  ("Review", live and "/review", "review"), ("Labels", live and "/labelling", ""),
                                  ("Rolodex", live and "/domains", ""),
                                  soon("Communications", "letters and other correspondence, with their text and the original PDF"),
                                  soon("Documents", "a page for each kept source and everything that cites it")])
               + group("Charts", [("Timeline", L.timeline() or (self.years and L.years()), ""),
                                  ("Org Chart", self.on_org and L.org(), ""),
                                  ("Graph", self.listed and L.chart(), ""),
                                  ("Atlas", L.map(), "") if live else soon("Atlas", "where entities are, over a basemap")])
               + group("Archive", [("Symbology", live and "/symbology", ""),
                                   ("Bazaar", live and "/bazaar", ""),
                                   ("Tasks", live and "/tasks", ""),
                                   ("History", L.changes() or live and "/maintenance", "")]))   # rail-fit: History and Maintenance are one entry
        ttext, tsub = self.brand()
        logo = self.brand_file("logo.png")                                  # D6: the rail image, when the archive has one
        edit = not L.static and self.writable                                # the footer's cog opens the Archive page on a live, writable wiki
        ri = self.conf.get("rail_image")
        circle = isinstance(ri, dict) and ri.get("shape") == "circle"
        from hydra.wiki import archiveconf
        tv = archiveconf.title_vars(self.conf.get("title_style"))              # R4-rail: the title's type, through CSS variables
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
        tools = ("<div class=tools><div class=row>" + fold                       # R4-rail: the fold, Archive settings (live, writable), Settings, the mode switch
                 + (f"<a class=cog href='/settings/archive' data-tip='Archive settings' aria-label='Archive settings'>{icons.svg(self.root, 'book-cog', 17)}</a>" if edit else "")
                 + (f"<a href='/settings' data-tip='Settings' aria-label='Settings'{' aria-current=page' if title == 'Settings' else ''}>{icons.svg(self.root, 'sliders-horizontal', 17)}</a>" if live else "")
                 + "<button class=mode type=button onclick='hydraMode()' data-tip='Dark mode' aria-label='Dark mode'>"
                 f"<span class=to-dark>{icons.svg(self.root, 'moon', 17)}</span><span class=to-light>{icons.svg(self.root, 'sun', 17)}</span></button>"
                 "</div></div>")
        return (f"<!DOCTYPE html><html lang=en data-flag='{flags.SETTING}'><head><meta charset=utf-8>"
                f"<meta name=viewport content='width=device-width,initial-scale=1'>"
                f"<title>{e(title)} · {e(self.report['title'])}</title>"
                f"<style>{VT}</style><link rel=stylesheet href='{self.sheet_href(L)}'>{assets.sheet('minirail.css')}"       # render-blocking, in <head>: no page paints unstyled
                f"{'' if L.static else '<script src=/ui/settings.js></script>'}<script>{assets.script('prefs.js')}</script>"      # the reader's saved choices, before any script reads one
                f"<script>{assets.script('mode.js')}</script><script>{assets.script('rail.js')}</script>"    # small, and must run before the first paint
                f"{'' if L.static else THEME_PICK + PRERENDER}{assets.tag('minirail.js')}{assets.tag('act.js')}{'' if L.static else assets.tag('notify.js')}{assets.tag('zoom.js')}{assets.tag('menutop.js')}{assets.tag('scrollline.js')}{assets.tag('tooltip.js')}{'' if L.static else assets.tag('windowbar.js')}"
                f"{extra_head}</head><body>"
                f"<header class=site id=site><div class=bar>{brand}{menu}</div>"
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
                 "retrievedAt", "keywords", "notes", "description", "precision", "summary", "indexText", "name", "alias"}

    def card(self, L: Links, body: str) -> dict | None:
        """What a view's Selected card shows of an entry beyond the view's own data: its portrait (or logo) and
        the first few rows of its infobox, as text and links. GET /card/<body>.json."""
        p = self.pages.get(body)
        if not p:
            return None
        facts = []
        pdefs = hschema.resolve(p["schema"])["props"] if p.get("schema") in hschema.SCHEMA else {}
        for row in p.get("infobox") or ():
            if row["prop"] in self.CARD_SKIP or not row.get("values"):
                continue
            vals = []
            kind = views.STD.kind_of(p.get("schema") or "", row["prop"], (pdefs.get(row["prop"]) or {}).get("type") or row.get("type"))
            for v in row["values"][:3]:
                if v.get("h") and v["h"] in self.pages:
                    vals.append([self.title(v["h"]), v["h"]])
                elif v.get("value") not in (None, "") and str(v["value"]).strip():
                    raw = str(v["value"])
                    if kind == "country":                  # a flag and the country's name, as the infobox shows it
                        vals.append([views.country(raw), None, views.country_html(raw)])
                    elif kind:
                        vals.append([views.coded(kind, raw), None])
                    else:
                        vals.append([dates.show(raw, v.get("approx")) if row.get("type") == "date" else raw, None])
            if vals:
                facts.append([row.get("label") or row["prop"], vals])
            if len(facts) == 6:
                break
        img = views.images(p, small=False)
        from hydra.wiki import facts as wfacts
        return {"facts": facts, "img": L.asset(img[0]["path"]) if img else None, "groups": self._card_groups(L, body, p),
                "fx": wfacts.of(self, body)}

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

    def source_name(self, member: str) -> str:
        """A member as a reader knows it: this archive is its title, not `self`."""
        return self.report["title"] if member == U.SELF else member

    def type_label(self, schema: str, plural: bool = False) -> str:
        return views.type_label(schema, plural)

    def cat_label(self, kind: str, key: str) -> str:
        """A category's name as a reader sees it."""
        if kind == "type":
            return self.type_label(key, plural=True)
        if kind == "member":
            return f"From {self.source_name(key)}"
        if kind == "collection":
            member, _, coll = key.partition("/")
            coll = collmeta.collection_title(self.root, coll.removeprefix("sources/"))
            return f"Collection: {coll}" if len(self.report["members"]) == 1 else f"Collection: {coll} ({self.source_name(member)})"
        if kind == "universe":
            return (self.report["collections"].get(key) or {}).get("title", key)
        return views.CAT_LABEL.get(kind, "{}").format(key)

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

    def render_page(self, L: Links, body: str) -> str:
        p = self.pages[body]
        from hydra.wiki import sourcebrowser
        if sourcebrowser.is_source(p):           # a kept source: its catalogue card, and what cites it
            return self.frame(L, p["title"], sourcebrowser.source_page(self, L, p), f"<link rel=canonical href='{L.page(body)}'>")
        out = []
        qual = f" <span class=qual>({e(p['qualifier'])})</span>" if p.get("qualifier") else ""
        from hydra.wiki import actdata                # J3: the charts that hold it, centred on it, at the page's top right
        out.append(actdata.charts(self, L, body) + f"<h1>{e(p['title'])}{qual}</h1>")
        c = views.Ctx(self, L, p)
        out.append(badges.rail(self, p, c))
        out.append(f"<div class='hid m-only'>ID <code title='this entity&#39;s permanent id'>"
                   f"{e(p['h'])}</code>{chips.render(self, L, p, c)}"
                   f" · <a href='{L.talk(body)}'>Review</a>"
                   + (f" · <a href='{L.chart(body)}'>Graph</a>" if body in self.listed else "")
                   + (f" · <a href='{L.org(body)}'>Org Chart</a>" if body in self.on_org else "")
                   + (f" · <a href='{L.map(body)}'>Atlas</a>" if L.map() and geomap.placed(self, body) else "") + "</div>")
        if body not in self.listed:              # context (scope.yaml): one quiet line, no banner
            out.append("<p class='meta m-only'>Outside this archive&#39;s scope: named where the entities it concerns mention "
                       "it, and listed nowhere.</p>")
        for f in p["flags"]:
            if f in FLAG_TEXT:
                out.append(f"<div class='banner{'' if f == 'conflict' else ' m-only'}'>{e(FLAG_TEXT[f].format(what=', '.join(p['disagree']) or 'a value'))}"
                           f" <a href='{L.talk(body)}'>Review</a></div>")
        out.append(self.banners(L, p))
        out.append(views.hatnote(p, c))
        column = self.conf_for(p).get("layout") != "float"   # a strict two-column entry (main column, side rail); wiki.yaml `layout: float` lets text wrap round a floated side box
        # the Suggestions pill is not drawn here: it reads the register and the sources (seconds on a first visit), so the
        # page would wait for it. assets/act.js fetches it from /suggest/<b>.band once the page is up (owner 2026-11-20:
        # "ridiculously slow on desktop")
        info, widget = views.infobox(p, c), ""
        if not column:
            out.append(f"<div class=side>{info}{widget}</div>")
        out.append(views.lead(p, c))
        from hydra.wiki import articleview                       # D11: article sections, between the lead and the data
        notes = articleview.Notes(self, L, p)
        out.append(articleview.render(self, L, p, notes))
        # the enriched views (family, offices, assets, deals...) go in the panel below the lead, one at a time;
        # references and external links stay below it, always shown (footnotes point there)
        pieces = [(m.__name__, m(p, c)) for m in views.methods_for(p["schema"], self.conf_for(p))]
        pieces += panel.split_relations(self.other_relations(L, p))
        by = self.back_by.get(body) or {}
        if by:
            fl = self.conf.get("field_labels") or {}
            groups = []
            for label, bs in sorted(by.items(), key=lambda kv: (-len(kv[1]), str(kv[0]))):
                items = "".join(self.conn_item(L, b, self.conn_sub(b, c)) for b in sorted(bs, key=lambda b: (self.conn_year(b, c) or 9999, self.title(b))))
                groups.append(f"<h3>{e(self.mention_head(str(fl.get(label) or label)))} <span class=meta>{len(bs)}</span></h3>"
                              f"<ul class=conns>{items}</ul>")
            pieces.append(("Mentioned in", f"<h2>Mentioned in{views.info('Entries that name this one in a field of their own.')}</h2>{''.join(groups)}"))
        pieces.append(("succession", views.succession(p, c)))
        views_html, rest = panel.render(self, pieces, p)
        slug = lambda h: re.sub(r"<h2>(.*?)</h2>",
                                lambda m: f"<h2 id='{_slug(re.sub(chr(60) + '[^>]*' + chr(62), '', m.group(1)))}'>"
                                          f"{m.group(1)}</h2>", h)
        out.append(slug(views_html))
        refs = views.references(p, c)
        out.append(slug(rest + refs + notes.html(bool(refs)) + views.links(p, c)))
        if self.conf.get("navboxes", True):
            out.append(visuals.navboxes(p, c))
        # a category every page shares (one archive, one collection) says nothing: left out
        shared = {k for k in ("member", "collection") if len({key for kind, key in self.cats if kind == k}) <= 1}
        cats = [f"<a href='{L.cat(kind, key)}'>{e(self.cat_label(kind, key))}</a>"
                for kind, key in self.page_cats[body] if kind not in shared]
        out.append("<div class=cats>Categories: " + "".join(cats) + "</div>")
        out = [views.wrap_tables(x) for x in out]               # W2-entry: tables stay in the article column
        if column:
            out = [f"<div class=entry><aside class=side>{info}{widget}</aside><div class=entry-main>", *out, "</div></div>"]
        from hydra.wiki import actdata                # the action button carries the entry the page is about
        return self.frame(L, p["title"], "".join(out) + actdata.script(self, L, body), f"<link rel=canonical href='{L.page(body)}'>")

    @staticmethod
    def handled(schema: str, reg=None) -> set:
        """The (edge, side) pairs a schema's display methods already draw."""
        r = reg.roles if reg is not None else roles
        return {r.PERSON: {(r.TENURE, "source"), (r.KIN, "source"), (r.KIN, "target")},
                r.POST: {(r.TENURE, "target")},
                "PublicBody": {("Membership", "target"), ("Membership", "source")},
                "Organization": {("Membership", "target"), ("Membership", "source")}}.get(schema, set())

    def _direction(self) -> tuple[set, set]:
        """(properties marking the upper end of a link, sideways link types), from the
        archive's direction.yaml (else hydra's): the same file the tree is drawn by."""
        if not hasattr(self, "_dir"):
            from hydra import resources, yamlcache
            f = self.root / layout.DIRECTION
            f = f if f.is_file() else resources.TEMPLATE / layout.DIRECTION
            doc = (yamlcache.load(f) or {}) if f.is_file() else {}
            self._dir = (set(doc.get("above") or []), set(doc.get("lateral") or []))
        return self._dir

    @staticmethod
    def mention_head(label: str) -> str:
        """The field that names an entry, as a phrase: "Involved" -> "Involved in", "Organization" -> "Organization of"."""
        low = label.strip().lower()
        return f"{label} in" if low.endswith(("ed", "ing")) else f"{label} of"

    def conn_year(self, b, c):
        p = self.pages.get(b)
        return views.year(c.first(b, "date") or c.first(b, "birthDate")) if p else None

    def conn_sub(self, b, c) -> str:
        """The line under a connected entry: its kind, and its life or year."""
        p = self.pages.get(b)
        if not p:
            return ""
        bits = [views.type_label(p["schema"]), c.life(b) or (str(self.conn_year(b, c) or ""))]
        return " · ".join(e(x) for x in bits if x)

    def conn_item(self, L: Links, ref, sub: str = "", cites: str = "") -> str:
        """One connected entry: its kind's icon, its name as a link, and a quiet line under it."""
        body = ref.get("other") or ref.get("h") if isinstance(ref, dict) else ref
        p = self.pages.get(body)
        ic = icons.for_schema(self.root, p["schema"], 16) if p else ""
        name = self.title(body) if p else ""
        tip = f" title='{e(name, quote=True)}'" if len(name) > 80 else ""      # a long title is clipped: the whole of it on hover
        return (f"<li{tip}><span class=ic>{ic}</span><span class=main><span class=nm>{self.a(L, ref)}{cites}</span>"
                f"{f'<span class=sub>{sub}</span>' if sub else ''}</span></li>")

    def other_relations(self, L: Links, p) -> str:
        """Links no display method takes, laid out by direction.yaml: a sideways link
        (Associate, Representation...) under Relationships; a vertical one as a dated
        table, from below ("Directorships") or from above ("Directors")."""
        reg = self.reg_for(p)
        done = self.handled(p["schema"], reg) | {(reg.roles.OWNERSHIP, "source"), (reg.roles.OWNERSHIP, "target"),
                                            (reg.roles.REPRESENTATION, "source"), (reg.roles.REPRESENTATION, "target")}
        for m in views.methods_for(p["schema"], self.conf_for(p)):   # an edge a defined section draws is not listed again
            done |= (m.covers(reg) if hasattr(m, "covers") else set())
        above, lateral = self._direction()
        groups = defaultdict(list)
        for r in p["relations"]:
            if (r.get("edge"), r.get("side")) in done:
                continue
            if r.get("edge") in lateral:
                groups[("Relationships", "side")].append(r)
            else:
                groups[(r["section"], r["side"])].append(r)
        out = []
        for (sec, side), rs in sorted(groups.items(), key=lambda kv: (kv[0][0] == "Relationships", kv[0])):
            dated = any(r.get("startDate") or r.get("endDate") or r.get("date") for r in rs)
            if side == "side" or not dated:
                out.append(f"<h2>{e(sec)}</h2><ul class=conns>")
                for r in rs:
                    bits = [str(r["verb"]).capitalize()] + [x for x in (r.get("role") if r.get("role") != r.get("verb") else None,) if x]
                    span = "–".join(x for x in (r.get("startDate"), r.get("endDate")) if x) or r.get("date")
                    if span:
                        bits.append(span)
                    out.append(self.conn_item(L, r, " · ".join(e(x) for x in bits), self.sup(r["cites"])))
                out.append("</ul>")
                continue
            named = ((self.conf.get("edge_labels") or {}).get(rs[0].get("edge")) or {}).get(side)
            title = named or (_plural(sec) if side == "source" else _plural(str(rs[0]["verb"]).removesuffix(" of")))
            out.append(f"<h2>{e(title)}</h2><table class=wikitable><tr><th>{e(rs[0]['verb'])}</th><th>Role</th>"
                       f"<th>From</th><th>Until</th></tr>")
            for r in sorted(rs, key=lambda r: (r.get("startDate") or r.get("date") or "9999", self.title(r))):
                out.append(f"<tr><td>{self.a(L, r)}{self.sup(r['cites'])}</td><td>{e(r.get('role') or '')}</td>"
                           f"<td>{e(r.get('startDate') or r.get('date') or '—')}</td><td>{e(r.get('endDate') or '—')}</td></tr>")
            out.append("</table>")
        return "".join(out)

    def render_talk(self, L: Links, body: str) -> str:
        p = self.pages.get(body)
        row = self.canon.get(body) or {}
        state, why = self.STATE.get(row.get("state"), ("", ""))
        problems = ", ".join(self.FLAG.get(f, f) for f in row.get("flags") or []) or "none"
        recs = "".join(f"<li><code>{e(m.split('/', 1)[1] if m.startswith(U.SELF + '/') else m)}</code></li>"
                       for m in row.get("members") or [])
        out = [f"<h1>Review: {e(self.title(body))}</h1>",
               f"<div class=hid><a href='{L.page(body)}'>Back to the entity</a></div>",
               "<table class=wikitable>"
               f"<tr><th>ID</th><td><code>{e(row.get('h', ''))}</code></td></tr>"
               f"<tr><th>Status</th><td>{e(state)} <span class=meta>({e(why)})</span></td></tr>"
               f"<tr><th>Problems</th><td>{e(problems)}</td></tr>"
               f"<tr><th>Made from</th><td><ul class=rel>{recs}</ul></td></tr></table>"]
        if p and p["also"]:
            out.append("<h2>Same name</h2><p>These entities share a name and are kept apart until someone decides. "
                       "If they are one, merge them; if not, mark them as different:</p><ul>")
            for b in p["also"]:
                h2 = self.canon[b]["h"]
                out.append(f"<li>{self.a(L, b)}<br>"
                           f"<code>hydra-ctl universe merge {e(p['h'])} {e(h2)}</code><br>"
                           f"<code>hydra-ctl universe reject {e(p['h'])} {e(h2)}</code></li>")
            out.append("</ul>")
        return self.frame(L, f"Review: {self.title(body)}", "".join(out))

    def render_gone(self, L: Links, body: str) -> str:
        row = self.canon.get(body) or {}
        inner = (f"<h1>{e(row.get('title') or 'Removed entry')}</h1>"
                 f"<div class=banner>This entity was removed: none of its records remain. "
                 f"Its address still answers, so links to it don't break.</div>")
        return self.frame(L, row.get("title") or "Removed entry", inner)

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
        faces = sorted((b for b, p in self.pages.items() if views.image(p) and b in self.listed), key=self.title)
        if faces:
            out.append("<section class='panel home-block'><h2>People</h2><div class=gallery>" + "".join(
                f"<a href='{L.page(b)}'><img src='{L.asset(views.image(self.pages[b]))}' alt=''>"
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
        from hydra.wiki import bazaar                                                    # D12
        return self.frame(L, "Bazaar", bazaar.render(self, L))

    def render_symbology(self, L: Links) -> str:
        """Every icon, badge, image rule and link colour the archive draws with; the empty ones ready to fill."""
        from hydra.wiki import symbology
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
        img = views.images(p, small=True)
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
                        meta.append(views.country_html(str(v["value"])))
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
        c = views.Ctx(self, L, None)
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
        c = views.Ctx(self, L, p)
        bits = [e(c.life(b))] if c.life(b) else []
        if p["schema"] == c.reg.roles.PERSON:
            par = c.parents(p)
            r = par.get("father") or par.get("mother") or par.get("parent")
            if r:
                bits.append(f"{e(c.kin(p, 'son'))} of {self.a(L, r)}")
            terms = views._offices(p, c)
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
        life = lambda b: views.year(views.Ctx(self, L, None).first(b, "birthDate")) or 99999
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
        c = views.Ctx(self, L, None)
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
        from hydra.wiki import viewurl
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

    def find(self, q: str, limit: int = 100) -> list[tuple[float, str]]:
        keyed = self.page_of_key(q)                 # a key names one entry for certain
        if keyed:
            return [(1.0, keyed)]
        n = htypes.norm_text(q)
        words = n.split()
        hits = []
        for row in self.search_rows:
            names = [htypes.norm_text(x) for x in [row["t"], *row["a"]]]
            if n in names:
                s = 1.0
            elif words and any(all(w in x for w in words) for x in names):
                s = 0.9
            else:
                s = max((difflib.SequenceMatcher(None, n, x).ratio() for x in names), default=0) * 0.8
            if s >= 0.55:
                hits.append((s, row["b"]))
        inside = [h for h in hits if h[1] in self.listed]   # context (scope.yaml) only when nothing in scope matches
        return sorted(inside or hits, key=lambda x: (-x[0], self.title(x[1])))[:limit]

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
        c = views.Ctx(self, L, None)

        def item(b):                             # a context hit is linked here, and marked
            p, img = self.pages[b], views.image(self.pages[b])
            pic = (f"<img src='{L.asset(img)}' alt='' loading=lazy>" if img
                   else f"<span class=ic>{icons.for_schema(self.root, p['schema'], 18)}</span>")
            link = self.a(L, b) if b in self.listed else f"<a href='{L.page(b)}'>{e(self.title(b))}</a>"
            sub = " · ".join(x for x in (e(self.type_label(p["schema"])), e(c.life(b)),
                                         "" if b in self.listed else "outside this archive&#39;s scope") if x)
            return f"<li>{pic}<span>{link}<span class=meta>{sub}</span></span></li>"
        items = "".join(item(b) for _, b in hits)
        miss = f"No results for “{e(q)}.” <a href='{L.browse()}'>Browse instead</a>"
        count = ""
        return self.frame(L, f"Search: {q}", f"<h1>Search: {e(q)}</h1>{count}"
                          f"<ul class=hits>{items or f'<li class=meta>{miss}</li>'}</ul>"), None


# -------------------------------------------------------------------- serve / site

LAYER_POSTS = ("/geo/layer/add", "/geo/layer/remove")                    # L1: archive layers
GEO_POSTS = ("/geo/site", "/geo/primary", "/geo/draw", "/geo/redraw")      # D5: the Atlas card; D10: a drawn Feature
LABEL_POSTS = ("/labelling/preview", "/labelling/apply", "/labelling/source", "/labelling/new")                           # D9, D20, LV5-N
ARCHIVE_POSTS = ("/archive/text", "/archive/logo", "/archive/card", "/archive/clear", "/archive/save", "/photo")      # D6, D7, D15
SUGGEST_POSTS = ("/suggest/cast", "/suggest/apply", "/suggest/dismiss", "/suggest/preview", "/suggest/hide", "/suggest/delete", "/suggest/reset", "/suggest/purge")                              # D2
ARTICLE_POSTS = ("/article/add", "/article/edit", "/article/move", "/article/delete", "/article/preview")   # D11


WARM_ENTITIES = 60              # how many of them the idle warm-up draws (an entry's page also starts its place leads on a thread, so each costs about 0.25 s of the machine)   # AO: 60, not 250: each costs ~0.25 s of the machine and the pass reruns after every change; the most-linked first
PAGE_CACHE_MAX = 800            # entity pages kept drawn: about 75 KB each on the mapsaud demo (60 MB for 800), warmed while idle


def serve(root, port: int = 8080, host: str = "127.0.0.1", theme: str | None = None, writable: bool = True):
    """The live wiki. `writable`: the Review page may record decisions (POST /review/answer), each one
    rebuilding the archive and its pages before the next request reads them."""
    wiki = Wiki(root)
    wiki.writable = writable
    from hydra import gencache
    from hydra.geo import worker as gworker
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
    media = Path(root) / layout.UNIVERSE_PARSED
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
            from hydra.wiki import labnew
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
            from hydra.wiki import facets
            if getattr(me, "_facets", None) is None:
                me._facets = facets.compute(me)

        def register_():
            from hydra.geo import register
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
        from hydra.wiki import labgeo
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
                from hydra.wiki import labgeo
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
                from hydra.wiki import suggestview as sv
                b = parts[1][:-5]
                if b not in wiki.pages:
                    return self._send(404, b"", "application/json")
                return self._send(200, json.dumps({"items": sv.items(wiki.root, b)}).encode(), "application/json")
            if parts[0] == "suggest" and len(parts) == 2 and parts[1].endswith(".band") and writable:     # Y-sug: the pill and window for one entry, for a chart to mount
                from hydra.wiki import suggestview as sv
                b = parts[1][:-5]
                if b not in wiki.pages:
                    return self._send(404, b"", "text/html")
                return self._send(200, sv.band(wiki.root, wiki.pages[b]).encode(), "text/html; charset=utf-8")
            if parts == ["notifications.json"]:             # what waits for the reader: the chat bubble's badge, menu and lists (notifications.py)
                from hydra.wiki import notifications
                return self._send(200, json.dumps(notifications.state(wiki.root, writable)).encode(), "application/json", cache=0)
            if parts == ["review.json"]:                    # the archive's own open questions, as the page's cards
                from hydra.wiki import reviewqueue
                return self._send(200, json.dumps(reviewqueue.cards(wiki.root)).encode(), "application/json")
            if parts == ["labelling"]:                      # D9: pick entries, attach what they lack
                from hydra.wiki import labelling
                return html_(labelling.render(wiki, L))
            if parts[0] == "labelling" and len(parts) == 3 and parts[1] == "card" and parts[2].endswith(".json"):   # D20: the entry card
                from hydra import labels
                from hydra.wiki import labelling
                try:
                    return self._send(200, json.dumps(labelling.card(wiki, L, parts[2][:-5])).encode(), "application/json")
                except labels.LabelError as exc:
                    return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
            # LV5 (docs/plans/labels-v5.md): the Geography and Organization tabs' data, the New entity panel's types
            if parts[0] == "labelling" and len(parts) == 3 and parts[1] in ("geo", "org") and parts[2].endswith(".json"):
                from hydra import labels
                from hydra.wiki import labgeo, laborg
                try:
                    got = (labgeo if parts[1] == "geo" else laborg).data(wiki, L, parts[2][:-5])
                    return self._send(200, json.dumps(got).encode(), "application/json")
                except labels.LabelError as exc:
                    return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
            if parts == ["labelling", "types.json"]:        # made once per wiki and kept with an ETag: a repeat is a 304
                body, tag = types_json(wiki)
                return self._send(200, body, "application/json", etag=tag)
            if parts == ["labelling", "places"]:            # D20: the Place card's one search (the register and the archive's places)
                from hydra.wiki import labelling
                return self._send(200, json.dumps(labelling.places(wiki, (urllib.parse.parse_qs(url.query).get("q") or [""])[0])).encode(),
                                  "application/json")
            if parts == ["symbology", "icons"]:             # the icon picker's search of this machine's icon library (iconlib.py)
                from hydra.wiki import symbology
                return self._send(200, json.dumps(symbology.search((urllib.parse.parse_qs(url.query).get("q") or [""])[0])).encode(),
                                  "application/json")
            if parts == ["review"]:                         # the decision queue: merges, collisions, fixes (reviewpage.py)
                from hydra.wiki import reviewpage
                return html_(reviewpage.render(wiki, L, writable))
            if parts[0] == "flag" and len(parts) == 3 and parts[2].endswith(".svg"):      # /flag/<circle|rect|square>/<code>.svg
                f = flags.file_for(parts[1], parts[2][:-4])
                if not f:
                    return self._send(404)
                return self._send(200, f.read_bytes(), "image/svg+xml", cache=86400)
            if parts == ["settings", "archive"] and writable:                       # D6
                return html_(wiki.render_archive_settings(L))
            if parts[0] == "brand" and len(parts) == 2:                              # D6: the rail image, the header card
                from hydra.safepath import safe_join
                f = safe_join(Path(wiki.root) / layout.RESOURCES_DIR / "brand", url.path.strip("/").split("/", 1)[1], single=True)
                if f and f.is_file() and f.suffix.lower() in (".png", ".jpg", ".webp", ".gif", ".svg"):
                    ctype = {".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml", ".webp": "image/webp"}.get(f.suffix.lower(), "image/jpeg")
                    return self._send(200, f.read_bytes(), ctype)
                return self._send(404)
            if parts[0] in ("sources", "browse", "maintenance", "collections", "domains", "groups", "current", "settings", "symbology", "bazaar", "tasks") and len(parts) == 1:
                return html_({"bazaar": wiki.render_bazaar, "sources": wiki.render_sources, "browse": wiki.render_browse, "symbology": wiki.render_symbology,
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
                from hydra.wiki import actdata
                got = actdata.entry(wiki, L, urllib.parse.unquote(parts[2][:-5]))
                return self._send(200, json.dumps(got).encode(), "application/json") if got else self._send(404, b"", "text/plain")
            if parts == ["act", "find"]:                                                     # the action button's entry search
                from hydra.wiki import actdata
                got = actdata.find(wiki, L, (urllib.parse.parse_qs(url.query).get("q") or [""])[0])
                return self._send(200, json.dumps(got).encode(), "application/json")
            if parts == ["chat", "reply"]:                                                   # AK-chat: the mini chat's standard reply
                from hydra.wiki import chatreply
                qs = urllib.parse.parse_qs(url.query)
                got = chatreply.reply(wiki, L, (qs.get("b") or [""])[0], (qs.get("q") or [""])[0])
                return self._send(200, json.dumps(got).encode(), "application/json")
            if parts == ["chat", "options"]:                                                 # CK1: the picker's models and methods; a key is only ever "present", never its value
                from hydra import chatconf
                return self._send(200, json.dumps(chatconf.options()).encode(), "application/json")
            if parts == ["chat", "log"]:                                                     # AK-chat: this machine's current session, and the sessions attached to the archive
                from hydra import chatstore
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
                from hydra.wiki import radial
                return view(lambda w: radial.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["timeline"]:
                from hydra.wiki import timelineview
                return view(lambda w: timelineview.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["graph"]:
                from hydra.wiki import graph
                return view(lambda w: graph.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts == ["org"]:
                from hydra.wiki import org
                return view(lambda w: org.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts in (["map"], ["atlas"]):
                return view(lambda w: geomap.render(w, L, urllib.parse.parse_qs(url.query)))
            if parts[0] == "geo" and len(parts) >= 2:      # the map's basemap, fonts, sprites and libraries
                from hydra.geo import basemap
                if parts[1] == "basemap" and len(parts) == 5 and parts[4].endswith(".mvt")                         and all(x.isdigit() for x in (parts[2], parts[3], parts[4][:-4])):
                    tile = basemap.store().tile(int(parts[2]), int(parts[3]), int(parts[4][:-4]))
                    return self._send(200, tile, "application/x-protobuf", cache=86400) if tile else self._send(204)
                if parts == ["geo", "geomap.js"]:          # the map's own script: one file, cached, for every page
                    return self._send(200, assets.text("geomap.js").encode(), "text/javascript", cache=3600)
                if parts == ["geo", "geodraw.js"]:         # D10: drawing, loaded when + Feature is pressed
                    return self._send(200, assets.text("geodraw.js").encode(), "text/javascript", cache=3600)
                if parts[1] == "entries":                  # D10: the entries a drawing can be linked to
                    from hydra.wiki import geopost
                    return self._send(200, json.dumps(geopost.read_entries(wiki, (urllib.parse.parse_qs(url.query).get("q") or [""])[0])).encode(), "application/json")
                if parts[1] == "register" and len(parts) == 3 and parts[2].endswith(".json"):
                    from hydra.geo import register
                    try:
                        got = register.store().display(parts[2][:-5])
                    except register.RegisterError:
                        got = None
                    return self._send(200, got, "application/json", etag='"' + hashlib.blake2b(got, digest_size=10).hexdigest() + '"', gzipped=True) if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "context" and len(parts) == 3 and parts[2].endswith(".json"):          # B4: a geographic-context layer of this archive's packages
                    from hydra import packages
                    got = packages.context_display(wiki.root, parts[2][:-5]) if wiki.root else None
                    got = json.dumps(got, separators=(",", ":")).encode() if got else None
                    return self._send(200, got, "application/json", etag='"' + hashlib.blake2b(got, digest_size=10).hexdigest() + '"') if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "layers" and len(parts) == 3 and parts[2].endswith(".json"):           # L1: an archive layer
                    from hydra.geo import layers as glayers
                    got = glayers.read(wiki.root, parts[2][:-5]) if wiki.root else None
                    return self._send(200, json.dumps(got, separators=(",", ":")).encode(), "application/json") if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "ref" and len(parts) == 3 and parts[2].endswith(".json"):              # L1: a register level, for the view only
                    from hydra.geo import register
                    qs = urllib.parse.parse_qs(url.query)
                    try:
                        box = [float(x) for x in (qs.get("bbox") or [""])[0].split(",")]
                        got = register.store().reference(parts[2][:-5], box, float((qs.get("z") or ["0"])[0])) if len(box) == 4 else None
                    except ValueError:
                        got = None
                    except register.RegisterError as exc:
                        return self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json")
                    return self._send(200, json.dumps(got, separators=(",", ":")).encode(), "application/json") if got                         else self._send(404, b"", "text/plain")
                if parts[1] == "aspects" and len(parts) == 3 and parts[2].endswith(".json"):          # D5
                    from hydra.wiki import geopost
                    try:
                        return self._send(200, json.dumps(geopost.read_aspects(wiki.root, parts[2][:-5], geomap._geo(wiki))).encode(), "application/json")
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "shape":                                                               # D5
                    from hydra.wiki import geopost
                    try:
                        return self._send(200, json.dumps(geopost.read_shape((urllib.parse.parse_qs(url.query).get("key") or [""])[0])).encode(), "application/json", cache=3600)
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "within":                                                              # D5
                    from hydra.wiki import geopost
                    qs = urllib.parse.parse_qs(url.query)
                    try:
                        return self._send(200, json.dumps(geopost.read_within((qs.get("key") or [""])[0], (qs.get("q") or [""])[0])).encode(), "application/json")
                    except geopost.Refused as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "find":                                                                # Labels > Browse
                    from hydra.wiki import labgeo
                    qs = urllib.parse.parse_qs(url.query)
                    try:
                        return self._send(200, json.dumps(labgeo.find(*[(qs.get(k) or [""])[0] for k in ("key", "q", "skip", "level")])).encode(), "application/json")
                    except ValueError as exc:
                        return self._send(404, json.dumps({"error": str(exc)}).encode(), "application/json")
                if parts[1] == "basemap.json":
                    return self._send(200, json.dumps(basemap.store().status()).encode(), "application/json")
                if parts[1] == "assets" and len(parts) > 2:
                    got = basemap.store().asset("/".join(parts[2:]))
                    return self._send(200, got[0], got[1], cache=86400) if got else self._send(404, b"", "text/plain")
                if parts[1] == "vendor" and len(parts) == 3 and parts[2] in geomap.mapvendor.FILES:
                    f = geomap.mapvendor.DIR / parts[2]
                    if f.is_file():
                        ctype = {".mjs": "text/javascript", ".js": "text/javascript", ".css": "text/css"}.get(f.suffix, "text/plain")
                        return self._send(200, f.read_bytes(), ctype, cache=86400)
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
            if parts[0] == "media":
                from hydra.safepath import safe_join
                f = safe_join(media, "/".join(url.path.strip("/").split("/")))
                if f and f.is_file():
                    ctype = {".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml",
                             ".webp": "image/webp"}.get(f.suffix.lower(), "image/jpeg")
                    st = f.stat()                       # kept by the window, asked again with its tag: a portrait is not sent twice
                    tag = f'"m{st.st_size:x}-{st.st_mtime_ns:x}"'
                    seen = tag in (self.headers.get("If-None-Match") or "") and not assets.dev()
                    return self._send(200, b"" if seen else f.read_bytes(), ctype, etag=tag)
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
            from hydra import tasks as _tasks, writelock
            route = urllib.parse.urlsplit(self.path).path
            if route.startswith("/labelling"):
                small.clear()                         # a labelling write may add a type or a source
            self._drain_body()
            if route in ("/favorites/act", "/chat/log", "/chat/clear", "/settings/key", "/ui/settings.json", "/notifications/seen"):    # a reader preference in .hydra/ui, a chat line on this machine: not archive writes, no lock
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
            if route == "/notifications/seen":                                           # the reader opened a list (notifications.py): this machine, no `writable` needed
                at = self.server.server_address[1]
                if (self.headers.get("X-Hydra-Review") != "1"
                        or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                    return reply(403, {"error": "Not from this wiki"})
                from hydra.wiki import notifications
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
                from hydra import chatconf, secrets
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
                from hydra import chatstore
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
            if route not in ("/review/answer", "/review/reset", "/symbology/set", "/collections/act", "/entity/act"):
                return reply(404, {"error": "Not found"})
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"          # a header no other site can send
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take decisions"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 4096:
                    raise ValueError("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("bad request")
                from hydra.wiki import reviewqueue, symbology
                with lock:
                    if route == "/entity/act":                       # the action button's quick changes (entityact.py)
                        from hydra.wiki import entityact
                        try:
                            out = entityact.act(wiki.root, wiki, data)
                        except entityact.Refused as exc:
                            return reply(400, {"error": str(exc)})
                        reload()
                        return reply(200, {"ok": True, **out})
                    if route == "/collections/act":                  # the Collections page's side panel (collectionact.py)
                        from hydra.wiki import collectionact
                        try:
                            out = collectionact.act(wiki.root, data)
                        except collectionact.Refused as exc:
                            return reply(400, {"error": str(exc)})
                        if "said" in out:
                            reload()
                        return reply(200, {"ok": True, **out})
                    if route == "/review/reset":                     # the Review page's Reset (reviewreset.py); `preview` only counts
                        from hydra.wiki import reviewreset
                        if data.get("preview") is True:
                            return reply(200, {"ok": True, "count": len(reviewreset.keys(wiki.root))})
                        count = reviewreset.reset(wiki.root)
                        reload()
                        return reply(200, {"ok": True, "count": count, "cards": reviewqueue.cards(wiki.root), "done": reviewqueue.decided(wiki.root)})
                    if route == "/symbology/set":
                        said = symbology.set_(wiki.root, data.get("kind"), data.get("key"), data.get("value"))
                        reload()
                        out = {"ok": True, "said": said, "model": symbology.model(wiki)}
                    else:
                        said = reviewqueue.answer(wiki.root, data.get("key"), data.get("choice"))
                        reload()
                        out = {"ok": True, "said": said, "cards": reviewqueue.cards(wiki.root), "done": reviewqueue.decided(wiki.root)}
                return reply(200, out)
            except (ValueError, SystemExit, OSError) as exc:
                return reply(400, {"error": str(exc).removeprefix("hydra: ")})

        # ---- D9: the Labelling page previews and applies (one block) ----
        def _label_post(self, route, reply):
            from hydra import labels
            from hydra.wiki import labelling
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
                    from hydra.wiki import labnew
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
            from hydra.wiki import geopost
            at = self.server.server_address[1]
            if (not writable or self.headers.get("X-Hydra-Review") != "1"
                    or self.headers.get("Host") not in (f"127.0.0.1:{at}", f"localhost:{at}", f"{host}:{at}")):
                return reply(403, {"error": "This wiki does not take changes"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= (320 * 1024 if route in ("/geo/draw", "/geo/redraw") else 4096):
                    raise geopost.Refused("bad request")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise geopost.Refused("bad request")
                act = {"/geo/site": geopost.site, "/geo/primary": geopost.primary, "/geo/draw": geopost.draw,
                       "/geo/redraw": geopost.redraw}[route]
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
            from hydra.geo import layers as glayers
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
            from hydra.wiki import archiveconf as ac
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
                        lg, cd = data.get("logo"), data.get("card")
                        fl = data.get("fields") or {}
                        renamed = fl.get("name") is not None and ac._clean(fl["name"], 80) != ac.read(root_)["name"]
                        again = ac.save(root_, data.get("fields") or {},
                                        "clear" if lg == "clear" else ((img_of(lg, "png") or b"", img_of(lg, "original")) if lg else None),
                                        "clear" if cd == "clear" else ({"image": img_of(cd, "image"), "focus": cd.get("focus"),
                                                                        "title_over": cd.get("title_over")} if cd else None))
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
            from hydra import articles
            from hydra.wiki import articleview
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
            from hydra.wiki import suggestview as sv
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
            from hydra import tasks as _tasks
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
            from hydra import packages as pk
            from hydra.wiki import bazaar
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


def site(root, out, states=("c", "p", "d"), theme: str | None = None) -> tuple[Path, list[str]]:
    """Write the static site; -> (folder, bodies emitted as pages)."""
    out = Path(out)
    _check_out(root, out)
    inside = out.resolve().is_relative_to(Path(root).resolve())
    if inside:                                          # writes inside the archive: one writer at a time
        from hydra import writelock
        with writelock.hold(root, "wiki-site"):
            return _site(root, out, states, theme)
    return _site(root, out, states, theme)


SITE_MARK = ".hydra-site"


def _check_out(root, out: Path) -> None:
    """Refuse an output folder `wiki site` must not empty: the archive, a parent of it, `.`, a drive root, the
    home folder, or any non-empty folder an earlier site build did not make (it leaves SITE_MARK)."""
    o, r = out.resolve(), Path(root).resolve()
    home = Path.home().resolve()
    if o == r or o in r.parents or o == o.parent or o == home or home.is_relative_to(o):
        raise SystemExit(f"hydra: {out} is not a folder a site can be written to (the archive, one of its parents, "
                         f"a drive root or the home folder)")
    if out.is_dir() and any(out.iterdir()) and not (o / SITE_MARK).is_file():
        raise SystemExit(f"hydra: {out} is not empty and was not written by `wiki site`; "
                         f"name a new or empty folder")
    if out.exists() and not out.is_dir():
        raise SystemExit(f"hydra: {out} is a file")


def _site(root, out: Path, states, theme) -> tuple[Path, list[str]]:
    was = flags.ENABLED                     # off only while the static pages are written: the live wiki in this process keeps its flags
    flags.ENABLED = False
    try:
        return _write_site(root, out, states, theme)
    finally:
        flags.ENABLED = was


def _write_site(root, out: Path, states, theme) -> tuple[Path, list[str]]:
    wiki = Wiki(root, states)
    L = Links(static=True)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / SITE_MARK).write_text("written by hydra-ctl wiki site; may be replaced by the next build\n", encoding="utf-8")
    keep = set(wiki.pages)
    write = lambda name, text: (out / name).write_text(assets.link(text, True), encoding="utf-8")      # the shared scripts: a/<name>, written below
    assets.USED.clear()
    write("wiki.css", themes.css(themes.pick(wiki.conf, theme, root), wiki.conf.get("theme")) + "\n" + assets.text("wiki.css"))
    write("index.html", wiki.render_home(L))
    if wiki.listed:
        from hydra.wiki import radial
        write("radial.html", radial.render(wiki, L))
    if wiki.on_org:
        from hydra.wiki import org
        write("org.html", org.render(wiki, L))
    write("search.html", wiki.frame(L, "Search", "<h1>Search</h1><ul id=hits></ul>", "") .replace(
        "</body>", f"{assets.tag('search.js')}</body>"))
    (out / "search.json").write_text(json.dumps([r for r in wiki.search_rows if r["b"] in keep],
                                                ensure_ascii=False), encoding="utf-8")
    for b in keep:
        write(L.page(b), wiki.render_page(L, b))
        write(L.talk(b), wiki.render_talk(L, b))
    for b, row in wiki.canon.items():
        if b in keep:
            continue
        code, target = wiki.status(b)
        if code == 301 and target in keep:
            write(L.page(b), f"<!DOCTYPE html><meta charset=utf-8><meta http-equiv=refresh content='0; url={L.page(target)}'>"
                             f"<link rel=canonical href='{L.page(target)}'><a href='{L.page(target)}'>moved</a>")
        elif code == 410:
            write(L.page(b), wiki.render_gone(L, b))
    for (kind, key) in wiki.cats:
        write(L.cat(kind, key), wiki.render_cat(L, kind, key))
    for key, bodies in wiki.names.items():
        if len(bodies) > 1:
            write(L.name(key), wiki.render_name(L, key))
    for y in wiki.years:
        write(L.year(y), wiki.render_year(L, y))
    write(L.years(), wiki.render_years(L))
    src = Path(root) / layout.UNIVERSE_PARSED / "media"
    if src.is_dir():
        shutil.copytree(src, out / "media")
    brand = Path(root) / layout.RESOURCES_DIR / "brand"                      # D6: the rail image and the header card
    if brand.is_dir():
        shutil.copytree(brand, out / "brand")
    (out / "a").mkdir()                                                      # the shared scripts the pages link, beside them (works from file://)
    for name in sorted(assets.USED):
        (out / "a" / name).write_text(assets.text(name), encoding="utf-8")
    return out, sorted(keep)
