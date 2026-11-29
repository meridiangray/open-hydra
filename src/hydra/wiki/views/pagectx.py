"""views/pagectx.py: what every display method shares: the code lists, the formatters, the images, and `Ctx`, the context
one page is drawn in (the wiki, the link maker, the page, and the reads of other pages a method needs).

`STD` is reassigned per archive by `Wiki` on load: read it as `pagectx.STD`, never `from ... import STD`.
"""
from __future__ import annotations

import html
import re

from hydra.schema import dates, standards
from hydra.wiki import roles
from hydra.wiki.pages import archiveconf, uiprefs
from hydra.wiki.look import assets, icons, flags

e = html.escape


STD = standards.load()        # the archive's code lists (ISO names, demonyms): Wiki sets its own on load


# A badge token is an icon's file name. The build gives every node one for its schema (the domain
# chip shows those) and one flag-xx per country; any other token comes from hints.yaml. A label here
# words a hint token; None hides it. (chips.BADGES is this same dict.)
BADGES = {"crown": "Crown", "star-2": "Deputy"}


TYPES = {"Person": ("Person", "People"), "PublicBody": ("Public body", "Public bodies"),
         "Organization": ("Organization", "Organizations"), "Company": ("Company", "Companies"),
         "LegalEntity": ("Legal entity", "Legal entities"), "Position": ("Office", "Offices"),
         "Document": ("Document", "Documents"), "Address": ("Address", "Addresses"),
         "Event": ("Event", "Events"), "Vehicle": ("Vehicle", "Vehicles"), "Asset": ("Asset", "Assets"),
         "RealEstate": ("Real estate", "Real estate"), "Vessel": ("Vessel", "Vessels")}


def type_label(schema: str, plural: bool = False) -> str:
    """An FtM type as a reader says it: `PublicBody` -> "Public body" / "Public bodies"."""
    if schema in TYPES:
        return TYPES[schema][1 if plural else 0]
    words = re.sub(r"(?<!^)(?=[A-Z])", " ", schema or "").capitalize()
    return (words + "s") if plural and words else words


def country(code: str) -> str:
    """A country code as a reader says it: ISO 3166 (current or former), or standards.yaml's name."""
    return STD.label("country", code)


def country_html(code: str) -> str:
    """A country as a reader sees it: its flag, when there is one to draw, then its name."""
    return flags.img(code) + e(country(code))


def coded(kind: str, code: str) -> str:
    """A code of any standard (currency, language, script...) as a reader says it."""
    return STD.label(kind, code)


year = dates.year

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def long_date(iso: str) -> str:
    """'2026-11-05' -> '5 November 2026'; anything else as it is."""
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", iso or "")
    return f"{int(m[3])} {MONTHS[int(m[2]) - 1]} {m[1]}" if m and 1 <= int(m[2]) <= 12 else (iso or "")


def span(a, b, approx=None) -> str:
    """"2008–2014", with a record's `_meta.approx` qualifiers when given: ("c. 1748", None)."""
    ap = approx or {}
    a = dates.show(a, ap.get("startDate") or ap.get("date")) if a else a
    b = dates.show(b, ap.get("endDate")) if b else b
    return "–".join(str(x) for x in (a, b) if x) if (a or b) else ""


# Which kind of image a place wants, best first. A person's page leads with the portrait, a body's with its logo;
# a small picture beside a name (a table row, a card) takes a thumb before a full portrait.
PERSON_FIRST = ("portrait", "thumb", "logo")
BODY_FIRST = ("logo", "portrait", "thumb")
SMALL = ("thumb", "portrait", "logo")


def media(p) -> list[dict]:
    """[{kind, path}] of a page's images; pages built before `media` existed give their `images` with no kind."""
    return p.get("media") or [{"kind": "", "path": i} for i in p.get("images") or []]


def images(p, small: bool = False) -> list[dict]:
    """The page's images, the kind this place wants first (the order of one kind is the order the rules gave)."""
    want = SMALL if small else PERSON_FIRST if p.get("schema") == roles.PERSON else BODY_FIRST
    rank = lambda m: want.index(m["kind"]) if m["kind"] in want else len(want)
    return sorted(media(p), key=rank)


def image(p, small: bool = False) -> str | None:
    """The one image to show for a page, or None."""
    got = images(p, small)
    return got[0]["path"] if got else None


class Ctx:
    def __init__(self, wiki, L, page):
        self.wiki, self.L, self.p = wiki, L, page
        self.reg = wiki.reg_for(page)                  # the compiled lookups for this page's collection

    # -- reading other pages
    def page(self, b):
        return self.wiki.pages.get(b)

    def a(self, b) -> str:
        return self.wiki.a(self.L, b)

    def values(self, b_or_page, prop) -> list[dict]:
        p = b_or_page if isinstance(b_or_page, dict) else self.page(b_or_page)
        for box in (p or {}).get("infobox") or []:
            if box["prop"] == prop:
                return box["values"]
        return []

    def first(self, b, prop):
        v = self.values(b, prop)
        return (v[0].get("value") or v[0].get("h")) if v else None

    def life(self, b) -> str:
        if not b:
            return ""
        born, died = year(self.first(b, "birthDate")), year(self.first(b, "deathDate"))
        if born and died:
            return f"{born}–{died}"
        return f"b. {born}" if born else (f"d. {died}" if died else "")

    def rels(self, p, edge, side=None, verbs=None) -> list[dict]:
        return [r for r in p["relations"] if r.get("edge") == edge and (side is None or r.get("side") == side)
                and (verbs is None or r["verb"] in verbs)]

    def sup(self, ns) -> str:
        return self.wiki.sup(ns)

    def year_link(self, y) -> str:
        return f"<a href='{self.L.year(y)}'>{y}</a>" if y in self.wiki.years else str(y)

    def kin(self, p, kind) -> str:
        """How a page words a relative by their recorded gender (kinship.yaml `names`): kind
        "child" (or "son") -> son / daughter / child, "sibling" -> brother / sister / sibling."""
        g = self.first(p["body"] if isinstance(p, dict) else p, "gender")
        return self.wiki.kin.name({"son": "child"}.get(kind, kind), g)

    # -- derived
    def holders(self, post) -> list[dict]:
        """A post's terms, earliest first; terms without any year last."""
        p = self.page(post)
        if not p:
            return []
        terms = self.rels(p, self.reg.roles.TENURE, "target")
        key = lambda r: (year(r.get("startDate") or r.get("date") or r.get("endDate")) or 99999, self.wiki.title(r))
        return sorted(terms, key=key)

    def parents(self, p) -> dict:
        """{"father": r, "mother": r} ("parent" when no gender is known), read both ways a Family
        record can be written: a parent word on the child's record ("father"), or a child word on
        the parent's ("son"). The words are kinship.yaml's."""
        k, out = self.wiki.kin, {}
        for r in p["relations"]:
            if r.get("edge") != self.reg.roles.KIN:
                continue
            v = r["verb"]
            if r.get("side") == "source" and k.is_(v, "parent"):          # the relative is p's parent
                g = k.gender(v) or self.first(r.get("other"), "gender")
            elif r.get("side") == "target" and str(v).endswith(" of") and k.is_(v, "child"):   # p is the record's child
                g = self.first(r.get("other"), "gender")
            else:
                continue
            out.setdefault(k.name("parent", g), r)
        return out

    def children(self, p) -> list[dict]:
        k = self.wiki.kin
        kids = [r for r in p["relations"] if r.get("edge") == self.reg.roles.KIN and (
                (r.get("side") == "target" and str(r["verb"]).endswith(" of") and k.is_(r["verb"], "parent"))
                or (r.get("side") == "source" and k.is_(r["verb"], "child")))]
        return sorted({r.get("other") or ("name", r.get("name")): r for r in kids}.values(),
                      key=lambda r: (year(self.first(r.get("other"), "birthDate")) or 99999, self.wiki.title(r)))

    def other_parent(self, p, kid) -> str | None:
        kp = self.page(kid.get("other")) or {"relations": []}
        return next((x["other"] for x in self.parents(kp).values() if x.get("other") and x["other"] != p["body"]), None)

    def stated_spouses(self, p) -> list[dict]:
        """The explicit spouse edges the records state (a Family record saying spouse), as relations."""
        k = self.wiki.kin
        return [r for r in p["relations"] if r.get("edge") == self.reg.roles.KIN and r.get("other")
                and r["other"] != p["body"] and k.is_(r["verb"], "spouse")]

    def spouses(self, p) -> list[tuple[str | None, list[dict]]]:
        """[(other parent or stated spouse, their children)] in order of the first child's birth.
        A spouse comes from an explicit Family edge, or is read from shared children (marked
        as such by the caller when no explicit record exists). None: other parent unknown."""
        groups = {}
        for r in self.children(p):
            groups.setdefault(self.other_parent(p, r), []).append(r)
        out = sorted(groups.items(), key=lambda kv: kv[0] is None)
        known = {g[0] for g in out}
        return out + [(r["other"], []) for r in self.stated_spouses(p) if r["other"] not in known]

    def siblings(self, p) -> list[tuple[str, list[dict]]]:
        """[(label, rels)]: the children of either recorded parent — full when they share every
        recorded parent (both recorded: "Full siblings"), half by the one they share — plus the
        explicit sibling edges ("Siblings")."""
        par = self.parents(p)
        known = {kk: r["other"] for kk, r in par.items() if r.get("other")}
        kids: dict[str, dict] = {}
        for b in known.values():
            for r in self.children(self.page(b) or {"relations": []}):
                if r.get("other") and r["other"] != p["body"]:
                    kids.setdefault(r["other"], r)
        stated = [r for r in p["relations"] if r.get("edge") == self.reg.roles.KIN and r.get("other")
                  and r["other"] != p["body"] and self.wiki.kin.is_(r["verb"], "sibling")]
        for r in stated:
            kids.setdefault(r["other"], r)
        full, paternal, maternal, plain = [], [], [], []
        for b, r in sorted(kids.items(), key=lambda kv: (year(self.first(kv[0], "birthDate")) or 99999,
                                                       self.wiki.title(kv[1]))):
            theirs = {x["other"] for x in self.parents(self.page(b) or {"relations": []}).values() if x.get("other")}
            shared = set(known.values()) & theirs
            if shared and shared == set(known.values()) and len(known) == 2:
                full.append(r)
            elif shared:
                (paternal if known.get("father") in shared else maternal).append(r) \
                    if len(known) == 2 else plain.append(r)
            else:
                plain.append(r)
        return [x for x in (("Full siblings", full), ("Siblings", plain),
                            ("Paternal half-siblings", paternal), ("Maternal half-siblings", maternal)) if x[1]]

    def is_latest(self, who: str, term) -> bool:
        """Is `term` (read from person `who`'s page) the last term of its post? The post's own
        page holds the same term as another dict, so it is matched by holder and dates."""
        last = (self.holders(term["other"]) or [None])[-1]
        return bool(last) and (last["other"], last.get("startDate"), last.get("endDate")) \
            == (who, term.get("startDate"), term.get("endDate"))

    def incumbent(self, term) -> bool:
        """The last term of a post, begun, with no end and no death recorded."""
        return bool(year(term.get("startDate") or term.get("date")) and not term.get("endDate")
                    and term.get("other") and not self.first(term["other"], "deathDate"))


def _photo_slot(c: "Ctx", p, has: bool) -> str:
    """D7: in Editor view, an empty infobox shows a dashed square to drop a picture on; a picture shows a replace button.
    Either says what the picture is to the entry, Photo or Logo (a body starts on Logo), so a logo is kept as its logo."""
    ic = icons.svg(c.wiki.root, "image", 22 if not has else 14)
    start = archiveconf.upload_kind(p["schema"])
    kinds = "".join(f"<button type=button data-k={k} aria-pressed={'true' if k == start else 'false'}>{e(t)}</button>"
                    for k, t in archiveconf.UPLOAD_KINDS.items())
    zone = (f"<div class='photo{' has' if has else ''} m-only' data-body='{e(p['body'])}' data-kind={start} role=button tabindex=0 "
            f"aria-label='{'Add or replace a picture' if has else 'Add a picture'}'>{ic}"
            f"<span class=ph-kind role=group aria-label='What the picture is'>{kinds}</span>"
            f"<input type=file accept='image/*' hidden>{assets.tag('photo.js')}</div>")
    return zone if has else f"<tr class=m-only><td colspan=2 class=img>{zone}</td></tr>"


def credit_line(cr: dict | None) -> str:
    """An image's credit under it: the author, linked to the file's page, and the licence (from `<image>.credit.json`)."""
    if not cr:
        return ""
    who = e(cr.get("artist") or "")
    if who and cr.get("commons"):
        who = f"<a href='{e(cr['commons'])}' rel=noopener>{who}</a>"
    lic = e(cr.get("licence") or "")
    if lic and cr.get("licence_url"):
        lic = f"<a href='{e(cr['licence_url'])}' rel=noopener>{lic}</a>"
    text = ", ".join(x for x in (who, lic) if x)
    return f"<figcaption class=credit>{text}</figcaption>" if text else ""


def cycle(c: "Ctx", p) -> str:
    """The infobox's picture: the best image, and when the page has more, buttons to step through them (all are
    shown one under another when scripts are off). The kind is the caption: portrait, logo, thumb."""
    got = images(p)
    can = not c.L.static and getattr(c.wiki, "writable", False)                 # D7: the live server, writable
    if not got:
        return _photo_slot(c, p, False) if can else ""
    several = len(got) > 1
    def cap(m):
        kind = f"<figcaption>{e(m['kind'])}</figcaption>" if several and m["kind"] else ""
        return kind + credit_line(m.get("credit"))
    imgs = "".join(f"<figure><img src='{c.L.asset(m['path'])}' alt='' loading=lazy>{cap(m)}</figure>" for m in got)
    if len(got) < 2:
        return f"<tr><td colspan=2 class=img>{imgs}{_photo_slot(c, p, True) if can else ''}</td></tr>"
    return (f"<tr><td colspan=2 class=img><div class=cycle data-n={len(got)}>{imgs}"
            "<div class=cyclebar><button type=button class=prev aria-label='Previous image'>‹</button>"
            f"<span class=pos>1 / {len(got)}</span>"
            "<button type=button class=next aria-label='Next image'>›</button></div>"
            f"{assets.tag('cycle.js')}</div>{_photo_slot(c, p, True) if can else ''}</td></tr>")


def info(text: str) -> str:
    """A small "i" beside a heading: the standing explanation of a section, as a tooltip rather than a paragraph."""
    return f" <span class=info tabindex=0 role=note title='{e(text)}' aria-label='{e(text)}'>i</span>"


def _offices(p, c: Ctx) -> list[dict]:
    terms = c.rels(p, c.reg.roles.TENURE, "source")
    return sorted(terms, key=lambda r: (year(r.get("startDate") or r.get("date")) or 99999, c.wiki.title(r)))


# B98: Settings > Content. Wikidata's own contribution to a page: a value every one of whose cited records sits in the
# `wikidata` collection (what Compare / wikidata_import writes; the same mark universe/pages.py keeps for `lead_wd`). A value the
# archive also states, or states alone, cites another record and is not one.
def from_wikidata(p, cites) -> bool:
    rows = {r.get("n"): r for r in (p or {}).get("citations") or ()}
    return bool(cites) and all((rows.get(n) or {}).get("collection") == "wikidata" for n in cites)


def reader_hides(root, what: str) -> bool:
    """The reader's Hide choice for "wikidata" or "wikipedia", as the server keeps it (uiprefs); only for what is drawn per request, never a cached page."""
    return uiprefs.load(root).get("hydra-" + what) == "hide"
