"""facts.py — the facts a chart shows about an entry beyond its core ties (the Selected card's Facts, the Org Chart's bubbles).

A fact is an Event record that names the entry (or one of its posts) and at least one other entry in its `involved` /
`organizer`, so both ends are recorded and not only named in the text. Left out:

    - an Event that restates a core tie of the same pair on the same page ("Detailed part-time to TF-168" beside the Employment
      "detailed part-time"): its name holds the tie's role, or its quote is the tie's note. Sharing the pair and the page is not enough;
    - an UnknownLink: it records a mention and never counts as a tie or a fact (the Event it came from is the fact);
    - an Event naming nobody else.

The same act read on two pages is one line with both pages: Events of the same entries whose names share most of
their words. Every word shown is the record's: the line's label is the Event's own name with the entry named first
(and the other ends named last) taken off, so it starts with the verb; the quote is the citation's.

    of(wiki, body)   -> [{k: kind, rows: [{h, v, o: [{b, t}], dir, via, d, pg, q}]}]   (one entry's facts, grouped)
    count(groups)    -> how many lines

A line: `h` the Event's page, `v` the label, `o` the other ends, `dir` "→" when the entry (or its post) is the
organizer, "←" when another end is, `via` the entry's posts the Event names, `d` its date(s) at the precision recorded, `pg` the pages as "p. 28" or
"pp. 28 · 117", `q` the quote. Kinds are one word, picked by the label's words (KINDS), "Acts" when none fits.
"""
from __future__ import annotations

import re
from pathlib import Path

from hydra.sources import citations
from hydra.schema import dates

# the heads, in the order they are listed: (head, words of a label that put a line under it); the first that fits wins
# A line's head, by precedence. First the label's leading word (the verb: "Orders Pollard to ..."), each head's stems in this order;
# a label that is a noun phrase ("Sentencing memoranda") then falls back on a keyword anywhere in it; else "Acts".
LEAD = (("Orders", ("order", "direct", "instruct", "assign", "task", "request", "demand")),
        ("Claims", ("claim", "alleg", "assert", "assur", "pledg", "promis", "deny", "denie", "denial", "false statement")),
        ("Clearances", ("clearance", "access", "sci ", "indoctrinat", "removed from access", "reinstat")),
        ("Applications", ("appl",)),
        ("Probes", ("investigat", "question", "interview", "polygraph", "search", "arrest")))
ANYWHERE = (("Orders", ("order", "directive", "instruction", "tasking", "request", "demand")),
            ("Claims", ("claim", "allegation", "assertion", "false statement", "assurance", "pledge", "promise", "denial")),
            ("Clearances", ("clearance", "access", "sci", "indoctrinat", "reinstat")),
            ("Applications", ("application",)),
            ("Probes", ("investigat", "questioning", "interview", "polygraph", "search", "arrest")))
FALLBACK = "Acts"
HEADS = ("Claims", "Acts", "Orders", "Clearances", "Applications", "Probes")

_PREP = r"(?:to|at|with|by|from|for|against|of|on|in|into|about)"
_STOP = {"the", "a", "an", "of", "to", "and", "for", "in", "on", "at", "by", "with", "from", "s", "is", "his", "her"}


def pages_of(cites: dict, record: str) -> list[str]:
    """The pages the record's citations give, as stored ("20", "14-15"), once each, in reading order. The one place
    that reads a citation's page field: switch it here."""
    out: list[str] = []
    for (rec, _src), detail in cites.items():
        if rec != record:
            continue
        for p in re.split(r"\s*[,;]\s*", str(detail.get("pages") or "").strip()):
            if p and p not in out:
                out.append(p)
    return sorted(out, key=_pkey)


def _pkey(p: str):
    m = re.match(r"\d+", p)
    return (0, int(m.group()), p) if m else (1, 0, p)


def _span(p: str) -> set[str]:
    """The page numbers a stored page names ("14-15" -> 14, 15): two citations of one place meet on any of them."""
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", p.strip())
    if m and 0 <= int(m.group(2)) - int(m.group(1)) <= 200:
        return {str(i) for i in range(int(m.group(1)), int(m.group(2)) + 1)}
    return {p.strip()}


def show_pages(pages: list[str]) -> str:
    """"p. 28", "pp. 28 · 117", "pp. 14–15"."""
    pages = sorted(dict.fromkeys(pages), key=_pkey)
    if not pages:
        return ""
    many = len(pages) > 1 or any(re.search(r"[-–]", p) for p in pages)
    return ("pp. " if many else "p. ") + " · ".join(p.replace("-", "–") for p in pages)


def kind_of(label: str) -> str:
    low = label.lower().strip()
    for head, stems in LEAD:
        if any(low.startswith(w) for w in stems):
            return head
    for head, stems in ANYWHERE:
        if any(re.search(r"\b" + re.escape(w) + (r"\b" if w == "sci" else ""), low) for w in stems):
            return head
    return FALLBACK


def _names(wiki, b: str) -> list[str]:
    """What an entry is called in a record's name: its title, the title without a bracket, a bracket's words, its
    aliases, and (a person) the first and last word."""
    p = wiki.pages[b]
    t = wiki.title(b, qualified=False)
    out = {t, re.sub(r"\s*\(.*?\)", "", t).strip()}
    out.update(m for m in re.findall(r"\(([^)]+)\)", t))
    out.update(str(a) for a in p.get("aliases") or ())
    if p["schema"] == wiki.reg.roles.PERSON:
        w = re.sub(r"\(.*?\)", "", t).split()
        if len(w) > 1:
            out.update({w[0], w[-1]})
    return sorted((n.strip() for n in out if len(n.strip()) > 1), key=len, reverse=True)


def label_of(name: str, names: list[str]) -> str:
    """The Event's name with the entry that opens it taken off (and the end that closes it), so the verb comes first:
    "Pollard applies for a post at Surface Ship Systems Division" -> "Applies for a post"."""
    s = " ".join(str(name or "").split())
    if not s:
        return s
    low = lambda x: x.lower()
    lead = re.compile(r"^(?:" + "|".join(re.escape(n) for n in names) + r")(?:['’]s)?\b", re.I) if names else None
    cut = s
    for _ in range(4):
        m = lead.match(cut) if lead else None
        if not m:
            break
        rest = cut[m.end():].lstrip(" ,")
        rest = re.sub(r"^(?:and|&)\s+", "", rest, flags=re.I)
        if not rest:
            return s
        cut = rest
    if names:
        for m in re.finditer(r"\s+" + _PREP + r"\s+(?:the\s+)?(?=(.+$))", cut, re.I):      # the first "to / at / with ..." that opens an end
            if any(low(m.group(1)).startswith(low(n)) for n in names) and m.start() > 0:
                cut = cut[:m.start()]
                break
    cut = cut.strip(" ,;")
    return (cut[0].upper() + cut[1:]) if cut else s


def _words(label: str, skip: set[str]) -> set[str]:
    """The label's words, as stems (five letters), without the little words and the words that name an end."""
    return {w[:5] for w in re.findall(r"[a-z0-9]+", label.lower()) if w not in _STOP and w not in skip}


def _same(a: set[str], b: set[str]) -> bool:
    """One label's words held in the other's (a longer telling of the same act)."""
    if not a or not b:
        return False
    return a == b or (min(len(a), len(b)) >= 2 and len(a & b) / min(len(a), len(b)) >= 0.75)


_ISO = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")
_MON = [m[:3] for m in dates._MONTHS]


def _parts(v: str):
    """(year, month, day) of a stored date, as far as it goes; None when it is not one."""
    m = _ISO.fullmatch(str(v or "").strip())
    if not m:
        return None
    y, mo, d = int(m.group(1)), m.group(2) and int(m.group(2)), m.group(3) and int(m.group(3))
    return (y, mo, d) if not mo or 1 <= mo <= 12 else None


def show_date(start: str, end: str = "") -> str:
    """A date at the precision it was recorded, never filled out: "12 Feb 1980", "Feb 1980", "1980"; a range "1980–1985",
    "Feb–Nov 1985", "12 Feb – 3 Mar 1985". (dates.words writes the long form for pages; a row wants the short one.)"""
    a, z = _parts(start), _parts(end)
    one = lambda t, year=True: " ".join(str(x) for x in ((t[2], _MON[t[1] - 1]) if t[2] and t[1] else (_MON[t[1] - 1],) if t[1] else ()) + ((t[0],) if year else ()))
    if not a and not z:
        return ""
    if not (a and z) or a == z:
        return one(a or z)
    if a[0] == z[0] and a[1] and z[1]:
        return f"{one(a, False)} – {one(z, False)} {a[0]}" if a[2] and z[2] else f"{one(a, False)}–{one(z, False)} {a[0]}"
    return f"{one(a)}–{one(z)}"


def _date(wiki, p: dict) -> list[str]:
    """The Event's own dates: each `date`, else the `startDate`-`endDate` range (a page of two records may hold several)."""
    got: dict[str, list] = {}
    for row in p.get("infobox") or ():
        if row["prop"] in ("date", "startDate", "endDate"):
            got[row["prop"]] = [str(v["value"]) for v in row.get("values") or () if v.get("value")]
    out = [show_date(v) for v in got.get("date", ())]
    if got.get("startDate") or got.get("endDate"):
        out.append(show_date((got.get("startDate") or [""])[0], (got.get("endDate") or [""])[0]))
    return list(dict.fromkeys(x for x in out if x))


def _stamp(wiki):
    """What the facts were read from: the citations file as it was (a rebuilt or edited archive reads again)."""
    try:
        st = (Path(wiki.root) / citations.PATH).stat()
        return (id(wiki.pages), st.st_mtime_ns, st.st_size)
    except OSError:
        return (id(wiki.pages), 0, 0)


def _cites(wiki) -> dict:
    key = _stamp(wiki)
    got = getattr(wiki, "_facts_cites", None)
    if got is None or got[0] != key:
        got = wiki._facts_cites = (key, citations.load(wiki.root))
    return got[1]


def _index(wiki) -> dict:
    """Every Event with two or more entries named, read once: {entry: [event, ...]}. An event: {h, name, ends, org, pages,
    q, d, recs}."""
    got = getattr(wiki, "_facts_index", None)
    key = _stamp(wiki)
    if got is not None and got[0] == key:
        return got[1]
    cites = _cites(wiki)
    by: dict[str, list] = {}
    listed = wiki.listed
    for h, p in wiki.pages.items():
        if p["schema"] != "Event" or h not in listed:
            continue
        involved, organizer = [], []
        for row in p.get("infobox") or ():
            if row["prop"] in ("involved", "organizer"):
                into = organizer if row["prop"] == "organizer" else involved
                for v in row.get("values") or ():
                    if v.get("h") in listed and v["h"] != h and v["h"] not in into:
                        into.append(v["h"])
        ends = list(dict.fromkeys([*organizer, *involved]))
        if len(ends) < 2:
            continue
        recs = [m.split("/", 1)[1] if "/" in m else m for m in p.get("members") or ()]
        pages = []
        for r in recs:
            pages += [x for x in pages_of(cites, r) if x not in pages]
        quote = next((citations.shown_quote(c.get("quote")) for c in p.get("citations") or () if c.get("quote")), "") \
            or (" ".join(p.get("notes") or ()) if p.get("notes") else "")
        ev = {"h": h, "name": p.get("title") or "", "ends": ends, "org": organizer, "pages": pages, "q": quote,
              "d": _date(wiki, p), "recs": recs}
        for b in ends:
            by.setdefault(b, []).append(ev)
    wiki._facts_index = (key, by)
    return by


def _ties(wiki, own: set[str], cites: dict) -> dict[str, list]:
    """The core ties of an entry (and its posts): {the other end: [(page numbers its record is read on, the words of its role,
    the words of its notes)]}. An UnknownLink is a mention, not a tie."""
    out: dict[str, list] = {}
    for b in own:
        for r in wiki.pages[b].get("relations") or ():
            if r.get("edge") == "UnknownLink" or not r.get("other") or not r.get("rec"):
                continue
            read = set().union(*(_span(x) for x in pages_of(cites, r["rec"]))) if pages_of(cites, r["rec"]) else set()
            out.setdefault(r["other"], []).append((read, _words(r.get("role") or "", set()), _words(" ".join(r.get("notes") or ()), set())))
    return out


def restates(ev: dict, name_words: set[str], quote_words: set[str], ties: list) -> bool:
    """An Event restates a tie when it is read on the tie's page and says the tie: its name holds the tie's role ("detailed
    part-time"), or its quote is the tie's own note. Sharing the pair and the page is not enough."""
    read = set().union(*(_span(x) for x in ev["pages"])) if ev["pages"] else set()
    for pages, role, notes in ties:
        if not (read & pages):
            continue
        if role and role <= name_words:
            return True
        if len(notes) >= 4 and quote_words and len(notes & quote_words) / min(len(notes), len(quote_words)) >= 0.8:
            return True
    return False


def of(wiki, body: str) -> list[dict]:
    """The entry's facts, grouped under their kinds (see the module doc); [] for an entry with none."""
    if body not in wiki.pages:
        return []
    posts = {q for q in wiki.back.get(body, ()) if q in wiki.listed and wiki.pages[q]["schema"] == wiki.reg.roles.POST} \
        if wiki.pages[body]["schema"] != wiki.reg.roles.POST else set()
    own = {body} | posts
    cites = _cites(wiki)
    ties = _ties(wiki, own, cites)
    seen, evs = set(), []
    for b in own:
        for ev in _index(wiki).get(b, ()):
            if ev["h"] in seen:
                continue
            seen.add(ev["h"])
            others = [x for x in ev["ends"] if x not in own]
            if not others:
                continue
            nw, qw = _words(ev["name"], set()), _words(ev["q"], set())
            if any(restates(ev, nw, qw, ties.get(o, [])) for o in others):     # it only says a core tie of the same pair, on its page
                continue
            evs.append(ev)
    names = [n for b in own for n in _names(wiki, b)]
    rows: list[dict] = []
    for ev in sorted(evs, key=lambda e: (_pkey(e["pages"][0]) if e["pages"] else (2, 0, ""), e["name"])):
        ends_names = names + [n for o in ev["ends"] if o not in own for n in _names(wiki, o)]
        label = label_of(ev["name"], sorted(set(names), key=len, reverse=True) + [n for n in ends_names if n not in names])
        skip = {w for n in ends_names for w in re.findall(r"[a-z0-9]+", n.lower())}
        key, words = frozenset(ev["ends"]), _words(label, skip)
        for r in rows:                                                  # the same act read on another page
            if r["_key"] == key and _same(r["_words"], words):
                r["_pages"] += [x for x in ev["pages"] if x not in r["_pages"]]
                r["_dates"] += [x for x in ev["d"] if x not in r["_dates"]]
                break
        else:
            org = [x for x in ev["org"]]
            rows.append({"h": ev["h"], "v": label, "k": kind_of(label), "_key": key, "_words": words, "_pages": list(ev["pages"]), "_dates": list(ev["d"]),
                         "o": [{"b": o, "t": wiki.title(o, qualified=False)} for o in ev["ends"] if o not in own],
                         "dir": "→" if any(x in own for x in org) else ("←" if org else ""),
                         "via": [wiki.title(x, qualified=False) for x in ev["ends"] if x in own and x != body],
                         "q": ev["q"]})
    out = []
    for head in HEADS:
        mine = [r for r in rows if r["k"] == head]
        if mine:
            out.append({"k": head, "rows": [{k: v for k, v in r.items() if not k.startswith("_")} | {"pg": show_pages(r["_pages"]), "d": " · ".join(r["_dates"])}
                                            for r in mine]})
    return out


def count(groups: list[dict]) -> int:
    return sum(len(g["rows"]) for g in groups)
