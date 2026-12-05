"""wiki/model.py — `WikiModel`: what the wiki knows of one archive. It reads the build's output once (pages, canon,
report, the page's categories, names, years, facts), the archive's rules files (keys, vocabularies, kinship, groups,
capacity, `wiki.yaml`) and answers questions about them: a page's title and status, the config and the lookups a page
renders with, a search. `Wiki` (site.py) adds the pages drawn from it. One model per process: every handler is handed
the same object, and the caches it keeps (`on_org`, `provenance`, `source_catalog`, the rules) live on it.
"""
from __future__ import annotations

import difflib
import urllib.parse
from collections import defaultdict
from functools import cached_property
from pathlib import Path

from hydra.enrich import enrichlog
from hydra.identity import types as htypes
from hydra.sources import provenance
from hydra.schema import loader as hschema, standards, kinship, keys, vocab
from hydra.archive import collmeta, layout, resources, yamlcache
from hydra.records import entities
from hydra.universe import hid
from hydra.universe import layer as U
from hydra.wiki import declared, roles
from hydra.wiki.configgate import CONFIG_GATE
from hydra.wiki.views import deals, org, methods as views, pagectx
from hydra.wiki.pages import sourcebrowser
from hydra.wiki.look import badges, flags, icons
from hydra.sources.sourcetitle import scrub
from hydra.wiki.links import Links
from hydra.wiki import conf as wconf, reg as wreg


class WikiModel:

    writable = False                     # the live server sets it: the archive may be written from the browser (D6, D7)

    def __init__(self, root, states=("c", "p", "d"), build=True):
        self.root = Path(root)
        hschema.ensure_for(self.root)
        try:
            self.catalog = cat = entities.catalog(self.root, build=build)          # the last build, current (S6): read only, so each page is copied
        except entities.Stale:                                      # the pages are older than the canon: not readable as they are, so built first
            if build:
                raise
            self.catalog = cat = entities.catalog(self.root)
        if not cat.report:
            raise SystemExit(f"hydra: {self.root} has no universe build; build it first: hydra-ctl universe build {self.root}")
        self.pages = {b: dict(p) for b, p in cat.pages.items() if p["state"] in states}
        self.pages = enrichlog.suppress(root, self.pages)
        for p in self.pages.values():
            if isinstance(p.get("title"), str) and len(p["title"]) > 30:
                p["title"] = scrub(p["title"])
        # in scope (scope.yaml): listed and linked. Context pages still open at their address,
        # but are named as text elsewhere and listed nowhere
        self.listed = {b for b, p in self.pages.items() if (p.get("scope") or {}).get("in", True)}
        self.canon = cat.canon
        self.report = cat.report
        self.generation = cat.build_id                      # G13: the pages build this wiki reads (P2)
        self.conf = self._conf()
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
        self.search_rows = [r for r in cat.search_rows if r["b"] in self.pages]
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
        pagectx.STD = standards.load(self.root)           # this archive's labels and demonyms over ISO's
        self.years = self._years()
        self.facts = self._facts()
        self.cats = defaultdict(set)
        self.page_cats = {}
        for b, p in self.pages.items():
            self.page_cats[b] = views.categories(p, pagectx.Ctx(self, None, p))
            for kind, key in self.page_cats[b] if b in self.listed else ():
                self.cats[(kind, key)].add(b)
            if b in self.listed:
                self.cats[("type", p["schema"])].add(b)   # /c/type/<schema>: every entry of a kind

    @cached_property
    def on_org(self) -> set:
        """The pages the org chart shows: its bodies and the people on their cards."""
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
            f = self.root / layout.CAPACITY
            f = f if f.is_file() else resources.TEMPLATE / layout.CAPACITY
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
            self._capacity = doc if isinstance(doc, dict) else {}
        return self._capacity

    def _rules(self, rel: str) -> dict:
        """A rules file: the archive's own, else the one hydra ships; {} when neither parses."""
        import yaml
        f = self.root / rel
        f = f if f.is_file() else resources.TEMPLATE / rel
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
        return doc if isinstance(doc, dict) else {}

    @cached_property
    def kin(self):
        """.hydra/rules/kinship.yaml: what each Family word says."""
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

    @property
    def provenance(self) -> dict:
        if not hasattr(self, "_prov"):
            self._prov = provenance.report(self.catalog.pages, top=40)
        return self._prov

    @cached_property
    def source_catalog(self):
        return sourcebrowser.catalog(self)

    @cached_property
    def keyconf(self) -> dict:
        """.hydra/rules/keys.yaml: the namespaces of the keys entries carry."""
        return keys.load(self.root)

    def page_of_key(self, value: str):
        """`wikidata:Q57340` (written any way the namespace compares equal) -> its page's body, or None."""
        k = keys.text(self.keyconf, value)
        return self.by_key.get(k) if k else None

    @cached_property
    def vocab(self) -> dict:
        """.hydra/rules/vocabularies.yaml: what each status and capacity word means."""
        return vocab.load(self.root)

    def _conf(self) -> dict:
        """`wiki.yaml` in the archive folder, when there is one: what the reader may rearrange.
        Read so far: `chips` (which labels under the title, in order), `badges` (a token's wording; null hides it),
        `sections`, `navboxes`, `layout` (`column` (the default): an entry's side box keeps a column of its own, with the Suggestions strip pinned at the bottom of the window while the infobox scrolls under it; both float in the page where the window is narrow), `landing` (the main page's sections, in order), `panel` (an entry's views and
        their buttons: a list of {label, icon, sections, titles}; see panel.py), `about`, `view` (the view a project opens at: wiki, radial...; hydra_desktop.new.VIEWS), `radial` (what its filters start with; see radial.py), and `theme`:
            theme:
              base: dune                      # shore | dune | tide | tan | light, a theme file's or a VS Code theme's name (wiki/look/themes.py; `--theme` overrides)
              fonts: {heading: "Georgia, serif", body: "system-ui, sans-serif"}
              radius: 12px
              light: {link: "#0f4a44", accent: "#c87a4f"}      # any colour variable of the theme
              dark: {bg: "#1b1614"}"""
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
            c = pagectx.Ctx(self, None, p)
            for prop, kind in (("birthDate", "births"), ("deathDate", "deaths")):
                y = pagectx.year(c.first(b, prop))
                if y:
                    out[y].append((kind, b, None))
            for r in c.rels(p, c.reg.roles.TENURE, "source"):
                for prop, kind in (("startDate", "took"), ("endDate", "left")):
                    y = pagectx.year(r.get(prop) or (r.get("date") if kind == "took" else None))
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

    def source_name(self, member: str) -> str:
        """A member as a reader knows it: this archive is its title, not `self`."""
        return self.report["title"] if member == U.SELF else member

    def type_label(self, schema: str, plural: bool = False) -> str:
        return pagectx.type_label(schema, plural)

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
            f = self.root / layout.DIRECTION
            f = f if f.is_file() else resources.TEMPLATE / layout.DIRECTION
            doc = (yamlcache.load(f) or {}) if f.is_file() else {}
            self._dir = (set(doc.get("above") or []), set(doc.get("lateral") or []))
        return self._dir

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
