"""cutoffs.py — the cut-off review: a post, job or membership with a start and no end, and what could end it.

Every Occupancy, Employment and Membership of this archive with a `startDate` and no `endDate` is one question,
`end-<record id>`. The wiki's pages already hold the evidence, so the candidates are read from them:

    death      the holder died (or was dissolved) after the start
    dissolved  the organisation of an Employment or Membership was dissolved after the start
    successor  the next holder's start, in the same post (Occupancy)
    event      a dated Event the holder is part of, after the start
    mention    a later date in the text the link was recorded from
    ended      another post of the holder's ended after the start (the loosest evidence, so it ranks last)

A person picks one, or "still holds", or "unknown". What they pick is a judgement, not something a source says:
it is kept as `end-<id>: {end, basis}` (basis `<kind>:<id>`, the candidate's own), `{state: holds}` or
`{state: unknown}` in verdicts.yaml (review/verdicts.py), and the universe build draws it as an inferred end
(`inferred.endDate` on the relation), never as the link's `endDate`.

    links(root)       every such link, open or answered: {key, rec, b, who, other, post, kind, start, state, cands}
    cards(root)       the open ones, as the Review page's "Open ends" cards
    choice_value(c)   the verdict a choice string means: "holds", "unknown" or "<date>@<kind>:<id>"
"""
from __future__ import annotations

import re
from datetime import date as _date
from pathlib import Path

from hydra.schema import dates
from hydra.archive import layout, resources
from hydra.review import verdicts as vd

KINDS = ("Occupancy", "Employment", "Membership")
DIED = ("deathDate", "dissolutionDate")
ORDER = ("death", "dissolved", "successor", "event", "mention", "ended")
EVENT_CAP = 3
ASK = {"Occupancy": "Until when did {who} hold {post}?", "Employment": "Until when did {who} work for {post}?",
       "Membership": "Until when was {who} a member of {post}?"}
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_MENTION = re.compile(r"(?:\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?\b(1[5-9]\d\d|20\d\d)\b", re.I)


def choice_value(choice: str) -> dict:
    """The verdict a choice means; ValueError when it is none."""
    c = str(choice or "").strip()
    if c in vd.END_STATES:
        return {"state": c}
    date, _, basis = c.partition("@")
    v = {"end": date, "basis": basis}
    if not vd.valid_end(v):
        raise ValueError("an open end takes holds, unknown, or <YYYY[-MM[-DD]]>@<kind>:<id>")
    return v


def _prop(page: dict, names) -> str | None:
    for box in page.get("infobox") or ():
        if box["prop"] in names:
            for v in box.get("values") or ():
                if v.get("value") and dates.bounds(v["value"]):
                    return str(v["value"])
    return None


def _first(d: str | None) -> str | None:
    b = dates.bounds(d) if d else None
    return b[0] if b else None


def _mentions(texts) -> list[str]:
    out = []
    for t in texts:
        for m in _MENTION.finditer(t or ""):
            mon, y = m.groups()
            out.append(f"{y}-{MONTHS[mon[:3].lower()]:02d}" if mon else y)
    return out


def _pages(root: Path) -> dict[str, dict]:
    return {p["body"]: p for p in resources.read_jsonl_kept(root / layout.UNIVERSE_PARSED / "pages.jsonl")
            if (p.get("scope") or {}).get("in", True)}


def _events(pages: dict) -> dict[str, list[tuple[str, str, str, frozenset]]]:
    """Per entry, the dated Events it is part of: [(first day, date as written, Event body, everyone the Event involves)]."""
    out: dict[str, list] = {}
    for b, p in pages.items():
        if p.get("schema") != "Event":
            continue
        raw = _prop(p, ("startDate", "date"))
        d = _first(raw)
        if not d:
            continue
        who = {v["h"] for box in p.get("infobox") or () for v in box.get("values") or ()
               if v.get("h") in pages and v["h"] != b}
        for h in who:
            out.setdefault(h, []).append((d, raw, b, frozenset(who)))
    return out


def _cand(kind: str, date: str, id_: str, label: str, h: str | None, src: str = "") -> dict:
    """One candidate: its date, kind, the record it comes from (`id`), a short label, and the page (`h`, titled `src`)
    that shows the evidence."""
    return {"kind": kind, "date": date, "id": id_, "label": label, "h": h, "src": src,
            "choice": f"{date}@{kind}:{id_}"}


def _cands(pages: dict, events: dict, b: str, r: dict, rec: str, p: dict, today: str) -> list[dict]:
    start = _first(r["startDate"])
    title = lambda x: (pages.get(x) or {}).get("title") or x
    late = lambda d: bool(_first(d)) and _first(d) > start and _first(d) <= today
    out = []
    died = _prop(p, DIED)
    if died and start < _first(died) <= today:
        out.append(_cand("death", died, b, "Dissolved" if _prop(p, ("deathDate",)) is None else "Died", b))
    o = r.get("other")
    if o in pages:
        if r["edge"] != "Occupancy":
            gone = _prop(pages[o], ("dissolutionDate",))
            if gone and late(gone):
                out.append(_cand("dissolved", gone, o, f"{title(o)} dissolved", o))
        else:
            later = sorted((_first(x["startDate"]), x["startDate"], x["other"]) for x in pages[o].get("relations") or ()
                           if x.get("edge") == "Occupancy" and x.get("side") == "target" and x.get("other") != b
                           and x.get("startDate") and late(x["startDate"]))
            if later:
                _, d, who = later[0]
                out.append(_cand("successor", d, who, f"{title(who)} took over", who))
    # an Event ends a post only when it involves the post's body, the next holder (a successor's start) or one of
    # the holder's own other posts, or falls on the holder's death
    posts = {x.get("other") for x in p.get("relations") or ()
             if x.get("side") == "source" and x.get("edge") in KINDS and x.get("rec") != rec and x.get("other")}
    relevant = ({o} if o in pages else set()) | {c["id"] for c in out if c["kind"] == "successor"} | posts
    died_day = _first(died)
    for d, raw, ev, who in sorted(events.get(b, ()), key=lambda t: t[:3]):
        if start < d <= today and (who & relevant or d == died_day):
            out.append(_cand("event", raw, ev, title(ev), ev))
            if sum(c["kind"] == "event" for c in out) >= EVENT_CAP:
                break
    ended = sorted(((_first(x["endDate"]), x) for x in p.get("relations") or ()
                   if x.get("side") == "source" and x.get("edge") in KINDS and x.get("rec") != rec and _first(x.get("endDate"))),
                   key=lambda t: t[0])
    ended = [(d, x) for d, x in ended if start < d <= today]
    if ended:
        d, x = ended[-1]
        post = title(x["other"]) if x.get("other") in pages else x.get("name") or ""
        out.append(_cand("ended", x["endDate"], x.get("rec") or x.get("other") or b, f"Left {post}" if post else "Another post ended",
                         x.get("other") if x.get("other") in pages else b))
    cites = {c["n"]: c for c in p.get("citations") or ()}
    texts = list(r.get("notes") or ()) + [cites[n].get("quote") for n in r.get("cites") or () if n in cites]
    seen = sorted({m for m in _mentions(texts) if late(m)})
    if seen:
        doc = next((d.get("h") for n in r.get("cites") or () if n in cites for d in cites[n].get("docs") or () if d.get("h")), None)
        out.append(_cand("mention", seen[-1], rec, "Last dated in the source text", doc or b))
    for c in out:
        c["src"] = title(c["h"]) if c["h"] else ""
    out.sort(key=lambda c: (ORDER.index(c["kind"]), c["date"]))
    return out


def links(root, today: str | None = None, collection: str | None = None) -> list[dict]:
    """Every Occupancy, Employment and Membership of this archive with a start and no end: `state` None while open,
    else "end", "holds" or "unknown". `cands` only while open."""
    root = Path(root)
    today = today or _date.today().isoformat()
    pages = _pages(root)
    events = _events(pages)
    rows = []
    for b, p in pages.items():
        if collection and collection not in (p.get("collection") or ())                 and not any(c.get("collection") == collection for c in p.get("citations") or ()):
            continue
        for r in p.get("relations") or ():
            rec = r.get("rec")
            if r.get("side") != "source" or r.get("edge") not in KINDS or not rec or not r.get("startDate"):
                continue
            if r.get("endDate") and not r.get("inferred"):
                continue
            o = r.get("other") if r.get("other") in pages else None
            inf = r.get("inferred") or {}
            rows.append({"key": vd.END + rec, "rec": rec, "b": b, "who": p["title"], "other": o,
                         "post": (pages[o]["title"] if o else r.get("name") or ""), "kind": r["edge"],
                         "start": r["startDate"], "end": inf.get("endDate"), "basis": inf.get("basis"),
                         "state": "end" if inf else r.get("answered"), "_r": r})
    for x in rows:
        x["cands"] = _cands(pages, events, x["b"], x.pop("_r"), x["rec"], pages[x["b"]], today) if not x["state"] else []
    rows.sort(key=lambda x: (x["who"].lower(), _first(x["start"]) or "", x["post"].lower()))
    return rows


def cards(root) -> list[dict]:
    """The open links as Review cards (g "end"): who, the post or organisation, the start, the candidates and their
    choices, then "still holds" and "unknown"; "still holds" leads when nothing says the holder is gone."""
    out = []
    for x in links(root):
        if x["state"]:
            continue
        dead = any(c["kind"] == "death" for c in x["cands"])
        out.append({"g": "end", "type": "end", "key": x["key"], "q": ASK[x["kind"]].format(who=f"“{x['who']}”", post=f"“{x['post']}”"),
                    "why": "", "who": {"name": x["who"], "h": x["b"]}, "post": {"name": x["post"], "h": x["other"], "kind": x["kind"]},
                    "start": x["start"], "cands": x["cands"], "first": "cands" if dead else "holds"})
    return out


def decided(root) -> list[dict]:
    """The answered links, as the Review page lists decisions."""
    said = {"holds": "Still holds", "unknown": "Unknown"}
    out = []
    for x in links(root):
        if x["state"]:
            out.append({"key": x["key"], "g": "end", "q": ASK[x["kind"]].format(who=f"“{x['who']}”", post=f"“{x['post']}”"),
                        "said": f"Until {x['end']}" if x["state"] == "end" else said[x["state"]], "gone": False, "stale": False})
    return out
