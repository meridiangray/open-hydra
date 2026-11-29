"""reviewpage.py — /review, drawn by the wiki's own frame: a second-level menu (assets/review.js fills it) left of
the card. The cards and the decisions already made (reviewqueue.py) go to the page as JSON; styles are the
`/* AI-rv */` block of assets/wiki.css."""
from __future__ import annotations

import json

from hydra.wiki.views import radial, viewside
from hydra.wiki.pages import reviewqueue
from hydra.wiki.look import assets


def subject(c: dict) -> str | None:
    """The entity (H body) a card is about: an archetype card's entry, an end's or a date's person. Duplicates, Mentions and
    Places name records, not entities yet. A question an agent asked: the first entity among its records."""
    if c.get("type") in ("arch", "ask"):
        return (c.get("ent") or {}).get("body")
    return (c.get("who") or {}).get("h") if c.get("type") in ("end", "date") else None


def model(wiki, cards: list[dict]) -> dict:
    """The right column's entities: those the open questions are about, with what its Filter reads (type, collections, groups)."""
    of, names = radial.memberships(wiki)
    for c in cards:                       # BE3: a question belongs to the collections of its entities and records
        keys = [(c.get(k) or {}).get("id") for k in ("a", "b")] + [c.get("key")] + [r.get("id") for r in c.get("recs") or ()]
        found = [subject(c)] + [wiki.body_of_record(k) for k in keys if k]
        c["col"] = sorted({i for b in found if b in wiki.pages for i in of(b)["c"]})
    bodies = sorted({b for c in cards if (b := subject(c)) and b in wiki.pages})
    nodes = {b: {"t": wiki.title(b), "s": wiki.pages[b]["schema"], "k": wiki.type_label(wiki.pages[b]["schema"]), **of(b)} for b in bodies}
    return {"nodes": nodes, "sets": names(), "cols": names()["collection"], "conf": radial.conf(wiki), "bodies": bodies, "dom": viewside.membership(wiki, bodies)}


def render(wiki, L, can: bool) -> str:
    cards = reviewqueue.cards(wiki.root)
    m = model(wiki, cards)
    data = json.dumps({"cards": cards, "done": reviewqueue.decided(wiki.root), "can": bool(can), **m},
                      ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    spin = ("<svg width=18 height=18 viewBox='0 0 24 24' fill=none stroke=currentColor stroke-width=2 stroke-linecap=round "
            "stroke-linejoin=round aria-hidden=true>{}</svg>")
    body = ("<div class=rv id=rv>"
            "<div class=rv-head><h1>Review</h1><span class=rv-prog id=rv-prog></span>"
            "<select id=rv-col class=rv-col aria-label=Collection hidden></select>"
            "<div class=rv-seg role=tablist>"
            "<button id=rv-vcard class=ic title='One at a time' aria-label='One at a time'>" + spin.format("<rect width=18 height=14 x=3 y=5 rx=2 />") + "</button>"
            "<button id=rv-vlist class=ic title=List aria-label=List>" + spin.format("<path d='M3 5h.01M3 12h.01M3 19h.01M8 5h13M8 12h13M8 19h13'/>") + "</button></div>"
            + ("<button class=rv-iconbtn id=rv-reset title=Reset aria-label=Reset>" + spin.format("<path d='M3 12a9 9 0 1 0 3-6.7L3 8'/><path d='M3 3v5h5'/>") + "</button>" if can else "") +
            "<button class=rv-iconbtn id=rv-helpbtn title='Keyboard shortcuts' aria-label='Keyboard shortcuts'>?</button></div>"
            "<div class=rv-shell><div class=rv-menu id=rv-menu></div><div class=rv-stage id=rv-stage data-act-stage></div>"
            "<div class=rv-right>" + viewside.html() + "</div></div>"
            "<div class=rv-help id=rv-help><div class=box><h2>Keys</h2><dl>"
            "<dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>Previous, next</dd>"
            "<dt><kbd>Y</kbd> <kbd>N</kbd></dt><dd>Yes, no</dd>"
            "<dt><kbd>1</kbd>–<kbd>9</kbd></dt><dd>Pick that candidate</dd>"
            "<dt><kbd>B</kbd></dt><dd>Both kinds</dd>"
            "<dt><kbd>U</kbd></dt><dd>Undo a decision</dd>"
            "<dt><kbd>?</kbd></dt><dd>This list</dd>"
            "</dl></div></div></div>"
            + viewside.script(wiki, L, m["bodies"], "review") +
            f"<script type=application/json id=rv-data>{data}</script>{assets.tag('review.js')}")
    return wiki.frame(L, "Review", body)
