"""views/methods.py (imported as `views`) — the display methods: how one page's data becomes Wikipedia sections.

Each method takes the page and a Ctx (every page, the link maker, the page's
footnotes) and returns HTML, or "" when the page has nothing for it. They say
only what the records say: a sentence is assembled from values, and every
value keeps its footnote back to the record that supplied it.

    method        what it shows                                   from
    hatnote       "Not to be confused with ..." (same name)       also
    lead          the opening sentence                            dates, offices, parents
    infobox       a schema's own rows, then any other value       properties, images, relations
    offices       offices held, term and time in office           Occupancy
    holders       a post's numbered officeholders, incumbent      Occupancy, the post's side
    positions     the posts inside a body, latest holder each      Position.organization
    family        parents, siblings, issue by the other parent    Family father / mother
    succession    preceded by | office | succeeded by boxes       Occupancy, ordered per post
    timeline      dated events in order, years linked              dates, terms
    recorded      the "as recorded" lines, verbatim               notes
    references    footnotes with their quote, document, link      citations
    links         external links, deduplicated and named           urls in records and notes
    categories    births, deaths, office, group, member, type     all of the above, groups.yaml

    lifebar       birth to death with the offices as bars         dates, terms        (visuals.py)
    ancestors     parents, grandparents, great-grandparents       Family father / mother
    navboxes      the foot boxes: a post's holders, a group        Occupancy, groups.yaml, collections

Which methods a page gets: METHODS by schema (names, in order), over which wiki.yaml `sections:` may say otherwise.
"""
from __future__ import annotations

import html
import re
import urllib.parse
from collections import defaultdict

from hydra.sources import citations as hcitations
from hydra.records import reading as hreading
from hydra.schema import dates, kinship, keys as hkeys
from hydra.text import a as article, norm_text
from hydra.schema import loader as hschema
from hydra.wiki import roles
from hydra.wiki.pages import sourcebrowser as sb
from hydra.wiki.look import assets, icons
from hydra.wiki.reg import Roles
from hydra.wiki.look import badges as dbadges, rarity
from hydra.wiki.views import cardcfg, pagectx
from hydra.wiki.views.pagectx import (BADGES, Ctx, _offices, coded, country, country_html, cycle, image, info, span,
                                      type_label, year)

e = html.escape

NOTE_LINE = re.compile(r"^([A-Z][A-Za-z ]{1,30}):\s*(.+)$")
URL = re.compile(r"\[?(https?://[^\s\]\)>,]+)\]?")
DERIVED = re.compile(r"derived from (the |office )?title", re.I)      # the importer's remark on a record it made
AS_RECORDED = re.compile(r"^(?:as recorded|recorded as|roles? as recorded)\s*:\s*", re.I)  # a note's label, already shown under "As recorded"


# --------------------------------------------------------------------- methods

def hatnote(p, c: Ctx) -> str:
    out = []
    if p["also"]:
        others = ", ".join(f"{c.a(b)}{' (' + c.life(b) + ')' if c.life(b) else ''}" for b in p["also"])
        out.append(f"<div class=hatnote>Not to be confused with {others}. "
                   f"<a href='{c.L.talk(p['body'])}'>Same name, not merged: review</a></div>")
    key = c.wiki.name_key(p["title"])
    if len(c.wiki.names.get(key, ())) > 1 and set(c.wiki.names[key]) - {p["body"], *p["also"]}:
        out.append(f"<div class=hatnote>For other entries named {e(p['title'])}, see "
                   f"<a href='{c.L.name(key)}'>{e(p['title'])} (disambiguation)</a>.</div>")
    return "".join(out)


LEAD: dict = {}                                     # wiki.yaml `lead:`: {schema: template, or False for none}
LEAD_SLOTS = {"name", "life", "was", "demonym", "offices", "office_count", "more", "parents", "kin",       # a person
              "org", "holders", "since", "latest", "latest_from",                                        # a position
              "kind", "country", "posts"}                                                                  # a body


def configure_lead(given: dict | None) -> None:
    """wiki.yaml `lead: {Person: "{name} {life} held {offices}[; {kin} of {parents}].", Position: false}`: the opening
    sentence of a page. `[...]` vanishes when a slot inside it is empty; False writes no sentence. Slots: LEAD_SLOTS."""
    if given is not None and not isinstance(given, dict):
        raise ValueError("wiki.yaml lead: must be a mapping of schema name to a template (or false)")
    for k, t in (given or {}).items():
        if t is False:
            continue
        if not isinstance(t, str):
            raise ValueError(f"wiki.yaml lead: {k}: a template string, or false")
        if bad := set(re.findall(r"\{(\w+)\}", t)) - LEAD_SLOTS:
            raise ValueError(f"wiki.yaml lead: {k}: unknown slot(s) {sorted(bad)}; known: {sorted(LEAD_SLOTS)}")
    LEAD.clear()
    LEAD.update({str(k): t for k, t in (given or {}).items()})


def _lead_tpl(schema: str):
    for n in hschema.ancestors(schema) or (schema,):
        if n in LEAD:
            return LEAD[n]
    return None


def fill(tpl: str, slots: dict) -> str:
    t = e(tpl)
    t = re.sub(r"\[([^\[\]]*)\]", lambda m: m.group(1) if all(slots.get(n) for n in re.findall(r"\{(\w+)\}", m.group(1))) else "", t)
    t = re.sub(r"\{(\w+)\}", lambda m: str(slots.get(m.group(1), "")), t)
    return re.sub(r"\s+", " ", t).strip()


def _sentence(t: str) -> str:
    """A value that is wholly lowercase starts with a capital; any other value is left as it was written."""
    return t[:1].upper() + t[1:] if t and t == t.lower() and t[0].isalpha() else t


_TABLE = re.compile(r"<table class=(?:'[^']*(?:wikitable|succession)[^']*'|wikitable|succession)>.*?</table>", re.S)


def wrap_tables(html_: str) -> str:
    """An entry's tables each in a scroll wrapper: the wrapper takes the room beside the side box (it never runs under
    it), a table too wide for the article scrolls inside it."""
    return _TABLE.sub(lambda m: f"<div class=twrap>{m.group(0)}</div>", html_)


NAME_PARTS = ("firstName", "middleName", "lastName")        # a Person's name fields, in the order a name is said


def full_name(p, c: Ctx) -> str:
    """A Person's name from the name fields the entry holds ("Yitzhak Shamir"), else its title. The page's title is the
    archive's own name and stays as it is."""
    got = {k: str((c.values(p, k) or [{}])[0].get("value") or "").strip() for k in NAME_PARTS}
    if not (got["firstName"] or got["lastName"]):
        return p["title"]
    title = p["title"].strip()
    if not got["lastName"]:                       # a first name alone is no name: the one-word title "Shamir" is the surname
        if " " in title or not title:
            return title
        got["lastName"] = title
    return " ".join(x for x in got.values() if x)


def lead(p, c: Ctx) -> str:
    s = p["schema"]
    name = f"<b>{e(full_name(p, c) if s == c.reg.roles.PERSON else p['title'])}</b>"
    paras = []
    if s == c.reg.roles.PERSON:
        born, died = c.values(p, "birthDate"), c.values(p, "deathDate")
        bits = []
        if born:
            place = c.values(p, "birthPlace")
            bits.append(f"{'born ' if not died else ''}{e(dates.show(born[0]['value'], born[0].get('approx')))}"
                        f"{(' in ' + e(place[0]['value'])) if place and not died else ''}")
        if died:
            bits.append(e(dates.show(died[0]['value'], died[0].get('approx'))))
        lifespan = f" ({' – '.join(bits)})" if bits else ""
        nat = c.first(p["body"], "nationality") or c.first(p["body"], "citizenship")
        demonym = pagectx.STD.demonym(nat) if nat else ""
        offices = _offices(p, c)
        tense = "was" if died else "is"
        what = more = ps = ""
        if offices:
            depth = lambda r: ((c.page(r.get("other")) or {}).get("rank") or {}).get("depth")
            ranked = [r for r in offices if depth(r) is not None]
            shown = sorted(ranked, key=lambda r: depth(r))[:3] if ranked else offices[-3:]
            shown = sorted(shown, key=lambda r: year(r.get("startDate") or r.get("date")) or 99999)
            parts = [f"{c.a(r)}{' (' + span(r.get('startDate') or r.get('date'), r.get('endDate'), r.get('approx')) + ')' if span(r.get('startDate') or r.get('date'), r.get('endDate'), r.get('approx')) else ''}"
                     f"{c.sup(r['cites'])}" for r in shown]
            what = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
            more = f" (<a href='#offices'>{len(offices)} offices in all</a>)" if len(offices) > 3 else ""
            sentence = f"{name}{lifespan} {'served' if died else 'has served'} as {what}{more}"
        else:
            sentence = f"{name}{lifespan}" + (f" {tense} {article(demonym + ' national')}" if demonym else "")
        par = c.parents(p)
        if par:
            ps = " and ".join(f"{c.a(r)}{c.sup(r['cites'])}" for k, r in sorted(par.items(), key=lambda kv: kv[0] != "father"))
            sentence += f"; {c.kin(p, 'son')} of {ps}"
        tpl = _lead_tpl(s)
        if tpl is None:
            paras.append(sentence + ".")
        elif tpl:
            paras.append(fill(tpl, {"name": name, "life": lifespan.strip(), "was": tense, "demonym": demonym, "offices": what,
                                    "office_count": str(len(offices) or ""), "more": more.lstrip(", "), "parents": ps,
                                    "kin": c.kin(p, "son") if par else ""}))
    elif s == c.reg.roles.POST:
        org = c.values(p, "organization")
        terms = c.holders(p["body"])
        sentence = f"{name} is a position" + (f" in {c.a(org[0]['h'])}{c.sup(org[0]['cites'])}" if org and org[0].get("h") else "")
        if terms:
            first = next((year(r.get("startDate") or r.get("date")) for r in terms if year(r.get("startDate") or r.get("date"))), None)
            last = terms[-1]
            n = len({r["other"] for r in terms})
            sentence += (f". {'One person has' if n == 1 else f'{n} people have'} held it"
                         f"{' since ' + str(first) if first else ''}; the most recent is {c.a(last['other'])}"
                         f"{' (from ' + str(year(last.get('startDate') or last.get('date'))) + ')' if year(last.get('startDate') or last.get('date')) else ''}"
                         f"{c.sup(last['cites'])}")
        tpl = _lead_tpl(s)
        if tpl is None:
            paras.append(sentence + ".")
        elif tpl:
            last = terms[-1] if terms else None
            first_y = next((year(r.get("startDate") or r.get("date")) for r in terms if year(r.get("startDate") or r.get("date"))), None)
            paras.append(fill(tpl, {"name": name, "org": f"{c.a(org[0]['h'])}{c.sup(org[0]['cites'])}" if org and org[0].get("h") else "",
                                    "holders": str(len({r["other"] for r in terms}) or ""), "since": str(first_y or ""),
                                    "latest": c.a(last["other"]) if last else "",
                                    "latest_from": str(year(last.get("startDate") or last.get("date")) or "") if last else ""}))
    elif hschema.is_a(s, "LegalEntity"):
        ctry = c.first(p["body"], "country")
        posts = _posts_in(p, c)
        sentence = f"{name} is {'a public body' if s == 'PublicBody' else 'an organization'}" + \
                   (f" in {e(country(ctry))}" if ctry else "")
        if posts:
            sentence += f", with {len(posts)} recorded position{'s' if len(posts) > 1 else ''}"
        tpl = _lead_tpl(s)
        if tpl is None:
            paras.append(sentence + ".")
        elif tpl:
            paras.append(fill(tpl, {"name": name, "kind": "a public body" if s == "PublicBody" else "an organization",
                                    "country": e(country(ctry)) if ctry else "", "posts": str(len(posts) or "")}))
    derived = [d for d in p["lead"] if DERIVED.search(d)]
    said = norm_text(" ".join(p.get("notes") or ()))           # a lead that is only a stretch of the record's own quoted
    paras += [e(d) for d in p["lead"]                          # note adds nothing and reads as a fragment: not a paragraph
              if d not in derived and d not in p.get("lead_wd", ()) and norm_text(d) not in said]
    return "".join(f"<p>{x}</p>" for x in paras)


def _marked(c: Ctx, pairs: list) -> str:
    """D19: a row's values (html, cites) one per line, with one footnote marker per run of values that rest on the same
    sources, after the run's last value: a row from one source carries one marker at its end."""
    out = []
    wd = [pagectx.from_wikidata(getattr(c, "p", None), cites) for _, cites in pairs]
    for i, (html_, cites) in enumerate(pairs):
        last = i + 1 == len(pairs) or tuple(pairs[i + 1][1]) != tuple(cites)
        out.append(html_ + (c.sup(cites) if last else ""))
    if not any(wd):
        return "<br>".join(out)
    # B98: a row with a Wikidata value: each value is a block, marked, so Settings > Wikidata enrichments can leave it off (wiki.css)
    return "".join(f"<span class=wdv{' data-wd' if w else ''}>{o}</span>" for o, w in zip(out, wd))


def infobox(p, c: Ctx) -> str:
    rows, used = [], {"gender", "keywords", "sourceUrl"}
    row = lambda label, html_: rows.append(f"<tr><th>{e(label)}</th><td>{html_}</td></tr>") if html_ else None
    link = lambda u: f"<a href='{e(u)}' rel=noreferrer>{e(_url_label(u))}</a>"      # a web address as its site or page, not the whole URL
    bare = lambda v: (c.a(v) if v.get("h") or v.get("red") or v.get("unresolved")
                      else link(v["value"]) if re.match(r"https?://\S+$", str(v.get("value") or ""))
                      else e(dates.show(v["value"], v.get("approx"))))
    pair = lambda v: (bare(v), v["cites"])
    marked = lambda pairs: _marked(c, pairs)                  # D19: one marker per source per row
    vals = lambda prop: marked([pair(v) for v in c.values(p, prop)])
    disputed = lambda prop: " <span class=disputed title='sources disagree'>(disputed)</span>" \
        if prop in p.get("disagree", []) and len(c.values(p, prop)) > 1 else ""
    s = p["schema"]
    if s == c.reg.roles.PERSON:
        for box in p["infobox"]:                       # the name fields lead the infobox, in the order a name is said
            if box["prop"] in NAME_PARTS:
                row(box["label"], marked([pair(v) for v in box["values"]]))
        used |= set(NAME_PARTS)
        born, place = c.values(p, "birthDate"), c.values(p, "birthPlace")
        if disputed("birthDate"):                        # sources disagree on the date: the place keeps its own marker
            row("Born", marked([pair(v) for v in born]) + disputed("birthDate") + ("<br>" + marked([pair(v) for v in place]) if place else ""))
        else:                                            # date and place from one source: one marker
            row("Born", marked([pair(v) for v in born + place]))
        b, d = year(c.first(p["body"], "birthDate")), year(c.first(p["body"], "deathDate"))
        age = f" (aged {d - b - 1}–{d - b})" if b and d else ""
        exact = [(c.values(p, k) or [{}])[0] for k in ("birthDate", "deathDate")]
        if b and d and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v.get("value"))) and not v.get("approx") for v in exact):
            (by, bm, bd), (dy, dm, dd) = (tuple(int(x) for x in v["value"].split("-")) for v in exact)
            age = f" (aged {dy - by - ((dm, dd) < (bm, bd))})"               # both days are stated: one age, not a range
        row("Died", vals("deathDate") + disputed("deathDate") + e(age))
        row("Nationality", marked([(country_html(v["value"]), v["cites"])
                                 for v in (c.values(p, "nationality") or c.values(p, "citizenship"))]))
        for label, html_ in group_rows(p, c):          # groups.yaml: a house, a party
            row(label, html_)
        spouses = [s for s, _ in c.spouses(p) if s]
        if spouses:
            row("Spouses" if len(spouses) > 1 else "Spouse",
                "<br>".join(c.a(s) for s in spouses[:6])
                + (f"<br><a href='#issue'>all {len(spouses)}</a>" if len(spouses) > 6 else "")
                + ("<div class=meta>by shared children</div>" if not c.stated_spouses(p) else ""))
        kids = c.children(p)
        if kids:
            row("Issue", f"<a href='#issue'>{len(kids)} recorded</a>")
        par = c.parents(p)
        for k in ("father", "mother"):
            if k in par:
                row(k.capitalize(), c.a(par[k]["other"]) + c.sup(par[k]["cites"]))
        offices = _offices(p, c)
        if offices:
            row("Offices", "<br>".join(f"{c.a(r)} <span class=meta>{e(span(r.get('startDate') or r.get('date'), r.get('endDate'), r.get('approx')))}</span>"
                                       for r in offices[-4:]) + (f"<br><a href='#offices'>all {len(offices)}</a>" if len(offices) > 4 else ""))
        row("Title", marked(                           # Wikidata's lowercase labels ("diplomat") read as a sentence
            [(c.a(v) if v.get("h") or v.get("red") or v.get("unresolved") else e(_sentence(str(v["value"]))) if not re.match(r"https?://", str(v.get("value")))
              else link(v["value"]), v["cites"]) for v in c.values(p, "position")]))
        used |= {"birthDate", "deathDate", "birthPlace", "nationality", "citizenship", "position"}
    elif s == c.reg.roles.POST:
        row("Body", vals("organization"))
        terms = c.holders(p["body"])
        if terms:
            first = year(terms[0].get("startDate") or terms[0].get("date"))
            row("First holder", c.a(terms[0]["other"]) + c.sup(terms[0]["cites"])
                + (f" <span class=meta>from {first}</span>" if first else ""))
            last = terms[-1]
            row("Incumbent" if c.incumbent(last) else "Latest recorded", c.a(last["other"]) + c.sup(last["cites"])
                + (f" <span class=meta>since {year(last.get('startDate') or last.get('date'))}</span>" if c.incumbent(last) else ""))
            if first:
                row("Established", f"{first} <span class=meta>or earlier</span>")
            lengths = [(year(r.get("endDate")) - year(r.get("startDate") or r.get("date")), r) for r in terms
                       if year(r.get("endDate")) and year(r.get("startDate") or r.get("date"))]
            if len(lengths) > 1:
                n, r = max(lengths, key=lambda x: x[0])
                row("Longest-serving", f"{c.a(r['other'])} <span class=meta>({n} years)</span>")
            row("Holders", f"<a href='#holders'>{len({r['other'] for r in terms})}</a>")
        row("Country", "<br>".join(country_html(v["value"]) for v in c.values(p, "country")))
        used |= {"organization", "country"}
    elif s == c.reg.roles.EVENT:
        row("Date", vals("date"))
        row("Country", "<br>".join(country_html(v["value"]) for v in c.values(p, "country")))
        used |= {"date", "country", "amount", "currency"}          # the price row comes from deals.py
    elif hschema.is_a(s, "LegalEntity"):
        row("Country", "<br>".join(country_html(v["value"]) for v in c.values(p, "country")))
        posts = _posts_in(p, c)
        if posts:
            row("Positions", f"<a href='#positions'>{len(posts)}</a>")
        row("Part of", "<br>".join(f"{c.a(r)}{c.sup(r['cites'])}" for r in c.rels(p, "Membership", "source")))
        used |= {"country"}
    if s != c.reg.roles.PERSON:                                  # a Person's group rows sit under its nationality
        for label, html_ in group_rows(p, c):
            row(label, html_)
    for extra in INFOBOX_EXTRA:                        # rows another module adds (deals.py: owners, price)
        for label, html_ in extra(p, c):
            row(label, html_)
    if p.get("keys"):                                  # a property holding a key is shown under Identifiers
        used |= set(hkeys.by_property(c.wiki.keyconf))
    pdefs = hschema.resolve(s)["props"] if s in hschema.SCHEMA else {}
    featured = list((hschema.resolve(s).get("featured") or [])) if s in hschema.SCHEMA else []
    rank_of = lambda b: featured.index(b["prop"]) if b["prop"] in featured else len(featured)
    def typed(b, v):                                   # a coded value (country, currency, language...) by its standard's name
        kind = pagectx.STD.kind_of(s, b["prop"], (pdefs.get(b["prop"]) or {}).get("type"))
        if not kind or v.get("h"):
            return pair(v)
        label, code = coded(kind, v["value"]), str(v["value"])
        plain = kind == "country" or label.casefold() == code.casefold()     # a country by name; others name (code)
        shown = country_html(code) if kind == "country" else e(label)
        return (shown if plain else f"<span title='{e(code)}'>{e(label)}</span>"), v["cites"]       # the name; the code in a tooltip
    for box in sorted(p["infobox"], key=rank_of):      # any schema: its featured properties first, each shown by its type
        if box["prop"] not in used:
            row(box["label"], marked([typed(box, v) for v in box["values"]]))
    if p.get("rank"):
        row("Rank", e(p["rank"]["name"]) + (f" <span class=meta>({e(p['rank']['tier'])})</span>" if p["rank"].get("tier") else ""))
    if p.get("badge") and p["badge"] not in icons.SCHEMA_TOKENS:   # a schema's own token is the domain chip, not a status
        labels = {**BADGES,**(c.wiki.conf.get("badges") or {})}
        token = p["badge"]
        label = country(token[5:]) if token.startswith("flag-") else \
            (labels[token] if token in labels else token.replace("-", " ").capitalize())
        if label:
            row("Status", e(label))
    if p["aliases"]:
        row("Also known as", "<br>".join(e(a) for a in p["aliases"]))
    img = cycle(c, p) + dbadges.circles(c.wiki, p, c)
    return (f"<table class=infobox><caption>{e(p['title'])}{cardcfg.button(c.wiki.root)}</caption>{img}"
            f"<tr><td colspan=2 class=type>{e(type_label(s))}</td></tr>{rarity.rows(c.wiki, p)}{''.join(rows)}</table>")


def _length(start, end) -> str:
    if not (start and end):
        return ""
    n = end - start
    return f"{n} year{'s' if n != 1 else ''}" if n else "under a year"


def _neighbours(p, r, c: Ctx) -> tuple:
    """(predecessor, successor) of this person's term `r`, in the post's dated order."""
    order = [x for x in c.holders(r["other"]) if year(x.get("startDate") or x.get("date") or x.get("endDate"))]
    i = next((k for k, x in enumerate(order) if x["other"] == p["body"]
              and x.get("startDate") == r.get("startDate") and x.get("endDate") == r.get("endDate")), None)
    if i is None:
        return None, None
    prev = next((x["other"] for x in reversed(order[:i]) if x["other"] != p["body"]), None)
    nxt = next((x["other"] for x in order[i + 1:] if x["other"] != p["body"]), None)
    return prev, nxt


def offices(p, c: Ctx) -> str:
    terms = _offices(p, c)
    if not terms:
        return ""
    out = ["<h2 id=offices>Offices held</h2><table class=wikitable><tr><th>Office</th><th>Term</th>"
           "<th>Time in office</th></tr>"]
    for r in terms:
        start, end = year(r.get("startDate") or r.get("date")), year(r.get("endDate"))
        rec = r.get("role") or next((n for n in r.get("notes") or [] if n.startswith("Recorded as")), "")
        term = e(span(r.get("startDate") or r.get("date"), r.get("endDate"), r.get("approx"))) or "<span class=meta>no dates</span>"
        if start and not end and c.incumbent(r) and c.is_latest(p["body"], r):
            term += " <span class=meta>(incumbent)</span>"
        out.append(f"<tr><td>{c.a(r)}{c.sup(r['cites'])}"
                   f"{'<div class=meta>' + e(rec) + '</div>' if rec else ''}</td>"
                   f"<td>{term}</td><td>{e(_length(start, end))}</td></tr>")
    return "".join(out) + "</table>"


def succession(p, c: Ctx) -> str:
    """Wikipedia's succession boxes: preceded by | the office, years | succeeded by,
    one per dated term, at the foot of the page."""
    rows = []
    for r in _offices(p, c):
        if not r.get("other") or not year(r.get("startDate") or r.get("date") or r.get("endDate")):
            continue
        prev, nxt = _neighbours(p, r, c)
        if not (prev or nxt):
            continue
        when = e(span(r.get("startDate") or r.get("date"), r.get("endDate"), r.get("approx")))
        last = c.is_latest(p["body"], r)
        life = lambda b: "" if not b or (c.page(b) or {}).get("qualifier") else e(c.life(b))   # a qualifier already dates it
        right = c.a(nxt) if nxt else ("<i>Incumbent</i>" if last and c.incumbent(r) else "<span class=meta>not recorded</span>")
        rows.append(f"<tr><td>{('Preceded by<br>' + c.a(prev)) if prev else '<span class=meta>first recorded</span>'}"
                    f"<div class=meta>{life(prev)}</div></td>"
                    f"<td class=mid><b>{c.a(r)}</b><br>{when}</td>"
                    f"<td>{('Succeeded by<br>' + right) if nxt else right}"
                    f"<div class=meta>{life(nxt)}</div></td></tr>")
    if not rows:
        return ""
    return f"<h2>Succession</h2><table class=succession>{''.join(rows)}</table>"


def holders(p, c: Ctx) -> str:
    terms = c.holders(p["body"])
    if not terms:
        return ""
    out = ["<h2 id=holders>Officeholders</h2><table class=wikitable><tr><th>No.</th><th></th><th>Name</th>"
           "<th>Took office</th><th>Left office</th><th>Time in office</th><th>Recorded as</th></tr>"]
    n = 0
    for r in terms:
        start, end = year(r.get("startDate") or r.get("date")), year(r.get("endDate"))
        dated = bool(start or end)
        n += dated
        other = c.page(r["other"]) or {}
        pic = image(other, small=True) if other else None
        img = f"<img class=thumb src='{c.L.asset(pic)}' alt=''>" if pic else ""
        rec = r.get("role") or next((x[len("Recorded as: "):] for x in r.get("notes") or [] if x.startswith("Recorded as: ")), "")
        if end:
            left = str(end)
        elif r is terms[-1] and c.incumbent(r):
            left = "<i title='no end date and no death recorded'>Incumbent</i>"
        elif start:
            died = year(c.first(r["other"], "deathDate"))
            left = f"<span class=meta>not recorded{f' (died {died})' if died else ''}</span>"
        else:
            left = "—"
        out.append(f"<tr{' class=current' if 'Incumbent' in left else ''}><td>{n if dated else ''}</td><td>{img}</td><td>{c.a(r)}"
                   f"<div class=meta>{e(c.life(r['other']))}</div></td>"
                   f"<td>{start or '—'}</td><td>{left}</td>"
                   f"<td>{e(_length(start, end))}</td><td class=meta>{e(rec)}{c.sup(r['cites'])}</td></tr>")
    return "".join(out) + "</table>"


def _posts_in(p, c: Ctx) -> list[str]:
    return sorted((b for b in c.wiki.back.get(p["body"], ()) if (c.page(b) or {}).get("schema") == c.reg.roles.POST),
                  key=c.wiki.title)


def positions(p, c: Ctx) -> str:
    posts = _posts_in(p, c)
    if not posts:
        return ""
    out = ["<h2 id=positions>Positions</h2><table class=wikitable><tr><th>Position</th><th>Latest recorded holder</th>"
           "<th>From</th><th>Holders</th></tr>"]
    for b in posts:
        terms = c.holders(b)
        last = terms[-1] if terms else None
        out.append(f"<tr><td>{c.a(b)}</td><td>{c.a(last['other']) if last else '—'}</td>"
                   f"<td>{year(last.get('startDate') or last.get('date')) or '' if last else ''}</td>"
                   f"<td>{len({r['other'] for r in terms})}</td></tr>")
    members = c.rels(p, "Membership", "target")
    if members:
        out.append("</table><h2>Members</h2><ul class=cols>" + "".join(
            f"<li>{c.a(r)} <span class=meta>{e(r.get('role') or '')}</span>{c.sup(r['cites'])}</li>"
            for r in sorted(members, key=lambda r: c.wiki.title(r))) + "</ul>")
        return "".join(out)
    return "".join(out) + "</table>"


def family(p, c: Ctx) -> str:
    par, kids, sibs = c.parents(p), c.children(p), c.siblings(p)
    k = c.wiki.kin
    other_kin = [r for r in p["relations"] if r.get("edge") == c.reg.roles.KIN
                 and not any(k.is_(r["verb"], kk) for kk in kinship.KINDS)]
    if not par and not kids and not sibs and not other_kin:
        return ""
    out = ["<h2 id=family>Family</h2>"]
    if par:
        out.append("<p>" + "; ".join(f"{k.capitalize()}: {c.a(r)}"
                                    f"{' <span class=meta>(' + e(c.life(r['other'])) + ')</span>' if c.life(r['other']) else ''}"
                                    f"{c.sup(r['cites'])}"
                                    for k, r in sorted(par.items(), key=lambda kv: kv[0] != "father")) + "</p>")
    stated = c.stated_spouses(p)
    if stated:
        out.append("<p>Spouse" + ("s" if len(stated) > 1 else "") + ": "
                   + ", ".join(f"{c.a(r)}{' <span class=meta>(' + e(c.life(r['other'])) + ')</span>' if c.life(r['other']) else ''}"
                               f"{c.sup(r['cites'])}" for r in stated) + "</p>")
    for label, group in sibs:
        items = "".join(f"<li>{c.a(r)} <span class=meta>{e(c.life(r['other']))}</span></li>" for r in group)
        out.append(f"<details{' open' if len(group) <= 12 else ''}><summary>{label} ({len(group)})</summary>"
                   f"<ul class=cols>{items}</ul></details>")
    if other_kin:
        out.append("<ul class=rel>" + "".join(f"<li>{e(r['verb'])}: {c.a(r)}{c.sup(r['cites'])}</li>"
                                             for r in other_kin) + "</ul>")
    if kids:
        groups = c.spouses(p)
        named = [s for s, _ in groups if s]
        out.append(f"<h3 id=issue>Issue ({len(kids)})</h3>")
        if named:
            out[-1] = (f"<h3 id=issue>Issue ({len(kids)})"
                       f"{info('Grouped by the other parent.')}</h3>")
        for other, group in groups:
            if not group:
                continue                                    # a stated spouse with no recorded shared child
            if other:
                life = c.life(other)
                head = f"With {c.a(other)}{' <span class=meta>(' + e(life) + ')</span>' if life else ''}"
            else:
                head = "Other parent not recorded" if named else ""
            rows = "".join(f"<tr><td>{c.a(r)}{c.sup(r['cites'])}</td>"
                           f"<td>{e(c.kin(c.page(r.get('other')) or {'body': r.get('other')}, 'son'))}</td>"
                           f"<td>{e(c.life(r.get('other')))}</td></tr>" for r in group)
            out.append((f"<h4>{head} ({len(group)})</h4>" if head else "")
                       + f"<table class='wikitable kin'><tr><th>Name</th><th></th><th>Life</th></tr>{rows}</table>")
    return "".join(out)


def timeline(p, c: Ctx) -> str:
    ev = []
    if p["schema"] == c.reg.roles.PERSON:
        for prop, word in (("birthDate", "Born"), ("deathDate", "Died")):
            for v in c.values(p, prop):
                if year(v["value"]):
                    ev.append((year(v["value"]), word, v["cites"]))
        for r in _offices(p, c):
            s, t = year(r.get("startDate") or r.get("date")), year(r.get("endDate"))
            if s:
                ev.append((s, f"Took office: {c.a(r)}", r["cites"]))
            if t:
                ev.append((t, f"Left office: {c.a(r)}", r["cites"]))
        for r in c.children(p):
            y = year(c.first(r["other"], "birthDate"))
            if y:
                ev.append((y, f"{c.kin(c.page(r['other']) or {'body': r['other']}, 'son').capitalize()} born: {c.a(r)}", r["cites"]))
    elif p["schema"] == c.reg.roles.POST:
        for r in c.holders(p["body"]):
            s = year(r.get("startDate") or r.get("date"))
            if s:
                ev.append((s, f"{c.a(r)} takes office", r["cites"]))
    if len(ev) < 3:
        return ""
    ev.sort(key=lambda x: (x[0], not x[1].startswith("Born"), x[1].startswith("Died")))
    return ("<h2>Timeline</h2>" + "<div class=tlbar><span>Show</span>"
            "<button type=button data-tl=v class=on>Vertical</button><button type=button data-tl=h class=on>Horizontal</button>"
            f"{assets.tag('timeline.js')}</div>" + "<ul class=timeline>") + "".join(
        f"<li><b>{c.year_link(y)}</b> {txt}{c.sup(ci)}</li>" for y, txt, ci in ev) + "</ul>"


def _recorded(p) -> dict:
    out = defaultdict(list)
    for n in p["notes"]:
        for line in n.splitlines():
            m = NOTE_LINE.match(line.strip())
            if m:
                out[m.group(1)].append(m.group(2))
            elif line.strip():
                out[""].append(line.strip())
    return out


def _linkify(text: str) -> str:
    out, last = [], 0
    for m in URL.finditer(text):
        out.append(e(text[last:m.start()]))
        u = m.group(1)
        out.append(f"<a href='{e(u)}' rel=noreferrer>{e(_url_label(u))}</a>")
        last = m.end()
    out.append(e(text[last:]))
    return "".join(out)


def _url_label(u: str) -> str:
    parts = urllib.parse.urlsplit(u)
    if parts.netloc.endswith("wikipedia.org") and parts.path.startswith("/wiki/"):
        return urllib.parse.unquote(parts.path[6:]).replace("_", " ") + " – Wikipedia"
    return parts.netloc or u


def _readings(*holders) -> dict[str, str]:
    """LC5: {a note as the OCR text reads it, spacing folded: its reading (`_meta.reading`)} of these pages or
    citations. A reading that changes more than OCR damage (a hand edit the save never checked) is not shown."""
    return {" ".join(ocr.split()): rd for x in holders for ocr, rd in (x.get("readings") or {}).items()
            if hreading.reading_ok(ocr, rd)}


def _read(text: str, rd: dict) -> tuple[str, str]:
    """(attributes, html) of a quoted line: its reading with the OCR form on hover when it has one, else the line."""
    r = rd.get(" ".join(text.split()))
    return ("", _linkify(text)) if r is None else (f" class=rd title='{e(text)}'", _linkify(r))


def recorded(p, c: Ctx) -> str:
    rec = _recorded(p)
    if not rec:
        return ""
    rd = _readings(p, *(p.get("citations") or ()))
    rows = "".join(f"<dt>{e(k or 'Note')}</dt>" + "".join("<dd{}>{}</dd>".format(*_read(v, rd)) for v in vs)
                   for k, vs in rec.items())
    return f"<h2>As recorded</h2><dl class=recorded>{rows}</dl>"


def identifiers(p, c: Ctx) -> str:
    """Outward identifiers the records claim (`upstream: ns:key`), linked by `identifiers:` in wiki.yaml:
    `identifiers: {wikidata: {label: Wikidata, url: "https://www.wikidata.org/wiki/{id}"}}`."""
    out = []
    for v in p.get("upstream") or []:
        hit = c.reg.identifiers.link(v)
        if hit:
            label, url = hit
            out.append((label, url, v))
    if not out:
        return ""
    lis = "".join(f"<li><a href='{e(url)}' rel=noreferrer>{e(label)}: {e(v.split(':', 1)[-1])}</a></li>"
                  for label, url, v in out)
    return f"<h2>Identifiers{info('IDs in other catalogues.')}</h2>" \
           f"<ul class=identifiers>{lis}</ul>"


def _quote_lines(ci) -> list[str]:
    """The words a citation quotes, line by line: not the importer's `Label: value` lines (shown under As recorded),
    nor a bare link."""
    out = []
    for l in hcitations.shown_quote(ci.get("quote", "")).splitlines():
        l = AS_RECORDED.sub("", l).strip()
        if l and not NOTE_LINE.match(l) and not (URL.fullmatch(l) or re.fullmatch(r"(?i)sources?\s*:\s*\S+", l)):
            out.append(l)
    return out


def _sources_of(ci, c: Ctx) -> list[tuple[dict, str]]:
    """The (source fields, place in it) a citation rests on: its documents, then the links no document carries."""
    out, seen = [], set()
    for d in ci["docs"]:
        if d.get("h") in c.wiki.pages:
            f = {**sb.fields(c.wiki, d["h"]), "body": d["h"]}
            if not (f["title"] or f["url"]):                 # a source with nothing to say for itself
                continue
        elif re.fullmatch(r"(?:doc|src)-[a-z0-9]+", str(d.get("title") or "")):   # a source nobody kept: its id says nothing
            continue
        else:
            f = {"title": d["title"], "body": "", "url": "", "file": {}, "schema": ""}
        seen.add(f["url"])
        out.append((f, d.get("at") or ""))
    for u in ci["urls"]:
        if u not in seen and sb.safe_url(u):
            out.append(({"title": _url_label(u), "body": "", "url": u, "file": {}, "schema": "", "kind": "link"}, ""))
    return out


def references(p, c: Ctx) -> str:
    """The citations as one list with three toggles: Notes (the words quoted), Direct (the sources this page's own
    records cite), Indirect (those cited through the relationships shown). A citation is one item, `cite-N`, in
    each group it belongs to; assets/references.js shows the groups a reader turned on."""
    if not p["citations"]:
        return ""
    by_cite: dict[int, list] = defaultdict(list)             # citation number -> the relationships it supports
    for r in p["relations"]:
        for n in r.get("cites") or ():
            by_cite[n].append(r)
    items, present = [], []
    for ci in p["citations"]:
        quotes, srcs = _quote_lines(ci), _sources_of(ci, c)
        edge = (hschema.SCHEMA.get(ci.get("schema") or "") or {}).get("edge")
        groups = (["notes"] if quotes else []) + ([("indirect" if edge else "direct")] if srcs or edge else [])
        if not groups:
            continue
        present += [g for g in groups if g not in present]
        rd = _readings(ci)
        said = f"<span class=rq>{''.join('<q{}>{}</q>'.format(*_read(q, rd)) for q in quotes)}</span>" if quotes else ""
        if srcs:
            cites = "".join(f"<span class=rc>{sb.cite_html(c.wiki, c.L, f, at)}</span>" for f, at in srcs)
        else:                                                # a relationship no source backs: what it says
            rs = by_cite.get(ci["n"], [])
            cites = ("<span class=rc><span class=rec>" + "; ".join(f"{e(r['verb'])} {c.a(r)}" for r in rs[:3])
                     + (f" (+{len(rs) - 3} more)" if len(rs) > 3 else "") + "</span></span>") if rs else ""
        items.append((ci["n"], groups, said + cites))
    if not items:
        return ""
    order = [g for g in ("notes", "direct", "indirect") if g in present]
    on = ["direct"] if "direct" in present else order[:1]
    lis = "".join(f"<li id='cite-{n}' value={n} data-g='{' '.join(gs)}'{'' if set(gs) & set(on) else ' hidden'}>{html}</li>"
                  for n, gs, html in items)
    label = {"notes": "Notes", "direct": "Direct", "indirect": "Indirect"}
    seg = ("<div class='seg refs-seg' role=group aria-label='Show references'>" + "".join(
        f"<button type=button data-g={g} aria-pressed={'true' if g in on else 'false'}>{label[g]}</button>" for g in order)
        + "</div>") if len(order) > 1 else ""
    return (f"<h2>References</h2>{seg}<ol class=refs data-on='{' '.join(on)}' data-have='{' '.join(order)}'>{lis}</ol>"
            f"{assets.tag('references.js')}")


def links(p, c: Ctx) -> str:
    """The page's own records' links, then those of the links it states (a Family link's URL is about the child:
    it shows on the child's page, not the parent's); a link a reference already carries is not repeated."""
    own = {m.split("/", 1)[1] for m in p["members"]}
    urls = [u for ci in p["citations"] if ci["record"] in own for u in ci["urls"]]
    urls += [u for r in p["relations"] if r.get("side") == "source" for u in r.get("urls") or []]
    cited = {f["url"] for ci in p["citations"] for f, _ in _sources_of(ci, c)}
    urls = [u for u in dict.fromkeys(urls) if u not in cited]
    if not urls:
        return ""
    return "<h2>External links</h2><ul>" + "".join(
        f"<li><a href='{e(u)}' rel=noreferrer>{e(_url_label(u))}</a></li>" for u in urls) + "</ul>"


def groups_of(p, c: Ctx) -> list[tuple[str, dict, str, dict]]:
    """The groups (groups.yaml: a house, a party) a page's record is a member of:
    [(group name, its rules, the organization's page, the relation)], in the file's order."""
    out = []
    for gname, g in c.wiki.groups.items():
        via, match = g.get("via") or "Membership", g.get("match") or {}
        for r in p["relations"]:
            org = r.get("other")
            if r.get("edge") != via or r.get("side") != "source" or org not in c.wiki.pages:
                continue
            title = c.wiki.title(org, qualified=False)
            ok = any(re.search(str(v), title) if k == "name" else
                     str(r.get("role") or "").strip().casefold() == str(v).strip().casefold() if k == "role" else
                     any(str(x.get("value") or "") == str(v) for x in c.values(org, k)) for k, v in match.items())
            if ok and not any(o == org and n == gname for n, _, o, _ in out):
                out.append((gname, g, org, r))
    return out


def group_category(g: dict, c: Ctx, org: str) -> str:
    return str(g.get("category") or "{name}").replace("{name}", c.wiki.title(org, qualified=False))


def group_rows(p, c: Ctx) -> list[tuple[str, str]]:
    """Infobox rows for the groups a page belongs to: the group's label, its organizations linked."""
    by: dict[str, list[str]] = {}
    labels = {}
    for gname, g, org, r in groups_of(p, c):
        labels[gname] = g.get("label") or gname.capitalize()
        by.setdefault(gname, []).append(f"{c.a(org)}{c.sup(r['cites'])}")
    return [(labels[n], "<br>".join(v)) for n, v in by.items()]


def categories(p, c: Ctx) -> list[tuple[str, str]]:
    """-> [(kind, key)]: derived ones first, then type, member, collection."""
    out = []
    if p["schema"] == c.reg.roles.PERSON:
        for prop, kind in (("birthDate", "births"), ("deathDate", "deaths")):
            y = year(c.first(p["body"], prop))
            if y:
                out.append((kind, str(y)))
    out += [("group", group_category(g, c, org)) for _, g, org, _ in groups_of(p, c)]
    if p["schema"] == c.reg.roles.PERSON:
        for r in _offices(p, c):
            if r.get("other"):
                out.append(("office", c.wiki.title(r["other"], qualified=False)))
    out.append(("type", p["schema"]))
    out += [("member", m) for m in sorted({r.split("/", 1)[0] for r in p["members"]})]
    out += [("collection", d) for d in p["datasets"]]
    out += [("universe", u) for u in p["collections"]]
    return list(dict.fromkeys(out))


CAT_LABEL = {"births": "{} births", "deaths": "{} deaths", "group": "{}", "office": "Holders of {}",
             "type": "{}", "member": "Member: {}", "collection": "Collection: {}", "universe": "{}"}

INFOBOX_EXTRA: list = []                         # callables (page, Ctx) -> [(label, html)]

# the body sections by name (visuals.py adds its own); a name is what wiki.yaml `sections:` uses
SECTIONS = {f.__name__: f for f in (offices, holders, positions, family, timeline, recorded, identifiers)}  # visuals.py and deals.py add theirs

METHODS = {                                       # keyed by a schema; a schema without an entry takes its nearest ancestor's
    roles.PERSON: ("offices", "holdings", "acted_for", "family", "ancestors", "timeline", "lifebar", "recorded"),   # the list before the bar, so it fills the space beside the infobox
    roles.POST: ("holders", "timeline", "recorded"),
    roles.EVENT: ("parties", "recorded"),
    "LegalEntity": ("positions", "holdings", "owners", "acted_for", "deals", "recorded"),
    "Asset": ("provenance", "owners", "deals", "recorded"),
    "Thing": ("recorded",),
}


def methods_for(schema: str, conf: dict | None = None) -> tuple:
    """The section functions a page gets, in order: the schema's own entry, else its nearest ancestor's
    (Vessel -> Vehicle -> Asset), and wiki.yaml `sections: {Schema: [names]}` over any of them.
    A role renamed in wiki.yaml (`roles: {post: Office}`) still takes its role's sections."""
    given = (conf or {}).get("sections") or {}
    r = Roles((conf or {}).get("roles"))
    canon = {r.PERSON: "Person", r.POST: "Position", r.EVENT: "Event"}
    names = next((given.get(n) or METHODS.get(canon.get(n, n)) for n in hschema.ancestors(schema) or (schema,)
                  if given.get(n) or METHODS.get(canon.get(n, n))), METHODS["Thing"])
    return tuple(SECTIONS[n] for n in names if n in SECTIONS)
