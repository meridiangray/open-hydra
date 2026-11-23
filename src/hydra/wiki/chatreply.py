"""chatreply.py — the mini chat's standard replies (AK-chat). No model answers: each reply is composed from what the
archive already holds, as text and links, and offers the choices that make sense next.

    reply(wiki, L, body, q) -> {text, links: [{t, href}], next: [choice]}

`body` is the entry the chat is about ("" for the archive's own chat); `q` is a choice (About, Sources, Gaps,
Suggestions, Charts, Review, Labels, Help) or anything else a person typed. GET /chat/reply?b=&q= (site.py)."""
from __future__ import annotations

ENTRY = ["About", "Sources", "Gaps", "Suggestions", "Charts"]
ARCHIVE = ["Help", "Review", "Sources", "Labels"]
GROUPS = {"merge": ("possible merge", "possible merges"), "ref": ("unclear reference", "unclear references"),
          "place": ("placement", "placements"), "arch": ("archetype question", "archetype questions"),
          "end": ("open-ended post", "open-ended posts"), "date": ("missing date", "missing dates"),
          "stale": ("stale decision", "stale decisions"), "contra": ("contradiction", "contradictions"),
          "broken": ("broken verdict", "broken verdicts")}
TYPED = "I cannot answer typed questions yet. Pick one of the choices."


def _n(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _out(text: str, nxt: list[str], links: list[dict] | None = None) -> dict:
    return {"text": text, "links": links or [], "next": nxt}


def _others(having: list[str], *drop: str) -> list[str]:
    return [c for c in having if c not in drop][:5]


def reply(wiki, L, body: str, q: str) -> dict:
    q = (q or "").strip()
    key = q.casefold()
    p = wiki.pages.get(body) if body else None
    if not key:                                    # nothing asked yet: only the choices to start from
        return _out("", ENTRY if p else ARCHIVE)
    if body and not p:
        return _out("That entry is not in this archive.", ARCHIVE)
    return (_entry(wiki, L, body, p, key) if p else _archive(wiki, L, key))


def _archive(wiki, L, key: str) -> dict:
    if key == "help":
        return _out("Pick a choice and I answer from the archive: Review counts the open questions, Sources opens the sources, "
                    "Labels opens the labelling page. Open an entry and I can speak about it.", ARCHIVE)
    if key == "review":
        try:
            from hydra.wiki import reviewqueue
            cards = reviewqueue.cards(wiki.root)
        except (Exception, SystemExit):                # an archive not built yet has no queue
            cards = []
        if not cards:
            return _out("Nothing is waiting for review.", _others(ARCHIVE, "Review"), [{"t": "Open Review", "href": "/review"}])
        by: dict[str, int] = {}
        for c in cards:
            by[c.get("g") or "other"] = by.get(c.get("g") or "other", 0) + 1
        parts = [_n(n, *GROUPS.get(g, (g, g))) for g, n in sorted(by.items(), key=lambda kv: -kv[1])]
        return _out(f"{_n(len(cards), 'question')} wait for review: " + ", ".join(parts) + ".", _others(ARCHIVE, "Review"),
                    [{"t": "Open Review", "href": "/review"}])
    if key == "sources":
        n = len(wiki.listed)
        return _out(f"The archive lists {_n(n, 'entry', 'entries')}. The Sources page groups what they cite by outlet.",
                    _others(ARCHIVE, "Sources"), [{"t": "Open Sources", "href": "/sources"}])
    if key == "labels":
        return _out("Labels attaches what entries lack: pick entries, then the field to fill.", _others(ARCHIVE, "Labels"),
                    [{"t": "Open Labels", "href": "/labelling"}])
    return _out(TYPED, ARCHIVE)


def _entry(wiki, L, body: str, p: dict, key: str) -> dict:
    title = wiki.title(body)
    if key == "about":
        got = wiki.card(L, body) or {}
        facts = []
        for label, vals in (got.get("facts") or [])[:5]:
            facts.append(f"{label}: " + ", ".join(v[0] for v in vals))
        kind = wiki.type_label(p["schema"])
        text = f"{title} is {('an ' if kind[:1].lower() in 'aeiou' else 'a ')}{kind.lower()}."
        if facts:
            text += " " + "; ".join(facts) + "."
        return _out(text, _others(ENTRY, "About"), [{"t": "Open the page", "href": L.page(body)}])
    if key == "sources":
        from hydra.wiki import facets
        try:
            outlets = facets.source(wiki, p)
        except Exception:
            outlets = []
        n = sum(len(c["docs"]) + len(c["urls"]) for c in p["citations"])
        if not n:
            return _out(f"{title} cites no source yet.", _others(ENTRY, "Sources"), [{"t": "Open Sources", "href": "/sources"}])
        text = f"{title} cites {_n(n, 'source')}"
        text += (" from " + ", ".join(outlets) + ".") if outlets else "."
        return _out(text, _others(ENTRY, "Sources"), [{"t": "Open Sources", "href": "/sources"}])
    if key == "gaps":
        from hydra.wiki import readiness
        found = readiness.gaps(p, wiki.reg_for(p))
        if not found:
            return _out(f"Readiness finds no gaps in {title}.", _others(ENTRY, "Gaps"))
        return _out(f"{_n(len(found), 'gap')} in {title}: " + "; ".join(w for _, w in found) + ".", _others(ENTRY, "Gaps"),
                    [{"t": "Label it", "href": "/labelling#sel=" + body}] if getattr(wiki, "writable", False) else [])
    if key == "suggestions":
        from hydra.wiki import suggestview as sv
        try:
            found = sv.items(wiki.root, body)
        except Exception:
            found = []
        if not found:
            return _out(f"No suggestions for {title}.", _others(ENTRY, "Suggestions"))
        parts = [f"{sum(1 for x in found if x['tab'] == t)} {name}" for t, (name, _, _) in sv.TAB_LABEL.items()
                 if any(x["tab"] == t for x in found)]
        return _out(f"{_n(len(found), 'suggestion')} for {title}: " + ", ".join(parts) + ". Open the Suggestions pill beside the action button to see them.",
                    _others(ENTRY, "Suggestions"))
    if key == "charts":
        from hydra.wiki import geomap
        rows = []
        if body in wiki.listed:
            rows.append(("Graph", L.chart(body)))          # one Graph: Radial | Directed (AK3)
        if body in wiki.on_org:
            rows.append(("Org Chart", L.org(body)))
        if L.map() and geomap.placed(wiki, body):
            rows.append(("Atlas", L.map(body)))
        if body in wiki.listed:
            rows.append(("Timeline", L.timeline(body)))
        links = [{"t": t, "href": h} for t, h in rows if h]
        if not links:
            return _out(f"No chart holds {title}.", _others(ENTRY, "Charts"))
        return _out(f"{title} is in {_n(len(links), 'chart')}: " + ", ".join(x["t"] for x in links) + ".", _others(ENTRY, "Charts"), links)
    return _out(TYPED, ENTRY)
