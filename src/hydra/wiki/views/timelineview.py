"""timelineview.py — the Timeline view: the archive's dated facts as items on lanes, drawn by vis-timeline.

Read from the pages only (as the Graph and Radial are), so every view holds the same entries. Items come from
dated facts alone, nothing undated is drawn:

    life        birth to death (open-ended while a recent birth has no death; a point when an old one has none)
    <edge>      a dated link of the entry (Occupancy: a post held; Membership, Employment, Ownership, ...):
                `startDate` to `endDate`, or the period `date` names
    Event       an Event page's `date`, or its `startDate` to `endDate`
    GeoLink      a dated geolink, as any dated link

How a fact is drawn (its mark, `m`):

    bar     a start and an end: a bar between them (a life, a post held, a stake held from one year to another)
    runs    a start, no end, and still running: a bar to today, fading at its end (a living person; a post the
            cut-off review answered "still holds")
    fades   a start, no end, for a post (Occupancy, Employment, Membership, Directorship): a bar fading out past its
            last evidence, with a `?` cap the cut-off review opens
    start   a start, no end, for anything else (an Ownership: a stake bought in 1995): a diamond at the start and no
            bar, because nothing says when it ended or that it has not
    end     only an end (a stake sold, a death with no birth): a square at the end
    point   one day: a dot on its entry's lane
    event   an Event page: a dot on the Events lane, or a band there when the Event has a start and an end
    coarse  a date given only as a year or a month ("1985", "1985-11") names a span, not a day: a faint band across
            it with both ends soft, never a dot at one guessed spot (owner, 2026-11-21)

Which of runs, fades and start a link kind with no end draws is wiki.yaml `timeline_marks:`
over MARKS. A date a record marks approximate (`_meta.approx`: circa, decade, before, after, uncertain) keeps its soft
edge: the item says which end is approximate (`ap`). The address is the one every view reads (designs D1,
viewurl.py): ?c=<collection or group key>&focus=<record or H id>&depth=<n>&edges=<fact kinds>&from=<year>&to=<year>,
plus `lanes=entry,type,…` (what a lane is: one or several of entry|type|collection|post, each set under its own
heading, a fact drawn in each) and `type=<schema>,…` (only those categories' entries; the
toolbar's menu lists the schema types the archive has dated facts for). `assets/timelineview.js` draws it. Live only, as the Graph.

    fact    {id, b (the entry the fact is about), k (kind), o (the other entry or post), t (what it says), s, e (first and
            last day, ISO), ap ([start approximate, end approximate]), open (still running: lives), q (an open-ended
            post, Occupancy/Employment/Membership: e is its last evidence, drawn fading with a `?` cap that a later
            cut-off review opens), rec (an Occupancy, Employment or Membership of this archive: its record id, the
            cut-off review's `end-<rec>`), inf (the cut-off answer ended it: e is that date, inferred, and inf its basis
            `<kind>:<id>`), holds (answered "still holds": runs to today), pk (the key a pin names: the Event's body, or
            `<body>.<first day>`), m (the mark, above: "" is a bar), pct (an Ownership's stake, a number, when the
            record gives its `percentage`)}
"""
from __future__ import annotations

import json
import math
from datetime import date as _date

from hydra.archive import collmeta
from hydra.schema import dates, loader as schema
from hydra.sources import citations
from hydra.wiki.views import graph, timelinekit, viewside, viewurl
from hydra.geo.countries import countries
from hydra.wiki.look import assets, icons, mapvendor, rarity

LANES = {"entry": "Entity", "type": "Type", "collection": "Collection", "post": "Post"}
LANE_CAP = 48              # lanes drawn: with a focus its neighbourhood, without the busiest
ITEM_CAP = 1600            # items drawn over those lanes
DEPTH = 1
LIFE = {"start": ("birthDate", "incorporationDate", "foundingDate", "buildDate"), "end": ("deathDate", "dissolutionDate")}
EVENT = ("Event",)
NEVER = ("Family", "Associate")      # links that carry no period
NO_END = ("start", "fades", "runs")   # what a link with a start and no end draws (module docstring)
MARKS = {"Occupancy": "fades", "Employment": "fades", "Membership": "fades", "Directorship": "fades"}   # any other: start
FADE = 3                              # years a fading open end is drawn past its last evidence
EVENTS = "events"                     # the lane of dated Events and single-date facts, on top
EVENT_CAP = 200
RECENT = 100                          # years: a birth this recent without a death is still living
FILES = mapvendor.TIMELINE_FILES      # these two live in mapvendor (wiki/links.py asks it without loading this page)
available = mapvendor.timeline_available


def _value(box) -> tuple[str, str | None]:
    v = (box.get("values") or [{}])[0]
    return str(v.get("value") or ""), v.get("approx")


def _prop(p, names):
    for box in p.get("infobox") or ():
        if box["prop"] in names and box.get("values"):
            val, ap = _value(box)
            if val and dates.bounds(val):
                return val, ap
    return None, None


def _first(value):
    b = dates.bounds(value) if value else None
    return b[0] if b else None


def _last(value):
    b = dates.bounds(value) if value else None
    return b[1] if b else None


def mark(wiki, kind: str) -> str:
    """What a `kind` link with a start and no end draws: wiki.yaml `timeline_marks:`, else MARKS, else a start mark."""
    given = (wiki.conf.get("timeline_marks") or {}).get(kind)
    return given if given in NO_END else MARKS.get(kind, "start")


def _span(start, end, when, ap_s=None, ap_e=None, today: _date | None = None):
    """-> (first day, last day, approximate flags, open) for a fact's dates, or None when it has none."""
    today = today or _date.today()
    if start or end:
        s, e = _first(start), _last(end) if end else None
        if not s and end:                                   # only an end: a point there
            s, e = _first(end), _last(end)
            return s, e, [bool(ap_e), bool(ap_e)], False
        if not s:
            return None
        if e:
            return s, e, [bool(ap_s), bool(ap_e)], False
        if int(s[:4]) >= today.year - RECENT:               # no end: still running, if not long ago
            return s, today.isoformat(), [bool(ap_s), False], True
        return s, s, [bool(ap_s), False], False
    if when and _first(when):
        return _first(when), _last(when), [bool(ap_s), bool(ap_s)], False
    return None


def facts(wiki, bodies=None, today: _date | None = None) -> list[dict]:
    """Every dated fact of the listed entries (of `bodies` when given); see the module docstring."""
    out, seen = [], set()
    title = lambda b: wiki.title(b) if b in wiki.pages else ""

    def add(b, k, t, o, sp, extra=None, only=""):
        """`only`: "start" or "end" when the record gives just that end of a span."""
        extra = extra or {}
        if not sp:
            return
        key = (b, k, o, sp[0], sp[1])
        if key in seen:
            return
        seen.add(key)
        f = {"id": len(out), "b": b, "k": k, "t": t, "o": o, "s": sp[0], "e": sp[1], "ap": sp[2], "open": sp[3], "m": ""}
        how = ("runs" if k == "life" else mark(wiki, k)) if only == "start" and not extra.get("holds") and not extra.get("inf") else ""
        if how and not sp[3]:                                   # started long ago, no end: only the start is known
            how = "start"
        if how == "fades":                                      # a post: faded after its last evidence, never run to today
            f["open"], f["q"] = False, True
            f["e"] = _date(int(sp[0][:4]) + FADE, int(sp[0][5:7]), 1).isoformat()
        elif how == "start":                                    # the start is the fact: no bar claims it ran on
            f["open"], f["e"], f["m"] = False, sp[0], "start"
        elif only == "end":
            f["m"] = "end"
        elif k == "Event":
            f["m"] = "event" if only != "both" else "span"
        elif not sp[3] and k != "life" and (sp[0] == sp[1] or only == "date"):
            f["m"] = "point"
        f.update({x: y for x, y in extra.items() if x != "ans"})
        if extra.get("ans") == "unknown" and f.get("q"):      # answered "unknown": still faded, the cap says so
            f["unk"] = True
        f["pk"] = b if k == "Event" else f"{b}.{sp[0]}"
        out.append(f)

    for b in sorted(wiki.listed):
        if bodies is not None and b not in bodies:
            continue
        p = wiki.pages[b]
        born, bap = _prop(p, LIFE["start"])
        died, dap = _prop(p, LIFE["end"])
        if born or died:
            add(b, "life", title(b), None, _span(born, died, None, bap, dap, today), only=_only(born, died))
        if p["schema"] in EVENT or _own_dated(p["schema"]):
            a, aap = _prop(p, ("startDate",))
            z, zap = _prop(p, ("endDate",))
            d, dap2 = _prop(p, ("date",))
            if a or z or d:                                     # an Event, or any entry dated in its own right (a Document,
                vague = bool(d and not a and not z and _coarse(d))   # a Payment): on the top area. "1985" spans its year
                kind = "Event" if p["schema"] in EVENT else p["schema"]
                lead = _lead(p)
                add(b, kind, title(b), None, _span(a, z, d, aap or dap2 or vague, zap, today),
                    {**({"coarse": True} if vague else {}), **({"lead": lead} if lead else {}),
                     **({"own": True} if kind != "Event" else {})},
                    only="both" if (a and z and _first(a) != _first(z)) or vague else "")
        for r in p.get("relations") or ():
            if r.get("side") != "source" or r.get("edge") in NEVER:
                continue
            ap = r.get("approx") or {}
            o = r.get("other")
            inf = r.get("inferred") or {}                       # a person's cut-off judgement (review/cutoffs.py): drawn, never stated
            start, end = r.get("startDate"), r.get("endDate") or inf.get("endDate")
            vague = bool(r.get("date") and not start and not end and _coarse(r.get("date")))
            sp = _span(start, end, r.get("date"), ap.get("startDate") or ap.get("date") or vague, ap.get("endDate"), today)
            extra = {"rec": r["rec"]} if r.get("rec") else {}
            if vague:
                extra["coarse"] = True
            pct = _pct(r.get("percentage"))
            if pct is not None:
                extra["pct"] = pct
            if inf and sp:
                extra["inf"] = inf["basis"]
            elif r.get("answered") == "holds" and sp:           # still holds: runs to today
                sp = (sp[0], (today or _date.today()).isoformat(), [sp[2][0], False], True)
                extra["holds"] = True
            elif r.get("answered") == "unknown":
                extra["ans"] = "unknown"
            add(b, r["edge"], title(o) or r.get("name") or "", o if o in wiki.pages else None, sp, extra,
                only=_only(start, end) or ("date" if r.get("date") and not vague else ""))
    return out


LEAD = ("organizer", "involved", "author", "issuer", "authority", "parties", "plaintiff", "defendant")


def _own_dated(schema_name: str) -> bool:
    """An entry dated in its own right (a Document, a Sanction, a Court case): not a link (links draw on their ends'
    lanes) and not a life (birth and death draw as one)."""
    s = schema.SCHEMA.get(schema_name) or {}
    return not s.get("edge") and schema_name not in EVENT


def _lead(p: dict) -> str | None:
    """The entry an Event (or another dated entry) is chiefly about: its organizer, else the first entry involved; its
    face marks the dot (owner, 2026-11-21)."""
    for prop in LEAD:
        for box in p.get("infobox") or ():
            if box["prop"] == prop:
                for v in box.get("values") or ():
                    if v.get("h"):
                        return v["h"]
    return None


def _coarse(value) -> bool:
    """A date given only as a year or a month ("1985", "1985-11"): it names a span, not a day."""
    b = dates.bounds(value) if value else None
    return bool(b and b[0] != b[1])


def _pct(value) -> float | None:
    """A stake written as `58`, `58%` or `58.5 %`, as a number from 0 to 100; None for anything else."""
    try:
        v = float(str(value).strip().rstrip("% ").replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if 0 <= v <= 100 else None


def _only(start, end) -> str:
    """Which end of a span a record gives alone: "start", "end", or "" (both, or neither)."""
    s, e = bool(start and _first(start)), bool(end and _first(end))
    return "start" if s and not e else "end" if e and not s else ""


def _post_body(wiki, post: str) -> str | None:
    p = (wiki.pages.get(post) or {}).get("infobox") or ()
    for box in p:
        if box["prop"] == "organization" and box.get("values"):
            h = box["values"][0].get("h")
            if h in wiki.pages:
                return h
    return None


def _hood(wiki, focus: str, depth: int, allowed: set) -> list[str]:
    """The focus and the entries linked to it, to `depth` links, nearest first."""
    seen, order, level = {focus}, [focus], [focus]
    for _ in range(max(1, depth)):
        nxt = []
        for x in level:
            for r in wiki.pages[x].get("relations") or ():
                o = r.get("other")
                if o in allowed and o not in seen:
                    seen.add(o)
                    nxt.append(o)
        order += sorted(nxt, key=wiki.title)
        level = nxt
    return order


def _is_event(it: dict) -> bool:
    """An Event page, or an entry dated in its own right: on the top area. A link's single date stays on its entry's
    lane, as a dot."""
    return it["k"] == "Event" or bool(it.get("own"))


COPY = 10 ** 6                        # a fact drawn again under a second lane mode gets id + COPY × n (vis ids are unique)


def lanes(wiki, m: dict, items: list[dict], mode, focus: str = "", hood=(), lane_cap: int = LANE_CAP,
          item_cap: int = ITEM_CAP) -> tuple[list[dict], list[dict]]:
    """-> (groups, items) for `mode` (one, or a list: several lane sets one under another, a fact drawn in each):
    a lane per entry, entry type, collection or post; posts nest under their body. Without a focus the busiest lanes
    are kept, with one the focus's neighbourhood first; empty lanes are dropped. The top area holds Events, entries
    dated in their own right, and the facts whose lane did not fit (`spill`), so none is lost (owner, 2026-11-21).
    Each item gains `g` (its lane)."""
    modes = [mode] if isinstance(mode, str) else [x for x in mode if x in LANES] or ["entry"]
    rank = {b: i for i, b in enumerate(hood)}
    top = [{**it, "g": EVENTS} for it in items if _is_event(it)]
    rest = [it for it in items if not _is_event(it)]
    groups, drawn = [], []
    for n, md in enumerate(modes):
        gs, its, left = _lanes_one(wiki, m, rest, md, rank, lane_cap, item_cap)
        if n == 0:
            top += [{**it, "g": EVENTS, "spill": True} for it in left]
        if len(modes) > 1:                                      # each set under its own heading; ids kept apart
            pre = lambda x: f"{md}:{x}"
            gs = [{**g, "id": pre(g["id"]), **({"kids": [pre(k) for k in g["kids"]]} if g.get("kids") else {})}
                  for g in gs]
            kids = {k for g in gs for k in g.get("kids") or ()}
            gs = [{"id": f"mode:{md}", "t": LANES[md], "b": "", "kids": [g["id"] for g in gs if g["id"] not in kids],
                   "head": True}] + gs
            its = [{**it, "g": pre(it["g"]), "id": it["id"] + COPY * n} for it in its]
        groups += gs
        drawn += its
    top = top[:EVENT_CAP]
    if top:
        groups = [{"id": EVENTS, "t": "Events", "b": "", "events": True}] + groups      # on top (owner, B162)
    return groups, top + drawn


def _lanes_one(wiki, m: dict, items: list[dict], mode: str, rank: dict, lane_cap: int,
               item_cap: int) -> tuple[list[dict], list[dict], list[dict]]:
    """-> (groups, items, left out) for one lane mode."""
    tag: dict[str, tuple[str, str]] = {}                       # lane id -> (name, body for its link)
    rows = []
    for it in items:
        b = it["b"]
        if mode == "post":
            if it["k"] != "Occupancy" or not it["o"]:
                continue
            g = it["o"]
            tag[g] = (wiki.title(g), g)
        elif mode == "type":
            g = wiki.pages[b]["schema"]
            tag[g] = (wiki.type_label(g), "")
        elif mode == "collection":
            ci = (m["nodes"].get(b) or {}).get("c") or []
            g = m["sets"]["collection"][ci[0]] if ci else ""
            if not g:
                continue
            tag[g] = (g, "")
        else:
            g = b
            tag[g] = (wiki.title(b), b)
        rows.append({**it, "g": g})
    by: dict[str, list] = {}
    for it in rows:
        by.setdefault(it["g"], []).append(it)
    order = sorted(by, key=lambda g: (rank.get(g, 10 ** 6), -len(by[g]), tag[g][0].lower()))
    keep, n = [], 0
    for g in order[:lane_cap]:
        if n + len(by[g]) > item_cap and keep:
            break
        keep.append(g)
        n += len(by[g])
    keep.sort(key=lambda g: (min(i["s"] for i in by[g]), tag[g][0].lower()))
    groups = [{"id": g, "t": tag[g][0], "b": tag[g][1]} for g in keep]
    if mode == "post":
        bodies: dict[str, dict] = {}
        top = []
        for g in groups:
            body = _post_body(wiki, g["id"])
            if body:
                bodies.setdefault(body, {"id": "body:" + body, "t": wiki.title(body), "b": body, "kids": []})["kids"].append(g["id"])
            else:
                top.append(g)
        nested = []
        for h, g in sorted(bodies.items(), key=lambda kv: min(i["s"] for k in kv[1]["kids"] for i in by[k])):
            nested.append(g)
            nested += [x for x in groups if x["id"] in g["kids"]]
        groups = nested + top
    kept = set(keep)
    return groups, [i for g in keep for i in by[g]], [i for g in order if g not in kept for i in by[g]]


def _cats(wiki, allf: list[dict]) -> list[dict]:
    """The categories the Timeline can be narrowed to: every schema type with dated facts in the archive, the busiest
    first, named as a reader says them (plural). Read from the pages, not listed here."""
    n: dict[str, int] = {}
    for f in allf:
        s = (wiki.pages.get(f["b"]) or {}).get("schema")
        if s:
            n[s] = n.get(s, 0) + 1
    return [{"s": s, "t": wiki.type_label(s, plural=True)} for s in sorted(n, key=lambda s: (-n[s], s))]


CORE = 0.9                            # the share of dated items the opening window holds
FEW = 10                              # fewer items than this: the window holds them all
WIDE = 60                             # a window this many years wide rounds to decades, a narrower one to years
LONE = 2                              # years either side of a single date


def _years(items: list[dict]) -> list[float]:
    """Where each dated item sits, in fractional years: its start, and its end when that is a recorded one (not today
    for a running bar, not the fade past a post's last evidence)."""
    out = []
    for it in items:
        ends = [it["s"]] if it.get("open") or it.get("q") or it.get("m") in ("start", "end", "point", "event") else [it["s"], it["e"]]
        for d in ends:
            try:
                y, mo = int(d[:4]), int(d[5:7] or 1)
            except (TypeError, ValueError):
                continue
            if y > 0:
                out.append(y + (mo - 1) / 12)
    return sorted(out)


def default_span(items: list[dict]) -> list[int] | None:
    """The years the Timeline opens on, [first, last] (the last year whole), from the dated items it will draw: the
    shortest span holding about 90% of them, so one date far from the rest does not stretch it (all of them when there
    are few), padded a little, and rounded outward to years, or to decades when wide. A single date gets a small window
    around it; no dated item gives None (the Timeline fits all, as before). Zooming out still reaches every item."""
    ys = _years(items)
    if not ys:
        return None
    k = len(ys) if len(ys) < FEW else math.ceil(CORE * len(ys))
    first = min(range(len(ys) - k + 1), key=lambda i: ys[i + k - 1] - ys[i])
    lo, hi = ys[first], ys[first + k - 1]
    if hi - lo < 1:
        return [math.floor(lo) - LONE, math.floor(hi) + LONE]
    pad = max(1.0, (hi - lo) * 0.05)
    lo, hi = math.floor(lo - pad), math.floor(hi + pad)
    if hi - lo >= WIDE:
        lo, hi = lo // 10 * 10, hi // 10 * 10 + 9
    return [max(1, lo), hi]


STRIP_KINDS = (("event", ("Event",)), ("org", ("Organization",)), ("place", ("Place", "Feature")))


def strip_kind(wiki, body: str) -> str | None:
    """What an entry is in the strip above the Timeline (assets/timelinestrip.js): "event", "person", "org" or "place";
    None for anything else (a document, a post), which the strip does not show. Read from the schema's ancestors."""
    p = wiki.pages.get(body)
    if not p:
        return None
    chain = schema.ancestors(p["schema"]) or (p["schema"],)
    if wiki.reg_for(p).roles.PERSON in chain:
        return "person"
    return next((k for k, names in STRIP_KINDS if any(n in chain for n in names)), None)


def strip(wiki, bodies) -> dict:
    """What the strip needs beyond the Timeline's nodes: {kind: {body: kind}, at: {body: {p (its place), t (the
    place's name), ll ([lon, lat]), c (its country's name)}, q: {body: the quote it cites}, r: {body: its rarity gem},
    lv: {body: its rarity level} (model() turns it into `rank`, see priority)}. `at` is an entry's primary place (the Atlas's data,
    geo/query.py), a Place's own point, else its country's label point; an entry with none has none."""
    gm = viewside.geo_model(wiki)
    cc = countries()
    kind, at, quote, gem, level = {}, {}, {}, {}, {}
    for b in sorted(bodies):
        k = strip_kind(wiki, b)
        if k:
            kind[b] = k
        r = rarity.of(wiki, b) if b in wiki.pages else None
        if r and (g := rarity.mark(wiki, r, 13)):              # the gem of its rarity, on any card that has one
            gem[b] = g
        if r and isinstance(r.get("level"), int):
            level[b] = r["level"]
        if k in (None, "event"):                                # a rich event card: the quote its entry cites
            q = next((citations.shown_quote(c.get("quote")) for c in wiki.pages[b].get("citations") or () if c.get("quote")), "") if b in wiki.pages else ""
            q = " ".join(q.split())
            if q:
                quote[b] = q if len(q) <= 280 else q[:279].rstrip() + "…"
        row = (gm.rows.get(b) if gm else None) or {}
        if not row:
            continue
        loc = next((x["location"] for x in row.get("primary") or () if x.get("location") in wiki.pages), None)
        if k == "place":
            loc = b
        locrow = (gm.rows.get(loc) if loc else None) or {}
        code = next((c for c in (row.get("countries") or locrow.get("countries") or ()) if c in cc), None)
        ll = (row if loc == b else locrow).get("centroid") or row.get("centroid") or (cc[code][1:] if code else None)
        if loc and ll:
            at[b] = {"p": loc, "t": wiki.title(loc), "ll": [round(ll[0], 3), round(ll[1], 3)],
                     **({"c": cc[code][0]} if code else {})}
    return {"kind": kind, "at": at, "q": quote, "r": gem, "lv": level}


def _year(d: str) -> float | None:
    try:
        return int(d[:4]) + (int(d[5:7] or 1) - 1) / 12
    except (TypeError, ValueError):
        return None


def priority(items: list[dict], levels: dict[str, int]) -> dict[str, int]:
    """B158: the order in which the Timeline gives an entry room as it zooms out (assets/timelinestrip.js and the Events
    icons): rarer first (its rarity level), then the more items naming it (its facts and ties: as the entry, the other
    side or whom an event is about), then the longer its dated span, then its id. {body: rank}, 0 first."""
    ties: dict[str, int] = {}
    lo: dict[str, float] = {}
    hi: dict[str, float] = {}
    for i in items:
        for b in {i.get("b"), i.get("o"), i.get("lead")} - {None, ""}:
            ties[b] = ties.get(b, 0) + 1
            for d in (i.get("s"), i.get("e")):
                y = _year(d)
                if y is not None:
                    lo[b], hi[b] = min(lo.get(b, y), y), max(hi.get(b, y), y)
    order = sorted(ties, key=lambda b: (-levels.get(b, 0), -ties[b], -(hi.get(b, 0) - lo.get(b, 0)), b))
    return {b: n for n, b in enumerate(order)}


def _places_of(wiki, bodies) -> set:
    """The place entries the given entries sit at, so the strip can open them in the column."""
    gm = viewside.geo_model(wiki)
    out = set()
    for b in bodies:
        row = (gm.rows.get(b) if gm else None) or {}
        out |= {x["location"] for x in row.get("primary") or () if x.get("location") in wiki.pages}
    return out


def _collections(wiki) -> list[dict]:
    """The collections a reader can pick on the toolbar: {k (the `c=` key), t (its title)}, the collection groups first."""
    conf = collmeta.meta(wiki.root)
    out = [{"k": k, "t": g["title"]} for k, g in collmeta.groups(conf).items()]
    colls = conf.get("collections") if isinstance(conf.get("collections"), dict) else {}
    return out + [{"k": k, "t": collmeta.collection_title(conf, k)} for k in colls]


def model(wiki, L, query: dict | None = None, today: _date | None = None) -> dict:
    """What to draw for the address's query (parse_qs lists, or plain strings)."""
    q = {k: (v[-1] if isinstance(v, (list, tuple)) else v) for k, v in (query or {}).items() if v}
    v = viewurl.resolve(wiki, query or {})
    g = graph.model(wiki, L)
    scope = set(v.get("bodies") or wiki.listed)
    allf = facts(wiki, scope, today)
    kinds = sorted({f["k"] for f in allf}, key=lambda k: (k != "life", k != "Event", k))
    on = [k for k in (v.get("edges") or kinds) if k in kinds] or kinds
    modes = [x for x in dict.fromkeys(str(q.get("lanes") or "").split(",")) if x in LANES] or ["entry"]
    mode = modes[0]
    focus = v.get("focus") if v.get("focus") in wiki.listed else ""
    hood = _hood(wiki, focus, min(2, max(1, v.get("depth") or DEPTH)), scope) if focus else []
    cats = _cats(wiki, allf)
    picked = [x for x in dict.fromkeys(str(q.get("type") or "").split(",")) if x in {c["s"] for c in cats}]
    cat = ",".join(picked)
    pool = [f for f in allf if f["k"] in on and (not hood or f["b"] in hood or ("post" in modes and f["o"] in hood))
            and (not picked or wiki.pages[f["b"]]["schema"] in picked)]
    lo, hi = v.get("from"), v.get("to")
    groups, items = lanes(wiki, g, pool, modes, focus, hood)
    need = ({i["b"] for i in items} | {i["o"] for i in items if i["o"]} | {i["lead"] for i in items if i.get("lead")}
            | {x["b"] for x in groups if x["b"]} | set(hood))
    need |= _places_of(wiki, need)                              # the places the strip shows open in the column
    side = strip(wiki, need)
    side["rank"] = priority(items, side.pop("lv"))
    nodes = {b: n for b, n in g["nodes"].items() if b in need}
    for b in need - set(nodes):                                  # a place the graph does not list: enough of a node to open its card
        if b in wiki.pages and side["kind"].get(b) == "place":
            nodes[b] = {"t": wiki.title(b), "s": wiki.pages[b]["schema"], "k": wiki.type_label(wiki.pages[b]["schema"]), "img": None,
                        "former": False, "c": [], "g": []}
    return {"groups": groups, "items": items, "kinds": kinds, "on": on, "mode": mode, "modes": modes, "lanes": LANES,
            "focus": focus, "span": default_span(items),
            "from": lo, "to": hi, "today": (today or _date.today()).isoformat(), "nodes": nodes, "sets": g["sets"],
            "conf": g["conf"], "pins": [x for x in str(q.get("pin") or "").split(",") if x], "colours": g["colours"], "order": g["order"], "page": g["page"], "depth": DEPTH,
            "names": {b: wiki.title(b) for b in sorted({f["b"] for f in allf})},
            "kit": timelinekit.page(wiki), "colls": _collections(wiki), "c": str(q.get("c") or ""), "cats": cats, "cat": cat, "picked": picked, "strip": side}


STRIP_ICONS = (("band", "tabler:layout-align-top", "Highlights in the timeline"), ("top", "tabler:layout-navbar", "Strip on top"), ("bottom", "tabler:layout-bottombar", "Strip at the bottom"),
               ("off", "tabler:layout-navbar-inactive", "Strip off"))


def _strip_button(wiki) -> str:
    """The toolbar's one button for the strip: it cycles Band, Top, Bottom, Off (timelinestrip.js); each state shows its own icon."""
    return ("<button type=button id=tl-pos class=vt-icon title='Strip' aria-label='Strip' data-pos=band>"
            + "".join(f"<span data-s={s} title='{t}'>{icons.svg(wiki.root, ic, 16)}</span>" for s, ic, t in STRIP_ICONS)
            + "</button>")


def render(wiki, L, query: dict | None = None) -> str:
    m = model(wiki, L, query)
    data = json.dumps(m, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    missing = ("<p class='meta geomap-missing'>The Timeline's library is missing: run "
               "<code>python -m hydra.wiki.look.mapvendor</code>.</p>") if not available() else ""
    body = ("<h1>Timeline</h1>" + missing +
            "<div class='vs-own rp-chips graph-chips' id=tl-kinds role=group aria-label='Facts' data-key=tl-kinds data-label=Shown data-icon=layers hidden></div>"
            "<div class='radial vwrap'>"
            + viewside.chart_tools(wiki, viewside.tool(wiki, "tl-coll", "stack-2", "Collection") + viewside.tool(wiki, "tl-menu", "list", "Lanes") + "<span id=tl-focus></span>"
                             + viewside.tool(wiki, "tl-out", "minus", "Zoom out") + viewside.tool(wiki, "tl-in", "plus", "Zoom in")
                             + viewside.tool(wiki, "tl-fit", "maximize", "Fit") + _strip_button(wiki))
            + "<div class=tl-col id=tl-col data-strip=band><div class=tl-strip id=tl-strip role=list aria-label='In view'></div>"
              "<div class='radial-stage tl-stage' id=tl-stage></div></div>"
            + viewside.html() + "</div>"
            + viewside.script(wiki, L, sorted(m["nodes"]), "timeline") +
            "<link rel=stylesheet href='/geo/vendor/vis-timeline-graph2d.min.css'>"
            "<script src='/geo/vendor/vis-timeline-graph2d.min.js'></script>"
            f"<script type=application/json id=tl-data>{data}</script>"
            f"{assets.tag('timelineview.js')}{assets.tag('timelinestrip.js')}")
    return wiki.frame(L, "Timeline", body)
