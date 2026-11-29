"""The Timeline view's facts and lanes (wiki/timelineview.py), on the Pollard and House of Saud demos."""
from datetime import date
from pathlib import Path

import pytest

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import timelineview as T

TODAY = date(2026, 11, 18)


@pytest.fixture(scope="module")
def pollard(demos):
    return site.Wiki(demos / "demo-pollard")


@pytest.fixture(scope="module")
def saud(demos):
    return site.Wiki(demos / "mapsaud")


def test_span_exact_open_point_and_approximate():
    assert T._span("1979-09", "1985-11-21", None, today=TODAY)[:2] == ("1979-09-01", "1985-11-21")
    s, e, ap, op = T._span("2001", None, None, today=TODAY)                 # no end, recent: still running
    assert (s, e, op) == ("2001-01-01", "2026-11-18", True)
    s, e, ap, op = T._span("1750", None, None, today=TODAY)                  # no end, long ago: a point
    assert s == e == "1750-01-01" and not op
    assert T._span(None, None, "2018", today=TODAY)[:2] == ("2018-01-01", "2018-12-31")   # a `date` is its period
    assert T._span("1932", "1953", None, True, False, today=TODAY)[2] == [True, False]     # approximate start
    assert T._span(None, "1953", None, None, True, today=TODAY)[:2] == ("1953-01-01", "1953-12-31")  # only an end
    assert T._span(None, None, None, today=TODAY) is None and T._span("not a date", None, None, today=TODAY) is None


def test_facts_are_dated_only(pollard):
    fs = T.facts(pollard, today=TODAY)
    assert fs and all(f["s"] and f["e"] and f["s"] <= f["e"] for f in fs)
    pj = next(b for b in pollard.listed if pollard.title(b) == "Jonathan Jay Pollard")
    mine = [f for f in fs if f["b"] == pj]
    assert {"life", "Employment", "Membership", "Representation"} <= {f["k"] for f in mine}
    life = next(f for f in mine if f["k"] == "life")
    assert life["s"] == "1954-08-07" and life["open"]                       # no death date: open-ended
    emp = next(f for f in mine if f["t"] == "Anti-Terrorist Alert Center")
    assert (emp["s"], emp["e"], emp["open"]) == ("1984-06-01", "1985-11-30", False)
    undated = {b for b in pollard.listed} - {f["b"] for f in fs}             # entries with no dated fact draw nothing
    assert undated and not any(f["b"] in undated for f in fs)
    assert not any(f["k"] in T.NEVER for f in fs)


def test_approximate_dates_keep_their_flag(pollard, monkeypatch):
    pj = next(b for b in pollard.listed if pollard.title(b) == "Jonathan Jay Pollard")
    rel = next(r for r in pollard.pages[pj]["relations"] if r["edge"] == "Employment" and r.get("side") == "source"
               and r.get("startDate"))
    monkeypatch.setitem(rel, "approx", {"startDate": "circa"})
    got = next(f for f in T.facts(pollard, {pj}, TODAY) if f["o"] == rel["other"])
    assert got["ap"][0] is True


def test_a_year_or_month_alone_is_a_faint_band_not_a_dot(pollard, monkeypatch):
    """Owner, 2026-11-21: "1985" means somewhere in 1985, so it spans the year with soft ends, never a dot."""
    assert T._coarse("1985") and T._coarse("1985-11") and not T._coarse("1985-11-21") and not T._coarse(None)
    pj = next(b for b in pollard.listed if pollard.title(b) == "Jonathan Jay Pollard")
    rel = next(r for r in pollard.pages[pj]["relations"] if r["edge"] == "Employment" and r.get("side") == "source"
               and r.get("startDate"))
    for k, v in (("startDate", None), ("endDate", None), ("date", "1985")):
        monkeypatch.setitem(rel, k, v)
    got = next(f for f in T.facts(pollard, {pj}, TODAY) if f["o"] == rel["other"])
    assert (got["s"], got["e"], got["ap"], got.get("coarse"), got["m"]) == ("1985-01-01", "1985-12-31", [True, True], True, "")
    monkeypatch.setitem(rel, "date", "1985-11-21")                         # one day: still a dot
    day = next(f for f in T.facts(pollard, {pj}, TODAY) if f["o"] == rel["other"])
    assert day["m"] == "point" and not day.get("coarse")


def test_several_lane_sets_and_types_at_once(saud):
    """Owner, 2026-11-21: Lanes and Show take several at once; a fact shows once per lane set."""
    L = Links(static=False)
    one = T.model(saud, L, {"lanes": "entry"}, today=TODAY)
    two = T.model(saud, L, {"lanes": "entry,type"}, today=TODAY)
    assert two["modes"] == ["entry", "type"] and [g["id"] for g in two["groups"] if g.get("head")] == ["mode:entry", "mode:type"]
    ids = [i["id"] for i in two["items"]]
    assert len(ids) == len(set(ids)) and len(two["items"]) > len(one["items"])            # copies get their own ids
    lanes_of = {g["id"] for g in two["groups"]}
    assert all(i["g"] in lanes_of for i in two["items"])
    cats = [c["s"] for c in one["cats"]][:2]
    both = T.model(saud, L, {"type": ",".join(cats)}, today=TODAY)
    assert both["picked"] == cats and {saud.pages[i["b"]]["schema"] for i in both["items"]} <= set(cats)


def test_an_event_dot_names_whom_it_is_about():
    p = {"infobox": [{"prop": "involved", "values": [{"h": "h-b"}, {"h": "h-c"}]}, {"prop": "organizer", "values": [{"h": "h-a"}]}]}
    assert T._lead(p) == "h-a" and T._lead({"infobox": [{"prop": "involved", "values": [{"value": "x"}]}]}) is None


def test_lanes_by_entry_type_and_post(saud):
    from hydra.wiki.views import graph
    g = graph.model(saud, Links(static=False))
    fs = T.facts(saud, today=TODAY)
    groups, items = T.lanes(saud, g, fs, "entry", lane_cap=10)
    groups = [x for x in groups if not x.get("events")]
    assert len(groups) == 10 and {i["g"] for i in items if i["g"] != "events"} == {x["id"] for x in groups}
    groups, items = T.lanes(saud, g, fs, "type")
    assert {"Person", T.EVENTS} <= {x["id"] for x in groups}
    groups, items = T.lanes(saud, g, fs, "post", lane_cap=30)
    assert items and all(i["k"] == "Occupancy" for i in items if i["g"] != T.EVENTS)
    ids = {x["id"] for x in groups}
    bodies = [x for x in groups if x["id"].startswith("body:")]
    assert bodies and all(k in ids for x in bodies for k in x["kids"])       # posts nest under their body
    pos = {x["id"]: n for n, x in enumerate(groups)}
    assert all(pos[x["id"]] < pos[k] for x in bodies for k in x["kids"])


def test_model_follows_the_address(saud):
    L = Links(static=False)
    whole = T.model(saud, L, {})
    assert whole["mode"] == "entry" and len(whole["groups"]) <= T.LANE_CAP + 1 and len(whole["items"]) <= T.ITEM_CAP
    focus = next(b for b in saud.listed if saud.title(b) == "Abdulaziz bin Abdul Rahman Al Saud")
    one = T.model(saud, L, {"focus": [focus], "lanes": ["post"], "edges": ["Occupancy"]})
    assert one["focus"] == focus and one["mode"] == "post" and one["on"] == ["Occupancy"]
    assert all(i["k"] == "Occupancy" for i in one["items"])
    assert T.model(saud, L, {"lanes": ["bogus"], "focus": ["nope"]})["mode"] == "entry"


def test_page_renders_and_nav_points_at_it(pollard):
    html = pollard.render_years(Links(static=False)) if False else None
    L = Links(static=False)
    page = T.render(pollard, L, {})
    assert "id=tl-data" in page and "vis-timeline-graph2d.min.js" in page
    assert L.timeline() in (None, "/timeline")
    assert Links(static=True).timeline() is None


def test_open_ended_posts_fade_and_events_lane(pollard, saud):
    fs = T.facts(pollard, today=TODAY)
    emp = next(f for f in fs if f["t"] == "Naval Ocean Surveillance Information Center")
    assert emp["q"] and not emp["open"] and emp["e"] == "1982-09-01"        # last evidence + the fade, not today
    lives = {f["t"]: f for f in fs if f["k"] == "life"}
    life = lives["Jonathan Jay Pollard"]
    assert life["open"] and not life.get("q")                               # a living person still runs to today
    dead = next((f for f in lives.values() if f["e"] and not f["open"]), None)
    assert dead is None or dead["e"] < TODAY.isoformat()                    # a death date closes the life there
    g = __import__("hydra.wiki.views.graph", fromlist=["x"]).model(saud, Links(static=False))
    groups, items = T.lanes(saud, g, T.facts(saud, today=TODAY), "entry", lane_cap=5)
    assert groups[0]["id"] == T.EVENTS
    ev = [i for i in items if i["g"] == T.EVENTS]
    assert ev and all(i["k"] == "Event" or i.get("own") or i.get("spill") for i in ev) and all(i["pk"] for i in ev)
    laned = {i["id"] for i in items if i["g"] != T.EVENTS}                  # lane cap 5: the rest wait in the top area,
    every = T.lanes(saud, g, T.facts(saud, today=TODAY), "entry")[1]        # none is lost (owner, 2026-11-21)
    assert len(items) == min(len(every), T.EVENT_CAP + len(laned)) and any(i.get("spill") for i in ev)
    one = T.model(saud, Links(static=False), {"pin": ["a,b"]})
    assert one["pins"] == ["a", "b"]


def test_marks_follow_what_the_dates_say(saud, monkeypatch):
    fs = T.facts(saud, today=TODAY)
    alw = next(b for b in saud.listed if saud.title(b) == "Alwaleed bin Talal")
    media = next(f for f in fs if f["b"] == alw and f["t"] == "Mediaset")
    assert media["m"] == "start" and media["s"] == media["e"] == "1995-01-01" and not media["open"]   # bought, no end: no bar to today
    assert not any(f["open"] for f in fs if f["k"] == "Ownership")
    one = [f for f in fs if f["k"] == "Ownership" and f["m"] == "point"]
    assert all(f["s"] == f["e"] for f in one)                                                  # one day: a dot
    vague = [f for f in fs if f["k"] == "Ownership" and f.get("coarse")]
    assert all(f["m"] == "" and f["s"] < f["e"] and f["ap"] == [True, True] for f in vague)    # a month or a year: a faint band
    assert one or vague
    assert {f["m"] for f in fs if f["k"] == "Event"} <= {"event", "span"}
    from hydra.wiki.views import graph
    groups, items = T.lanes(saud, graph.model(saud, Links(static=False)), fs, "entry")
    assert all(i["k"] == "Event" or i.get("own") or i.get("spill") for i in items if i["g"] == T.EVENTS)  # the top area
    assert all(i["g"] == i["b"] for i in items if i["m"] in ("start", "point", "end") and not i.get("spill"))  # a link's mark stays on its entry's lane
    monkeypatch.setitem(saud.conf, "timeline_marks", {"Ownership": "runs", "Occupancy": "bogus"})
    media = next(f for f in T.facts(saud, today=TODAY) if f["b"] == alw and f["t"] == "Mediaset")
    assert media["open"] and media["e"] == TODAY.isoformat() and media["m"] == ""              # wiki.yaml timeline_marks: wins
    assert T.mark(saud, "Occupancy") == "fades" and T.mark(saud, "Payment") == "start"


def test_only_an_end_is_a_square_and_only_a_start_long_ago_a_diamond():
    assert T._only("1995", None) == "start" and T._only(None, "2008-03") == "end" and T._only("1990", "2000") == ""
    assert T._only("not a date", None) == ""


def test_an_ownership_carries_its_stake_when_the_record_gives_one(saud):
    fs = T.facts(saud, today=TODAY)
    own = [f for f in fs if f["k"] == "Ownership"]
    with_pct = [f for f in own if "pct" in f]
    assert with_pct and all(0 <= f["pct"] <= 100 for f in with_pct)
    assert T._pct("58%") == 58 and T._pct(" 2.3 % ") == 2.3 and T._pct("most") is None and T._pct(140) is None


def _dots(*dates):
    return [{"s": d, "e": d, "m": "point"} for d in dates]


def test_default_span_leaves_a_lone_outlier_out():
    cluster = [f"{y}-06-15" for y in range(1860, 1890) for _ in range(2)]
    lo, hi = T.default_span(_dots("1520-01-01", *cluster))
    assert 1850 < lo <= 1860 and 1880 <= hi < 1895


def test_default_span_of_an_even_spread_holds_nearly_all():
    got = T.default_span(_dots(*[f"{y}-01-01" for y in range(1900, 2000)]))
    assert got[0] == 1890 and got[1] == 1999       # 90 of 100 years, padded, rounded to decades (wide)


def test_default_span_holds_every_item_when_there_are_few():
    got = T.default_span(_dots("1520-01-01", "1860-01-01", "1870-01-01"))
    assert got[0] <= 1520 and got[1] >= 1870


def test_default_span_around_one_date_and_none():
    assert T.default_span(_dots("1985-11-21")) == [1983, 1987]
    assert T.default_span([]) is None
    assert T.default_span([{"s": "junk", "e": "junk"}]) is None


def test_default_span_with_year_only_and_full_dates():
    bars = [{"s": "1900-01-01", "e": "1900-12-31", "m": "span"}, {"s": "1905-03-04", "e": "1906-05-06", "m": ""}]
    got = T.default_span(bars)
    assert got[0] <= 1900 and got[1] >= 1906 and got[1] - got[0] < 12
    running = [{"s": "1990-01-01", "e": "2026-11-18", "open": True, "m": "runs"}]
    assert T.default_span(running) == [1988, 1992]  # a running bar counts by its start, not today


def test_the_default_reaches_the_page(pollard):
    m = T.model(pollard, Links(static=False), {}, today=TODAY)
    assert m["span"] == T.default_span(m["items"]) and m["span"][0] < m["span"][1]
    assert '"span":[' in T.render(pollard, Links(static=False), {})


def test_strip_kinds_and_places(saud):
    """The strip above the Timeline (B56): each entry is an event, person, org or place; an entry with a primary place
    carries it with a point for the static locator."""
    m = T.model(saud, Links(static=False), {}, today=TODAY)
    kind, at = m["strip"]["kind"], m["strip"]["at"]
    assert set(kind.values()) <= {"event", "person", "org", "place"} and {"person", "org"} <= set(kind.values())
    assert all(saud.pages[b]["schema"] == "Event" for b, k in kind.items() if k == "event")
    assert at and all(set(a) >= {"p", "t", "ll"} and -180 <= a["ll"][0] <= 180 and -90 <= a["ll"][1] <= 90 for a in at.values())
    assert all(a["p"] in m["nodes"] for a in at.values())          # a place it names opens in the column
    assert all(b in m["nodes"] for b, k in kind.items() if k == "place")


def test_strip_is_on_the_page_with_its_toolbar_button(pollard):
    page = T.render(pollard, Links(static=False), {})
    assert "id=tl-strip" in page and "id=tl-col" in page and "timelinestrip" in page
    assert page.count("data-s=") == 4 and "id=tl-pos" in page      # Band, Top, Bottom and Off, one icon each


def test_the_button_cycles_band_top_bottom_off_and_the_band_is_the_default(pollard):
    """The strip's control (B71): Band first (the cards inside the timeline), then the old strip's three states."""
    page = T.render(pollard, Links(static=False), {})
    assert page.count("data-s=") == 4 and "data-s=band" in page and "id=tl-pos" in page and "data-pos=band" in page
    assert "data-strip=band" in page
    js = (Path(T.__file__).parents[1] / "assets" / "timelinestrip.js").read_text(encoding="utf-8")
    assert "POS = ['band', 'top', 'bottom', 'off']" in js


def test_stacked_icons_open_a_picker_instead_of_hitting_only_the_top_one():
    """B129: icons on one another are listed in a keyboard-reachable picker (Esc closes) on click."""
    root = Path(T.__file__).parents[1] / "assets"
    js = (root / "timelineview.js").read_text(encoding="utf-8")
    assert "function stackAt" in js and "stackPicker(list" in js and "'Escape'" in js and "role: 'menuitem'" in js
    assert "/* B129" in (root / "wiki.css").read_text(encoding="utf-8") and ".tl-stack" in (root / "wiki.css").read_text(encoding="utf-8")


def test_priority_puts_rarer_then_busier_then_longer_entries_first():
    """B158: who gets room first as the Timeline zooms out: rarity, then the items naming the entry, then its span, then its id."""
    items = [{"b": "a", "o": "", "s": "1870-01-01", "e": "1870-01-01"},
             {"b": "b", "o": "a", "s": "1870-01-01", "e": "1875-01-01"},
             {"b": "c", "o": "", "s": "1860-01-01", "e": "1880-01-01", "lead": "b"},
             {"b": "d", "o": "", "s": "1870-01-01", "e": "1870-01-01"}]
    assert T.priority(items, {}) == {"b": 0, "a": 1, "c": 2, "d": 3}        # two items each for a and b, b's span the longer; c's beats d's
    assert T.priority(items, {"d": 3})["d"] == 0                            # a rarity level outranks every count
    assert T.priority([{"b": "x", "s": "", "e": None}], {}) == {"x": 0}     # undated ends do not break it


def test_the_model_carries_each_entrys_rank(saud):
    m = T.model(saud, Links(static=False), {}, today=TODAY)
    rank = m["strip"]["rank"]
    assert "lv" not in m["strip"] and rank and sorted(rank.values()) == list(range(len(rank)))
    assert {i["b"] for i in m["items"]} <= set(rank)


def test_cards_and_icons_are_packed_not_stacked_on_one_another():
    """B158: one packer for the band and the Events icons; the band keeps to the rows it is dealt (a stacking subgroup
    beside them takes vis-timeline's inner-stack path), collapses a card to a mark or a tick, and shows no counter."""
    root = Path(T.__file__).parents[1] / "assets"
    view, strip = (root / "timelineview.js").read_text(encoding="utf-8"), (root / "timelinestrip.js").read_text(encoding="utf-8")
    assert view.count("function pack(") == 1 and "function pack(" not in strip and "pack, rank} = api" in strip
    assert "subgroupStack: {c: false, z: true}" in strip and "'mark'" in strip and "'tick'" in strip
    assert "evt: false" in view and "function iconRows" in view
    assert "/* B158" in (root / "wiki.css").read_text(encoding="utf-8")
