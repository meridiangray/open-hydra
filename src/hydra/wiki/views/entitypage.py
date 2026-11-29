"""views/entitypage.py — `EntityPages`: an entry's own pages. The entity page (`render_page`: the title, the badges, the
lead, the infobox, the panel of views, "Mentioned in", the references and the categories), its Talk page (the review of
what it is made of) and the page of an entry that is gone. `Wiki` (site.py) takes it as a mixin. The page is hydrated
from the one model (`self.pages`, `self.back_by`, `self.page_cats`): nothing here reads a file.
"""
from __future__ import annotations

import html
import re
from collections import defaultdict

from hydra.wiki.views import articleview, chips, docpanel, geomap, panel, methods as views, pagectx, visuals
from hydra.wiki.pages import actdata, sourcebrowser
from hydra.universe import hid, layer as U
from hydra.wiki.look import badges, icons
from hydra.wiki.links import Links, _slug

e = html.escape
CITE_MARK = re.compile(r"<sup><a href='#cite-(\d+)'>\[\d+\]</a></sup>")


def _plural(word: str) -> str:
    """An English plural for a section or verb: "Family" -> "Families", "member of" -> "members"."""
    w = word.strip()
    if w.endswith(("s", "x", "z", "ch", "sh")):
        return w + "es"
    return w[:-1] + "ies" if w.endswith("y") and len(w) > 1 and w[-2] not in "aeiou" else w + "s"


FLAG_TEXT = {"stale": "A decision about this entity was made on different records than it holds now: it needs re-review.",
             "conflict": "Its sources disagree about {what}.",
             "orphaned": "No member holds its records any more."}


class EntityPages:
    def render_page(self, L: Links, body: str) -> str:
        p = self.pages[body]
        if sourcebrowser.is_source(p):           # a kept source: its catalogue card, and what cites it
            return self.frame(L, p["title"], sourcebrowser.source_page(self, L, p), f"<link rel=canonical href='{L.page(body)}'>")
        out = []
        qual = f" <span class=qual>({e(p['qualifier'])})</span>" if p.get("qualifier") else ""
        out.append(actdata.charts(self, L, body) + f"<h1>{e(p['title'])}{qual}</h1>")
        c = pagectx.Ctx(self, L, p)
        out.append(badges.rail(self, p, c))
        out.append(f"<div class='hid m-only'>ID <code title='this entity&#39;s permanent id'>"
                   f"{e(hid.display(p['h']))}</code>{chips.render(self, L, p, c)}"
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
        notes = articleview.Notes(self, L, p)
        out.append(articleview.render(self, L, p, notes))
        # the enriched views (family, offices, assets, deals...) go in the panel below the lead, one at a time;
        # references and external links stay below it, always shown (footnotes point there)
        views_html, rest = self.views_of(L, body, p, c)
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
        return self.frame(L, p["title"], "".join(out) + actdata.script(self, L, body), f"<link rel=canonical href='{L.page(body)}'>")

    def pieces_of(self, L: Links, body: str, p, c, back: bool = True) -> list[tuple[str, str]]:
        """The sections of one entry, [(name, html)] in page order: its display methods', the other relationships and
        (with `back`) the entries that name it."""
        pieces = [(m.__name__, m(p, c)) for m in views.methods_for(p["schema"], self.conf_for(p))]
        pieces += panel.split_relations(self.other_relations(L, p))
        by = (self.back_by.get(body) or {}) if back else {}
        if by:
            fl = self.conf.get("field_labels") or {}
            groups = []
            for label, bs in sorted(by.items(), key=lambda kv: (-len(kv[1]), str(kv[0]))):
                items = "".join(self.conn_item(L, b, self.conn_sub(b, c)) for b in sorted(bs, key=lambda b: (self.conn_year(b, c) or 9999, self.title(b))))
                groups.append(f"<h3>{e(self.mention_head(str(fl.get(label) or label)))} <span class=meta>{len(bs)}</span></h3>"
                              f"<ul class=conns>{items}</ul>")
            pieces.append(("Mentioned in", f"<h2>Mentioned in{pagectx.info('Entries that name this one in a field of their own.')}</h2>{''.join(groups)}"))
        pieces.append(("succession", views.succession(p, c)))
        return pieces

    def views_of(self, L: Links, body: str, p, c) -> tuple[str, str]:
        """The entry's enriched views as the panel (family, offices, assets, organizations, connections, as recorded...)
        and what no tab takes -> (panel html, the rest). The entity page and the Documents page's Local view both draw it."""
        return panel.render(self, self.pieces_of(L, body, p, c), p)

    @staticmethod
    def cut_to(p, doc: str):
        """The entry as one document tells it: its infobox values, relationships and notes whose citations point at that
        document (a source's body). None when nothing of it rests on the document."""
        ns = {ci["n"] for ci in p.get("citations") or () if any(d.get("h") == doc for d in ci.get("docs") or ())}
        if not ns:
            return None
        said = " ".join(ci.get("quote") or "" for ci in p["citations"] if ci["n"] in ns)
        hit = lambda cites: bool(ns & set(cites or ()))
        boxes = [{**b, "values": [v for v in b["values"] if hit(v.get("cites"))]} for b in p["infobox"]]
        q = {**p, "infobox": [b for b in boxes if b["values"]], "relations": [r for r in p["relations"] if hit(r.get("cites"))],
             "notes": [n for n in p["notes"] if n.strip() and n.strip() in said]}
        return q if q["infobox"] or q["relations"] or q["notes"] else None

    DOC_LABELS = {"Offices": "Posts", "Organizations": "Employment"}      # the pills of a document: what it says of a person, not what the page holds
    DOC_KINDS = ("Person", "Place", "PublicBody", "Organization", "Position", "Company", "Event")      # the entity kinds, in this order

    def document_views(self, L: Links, doc: str, bodies, seen=None) -> str:
        """The panel the entity page draws, for what one document says: first one pill per kind of entity the document names
        (`seen` {body: {at, pdf, label}}: where it first names it), then the entity page's pills cut to the records that cite
        the document (each entry in `bodies`), one merged table per section with the entry as its first column. "" when there is nothing."""
        groups, pieces = {}, []
        for b in sorted(bodies, key=lambda b: self.title(b).casefold()):
            q = self.cut_to(self.pages[b], doc)
            if q:
                where = {ci["n"]: next((d.get("at") or "" for d in ci["docs"] if d.get("h") == doc), "") for ci in q["citations"]}
                at = lambda m: docpanel.at_mark(where.get(int(m.group(1))) or "")      # a note's number means nothing here: its place in the document does
                for name, h in self.pieces_of(L, b, q, pagectx.Ctx(self, L, q), back=False):
                    if h and h.strip():
                        groups.setdefault(name, []).append((self.a(L, b), CITE_MARK.sub(at, h)))
        for name, items in groups.items():
            try:
                pieces.append((name, docpanel.merged(items)))
            except ValueError:                                  # a section of a shape the merge does not know stays as the entity page draws it
                pieces += [(name, f"<h3 class=dc-ent>{ent}</h3>{h}") for ent, h in items]
        kinds = sorted({self.pages[b]["schema"] for b in seen or ()}, key=lambda s: (s not in self.DOC_KINDS, self.DOC_KINDS.index(s) if s in self.DOC_KINDS else 0, s))
        tabs = [{"label": self.type_label(s, plural=True), "icon": icons.token(s) or icons.PLACEHOLDER, "sections": ["@" + s], "row": 0} for s in kinds]
        tabs += [{**t, "label": self.DOC_LABELS.get(t["label"], t["label"]), "row": 1} for t in self.conf.get("panel") or panel.TABS if isinstance(t, dict)]
        pieces += [("@" + s, docpanel.entity_pane(self, L, s, seen)) for s in kinds]
        return panel.render(self, pieces, {}, tabs)[0]

    def local_view(self, L: Links, body: str) -> str:
        """The archive's own sections for one entry, as the entity page draws them (the panel, what no tab takes, the
        References): the Documents page's Local view of a Wikipedia source about it. "" when there is nothing."""
        p = self.pages[body]
        c = pagectx.Ctx(self, L, p)
        views_html, rest = self.views_of(L, body, p, c)
        return views_html + rest + views.references(p, c)

    @staticmethod
    def mention_head(label: str) -> str:
        """The field that names an entry, as a phrase: "Involved" -> "Involved in", "Organization" -> "Organization of"."""
        low = label.strip().lower()
        return f"{label} in" if low.endswith(("ed", "ing")) else f"{label} of"

    def conn_year(self, b, c):
        p = self.pages.get(b)
        return pagectx.year(c.first(b, "date") or c.first(b, "birthDate")) if p else None

    def conn_sub(self, b, c) -> str:
        """The line under a connected entry: its kind, and its life or year."""
        p = self.pages.get(b)
        if not p:
            return ""
        bits = [pagectx.type_label(p["schema"]), c.life(b) or (str(self.conn_year(b, c) or ""))]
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
               f"<tr><th>ID</th><td><code>{e(hid.display(row.get('h', '')))}</code></td></tr>"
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
