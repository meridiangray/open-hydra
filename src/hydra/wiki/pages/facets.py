"""facets.py — Domains: the archive's entries by named groupings ("Status: In office", "Born in: 1900s"), each a rule
over the built pages (ported from hydra-docs/previews/prototypes/facets, which the owner chose, 2026-11-19).

A facet is a label, an icon, a colour group, where its values show on a card (`slot`), and a rule turning one entry into
zero or more values. Rules read only what the pages state: a facet with no value for an entry leaves it out. They hold
for any archive (owner, 2026-11-19: nothing fitted to one archive's data):
  - family lines come from Family links whose word the archive's kinship.yaml calls a parent or a child, in any language
  - a recorded family's lines start where it first splits into lines of comparable size: going down from its earliest
    recorded ancestor (along the largest line), the first person with two or more children who have children of their
    own, none of whose lines holds over 90% of the family; "Line of X" is the child X a person descends through, and
    "Generation N" counts from that person (their children: 1). A family that never splits so has neither
  - the group facet is the archive's own groups.yaml grouping, under the label it gives (House, Faction, Team...),
    and a mother's group is the group her own page is in; never words read out of free-text notes
  - "Living" and "In office" are not assumed from a missing death date for someone born over a century ago
  - a post has the role its title earns its holders, its organisation, and "Held" while a holder's term is open; a body
    is in its own organisation and those above it; "Placed in" is the countries of the places an entry is linked to

    compute(wiki) -> {"facets": [{key, label, icon, group, slot, prefix?, limit?}], "entities": [{b, t, s, f: {key: [values]}}]}
"""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import urlsplit
from hydra.schema import loader as schema
from hydra.archive import collmeta
from hydra.wiki.views import pagectx
from hydra.wiki.look import rarity
from hydra.geo.countries import countries
from hydra.wiki.links import Links

#   slot:  pill      the one status mark at the card's top right
#          subtitle  the line under the name (what they are or did)
#          meta      a quiet line of small facts
#          footer    context in small text
#          hidden    filterable only, never drawn on a card
FACETS = {
    "status":         {"label": "Status", "icon": "circle-dot", "group": "state", "slot": "pill"},
    "type":           {"label": "Type", "icon": "layout-grid", "group": "state", "slot": "hidden"},
    "rarity":         {"label": "Rarity", "icon": "gem", "group": "role", "slot": "hidden", "order": rarity.ORDER, "k": rarity.COLOURS},
    "role":           {"label": "Role", "icon": "award", "group": "role", "slot": "subtitle"},
    "body":           {"label": "Organisation", "icon": "building-2", "group": "org", "slot": "footer", "limit": 2},
    "house":          {"label": "Group", "icon": "castle", "group": "kin", "slot": "meta"},
    "generation":     {"label": "Generation", "icon": "layers", "group": "kin", "slot": "meta"},
    "branch":         {"label": "Line of", "icon": "git-fork", "group": "kin", "slot": "meta"},
    "maternal_house": {"label": "Mother's group", "icon": "heart-handshake", "group": "kin", "slot": "footer", "prefix": "Mother's group: "},
    "decade":         {"label": "Born in", "icon": "hourglass", "group": "time", "slot": "meta", "prefix": "b. "},
    "country":        {"label": "Country", "icon": "globe", "group": "org", "slot": "hidden"},
    "placed":         {"label": "Placed in", "icon": "map-pin", "group": "org", "slot": "hidden"},
    "collection":     {"label": "Collection", "icon": "stack-2", "group": "evidence", "slot": "hidden"},
    "source":         {"label": "Cited source", "icon": "newspaper", "group": "evidence", "slot": "hidden"},
    "image":          {"label": "Image", "icon": "user", "group": "evidence", "slot": "hidden"},
    "keys":           {"label": "External ids", "icon": "globe", "group": "evidence", "slot": "hidden"},
}


class Archive:
    """The wiki's pages as the rules read them, with the parent links from Family links (kinship.yaml's words)."""
    def __init__(self, wiki):
        self.wiki = wiki
        self.pages = wiki.pages
        self.listed = {b: wiki.pages[b] for b in sorted(wiki.listed) if b in wiki.pages}
        kin = wiki.kin
        self.parents: dict = defaultdict(list)
        self.children: dict = defaultdict(list)

        def link(parent, child):
            if parent != child and parent not in self.parents[child]:
                self.parents[child].append(parent)
                self.children[parent].append(child)
        for b, p in self.pages.items():
            for r in p.get("relations") or ():
                o = r.get("other")
                if r.get("edge") != "Family" or not o:
                    continue
                w = kin.base(r.get("verb") or "")
                mine = r.get("side") == "source"          # the word describes the other, seen from b
                if kin.is_(w, "parent"):
                    link(o, b) if mine else link(b, o)
                elif kin.is_(w, "child"):
                    link(b, o) if mine else link(o, b)
        self._up: dict = {}
        self._below: dict = {}
        self._head: dict = {}

    def title(self, b) -> str:
        return (self.pages.get(b) or {}).get("title") or str(b)

    def up(self, b, seen=()) -> int:
        """How many generations the archive records above b."""
        if b not in self._up:
            seen = {*seen, b}
            self._up[b] = max((1 + self.up(x, seen) for x in self.parents.get(b, ()) if x not in seen), default=0)
        return self._up[b]

    def line(self, b) -> list:
        """The ancestors from the earliest recorded one down to b, through the parent whose own line goes furthest back
        (the first recorded, when two go as far)."""
        out = [b]
        while True:
            ps = [x for x in self.parents.get(out[-1], ()) if x not in out]
            if not ps:
                return out[::-1]
            out.append(max(ps, key=self.up))

    def below(self, b) -> set:
        """Everyone the archive records as descending from b."""
        if b not in self._below:
            self._below[b] = set()                     # a loop in the links stops here
            out = set()
            for c in self.children.get(b, ()):
                out |= {c} | self.below(c)
            self._below[b] = out
        return self._below[b]

    def head(self, root):
        """Where the family under `root` first splits into lines of comparable size, else None."""
        if root not in self._head:
            x, seen, found = root, set(), None
            while x not in seen:
                seen.add(x)
                kids = [c for c in self.children.get(x, ()) if self.children.get(c)]
                size = {c: 1 + len(self.below(c)) for c in self.children.get(x, ())}
                if len(kids) >= 2 and max(size.values()) <= SHARE * sum(size.values()):
                    found = x
                    break
                if not kids:
                    break
                x = max(kids, key=lambda c: size[c])
            self._head[root] = found
        return self._head[root]

    def lineage(self, b):
        """(the head of b's family's lines, the child of it b descends through, b's generation from it), else None."""
        line = self.line(b)
        h = self.head(line[0])
        if h is None or h not in line or line.index(h) == len(line) - 1:
            return None
        i = line.index(h)
        return h, line[i + 1], len(line) - 1 - i


SHARE = 0.9                                       # a split where one line holds more than this of the family is not one


def prop(p, name) -> list[dict]:
    for box in p["infobox"]:
        if box["prop"] == name:
            return box["values"]
    return []


def first(p, name) -> str:
    v = prop(p, name)
    return str(v[0].get("value") or "") if v else ""


def year(s) -> int | None:
    m = re.search(r"\d{4}", str(s or ""))
    return int(m.group()) if m else None


# ------------------------------------------------------------------------------------------------ the rules

CENTURY = 100                                     # born longer ago than this, no death date: not presumed living


def _old(p) -> bool:
    import datetime
    y = year(first(p, "birthDate"))
    return bool(y) and datetime.date.today().year - y > CENTURY


def _is(p, kind) -> bool:
    try:
        return schema.is_a(p["schema"], kind)
    except Exception:
        return False


def status(a: Archive, p) -> list[str]:
    if _is(p, "Position"):                         # held: a holder's term is open (no end), the holder not dead
        for r in p["relations"]:
            h = a.pages.get(r.get("other")) or {}
            if r["edge"] == "Occupancy" and r["side"] == "target" and not r.get("endDate") and h \
                    and not first(h, "deathDate") and not _old(h):
                return ["Held"]
        return []
    if p["schema"] != "Person":
        return []
    if first(p, "deathDate"):
        return ["Deceased"]
    if _old(p):                                   # a missing death date is a gap in the record, not a life
        return []
    terms = [r for r in p["relations"] if r["edge"] == "Occupancy" and r["side"] == "source"]
    if any(not r.get("endDate") for r in terms):
        return ["In office"]
    return ["Living"] if first(p, "birthDate") else []


def generation(a: Archive, p) -> list[str]:
    """Generation N: N generations below where the person's recorded family splits into its lines."""
    got = a.lineage(p["body"]) if p["schema"] == "Person" else None
    return [f"Generation {got[2]}"] if got else []


def branch(a: Archive, p) -> list[str]:
    """Line of X: the line of the family the person descends through (X, a child of where the family splits)."""
    got = a.lineage(p["body"]) if p["schema"] == "Person" else None
    return [f"Line of {a.title(got[1])}"] if got else []


def maternal_house(a: Archive, p) -> list[str]:
    """The groups (groups.yaml) a person's mother is in, as her own page has them."""
    kin = a.wiki.kin
    for r in p["relations"]:
        o = r.get("other")
        if r["edge"] == "Family" and r["side"] == "source" and o and kin.is_(kin.base(r.get("verb") or ""), "parent") \
                and kin.gender(kin.base(r.get("verb") or "")) == "female":
            return house(a, a.pages.get(o) or {"body": o})
    return []


def decade(a: Archive, p) -> list[str]:
    y = year(first(p, "birthDate"))
    return [f"{y // 10 * 10}s"] if y and p["schema"] == "Person" else []


def _up_from(a: Archive, org) -> list[str]:
    """A body, then the body it is a unit of (Membership), and so on up."""
    out, seen = [], set()
    while org and org not in seen and org in a.pages:
        seen.add(org)
        out.append(a.title(org))
        org = next((x["other"] for x in a.pages[org]["relations"]
                    if x["edge"] == "Membership" and x["side"] == "source" and x.get("other")), None)
    return out


def body(a: Archive, p) -> list[str]:
    """The organisations an entry is in: a person's through the posts they hold, a post's its own, a body itself."""
    posts = [p] if _is(p, "Position") else [a.pages.get(r["other"]) or {"infobox": []} for r in p["relations"]
                                              if r["edge"] == "Occupancy" and r["side"] == "source" and r.get("other")]
    out = _up_from(a, p["body"]) if _is(p, "Organization") else []
    for post in posts:
        for v in prop(post, "organization"):
            out += _up_from(a, v.get("h"))
    return list(dict.fromkeys(out))


def _site(url) -> str:
    host = urlsplit(str(url or "")).netloc.lower().removeprefix("www.")
    return "Wikipedia" if host == "wikipedia.org" or host.endswith(".wikipedia.org") else host


def source(a: Archive, p) -> list[str]:
    """The publications an entry cites: each source's publisher, else its site; never one article's own title."""
    out = []
    for ci in p["citations"]:
        out += [_site(u) for u in ci["urls"]]
        for d in ci["docs"]:
            doc = a.pages.get(d.get("h")) if d.get("h") else None
            if doc:
                pub = first(doc, "publisher").strip()
                if re.fullmatch(r"(?i)(https?://)?[\w.-]+\.[a-z]{2,}/?", pub):        # a publisher written as its address
                    pub = _site(pub if "//" in pub else "//" + pub)
                out.append(pub or _site(first(doc, "sourceUrl")))
    return list(dict.fromkeys(x for x in out if x))[:6]


def image(a: Archive, p) -> list[str]:
    kinds = sorted({m["kind"] for m in p.get("media", [])})
    return [k.capitalize() for k in kinds] or ["No image"]


def keys(a: Archive, p) -> list[str]:
    return sorted({k["ns"] for k in p.get("keys") or ()}) or ["None"]


def role(a: Archive, p) -> list[str]:
    """Role and domain: the badges the wiki derives for a person (their post titles and occupations, by the badge rules);
    for a post, the one its own title earns its holders."""
    if p["schema"] != "Person" and not _is(p, "Position"):
        return []
    c = pagectx.Ctx(a.wiki, Links(static=False), p)
    bd = c.reg.badges
    keys = bd.derive(a.wiki, p, c) if p["schema"] == "Person" else [k for k in [bd.of_post(p.get("title") or "")] if k]
    return [bd.rules[k].get("label") or k for k in keys]


def type_(a: Archive, p) -> list[str]:
    return [a.wiki.type_label(p["schema"], plural=True)]


def house(a: Archive, p) -> list[str]:
    """The groups the archive's groups.yaml puts the entry in."""
    return [key for kind, key in a.wiki.page_cats.get(p["body"], ()) if kind == "group"]


def collection(a: Archive, p) -> list[str]:
    return list(dict.fromkeys(collmeta.collection_title(a.wiki.root, c) for c in p.get("collection") or ()))


def country(a: Archive, p) -> list[str]:
    names = countries()
    out = []
    for k in ("country", "nationality", "citizenship", "jurisdiction"):
        for v in prop(p, k):
            c = str(v.get("value") or "").lower()
            if c in names:
                out.append(names[c][0])
    return list(dict.fromkeys(out))


def placed(a: Archive, p) -> list[str]:
    """The countries of the places the entry is linked to (GeoLink): a place's own country, or the place when it is one."""
    names = countries()
    out = []
    for r in p["relations"]:
        if r["edge"] != "GeoLink" or r["side"] != "source" or not r.get("other"):
            continue
        g = a.pages.get(r["other"]) or {"infobox": [], "keys": []}
        codes = [str(v.get("value") or "").lower() for v in prop(g, "country")]
        codes += [str(k.get("key") or "").lower() for k in g.get("keys") or () if k.get("ns") == "iso3166"]
        out += [names[c][0] for c in codes if c in names]
    return list(dict.fromkeys(out))


def rarity_(a: Archive, p) -> list[str]:
    """Legendary ... Common, set on the entry or from a position or archetype; Unrated for the rest (a facet that starts unticked)."""
    return rarity.facet(a.wiki, p["body"])


RULES = {"rarity": rarity_, "placed": placed, "status": status, "type": type_, "role": role, "generation": generation, "branch": branch, "maternal_house": maternal_house,
         "decade": decade, "body": body, "source": source, "image": image, "keys": keys, "house": house,
         "collection": collection, "country": country}


def compute(wiki) -> dict:
    """Every listed entry's facet values (a facet with none is left out), and the facets that have any."""
    a = Archive(wiki)
    rated = bool(rarity.resolver(wiki).all())          # no rating anywhere: no facet, as no value leaves a facet out
    ents = []
    for b, p in sorted(a.listed.items(), key=lambda kv: (kv[1].get("title", "").casefold(), kv[0])):
        vals = {}
        for k in FACETS:
            if k == "rarity" and not rated:
                continue
            try:
                got = RULES[k](a, p)
            except Exception:                          # a rule that cannot read this page says nothing about it
                got = []
            if got:
                vals[k] = got
        ents.append({"b": b, "t": p.get("title") or b, "s": wiki.type_label(p["schema"]), "f": vals})
    used = {k for e in ents for k in e["f"]}
    own = next((str(g["label"]) for g in wiki.groups.values() if g.get("label")), "")      # groups.yaml's word for a group
    named = {"house": own, "maternal_house": own and f"Mother's {own.lower()}"}
    out = []
    for k, v in FACETS.items():
        if k in used:
            f = {"key": k, **v}
            if k == "rarity":
                f["m"] = rarity.gems(wiki)             # a level shows as its gem, the name in the hover
            if named.get(k):
                f["label"] = named[k]
                if "prefix" in f:
                    f["prefix"] = named[k] + ": "
            out.append(f)
    return {"facets": out, "entities": ents}
