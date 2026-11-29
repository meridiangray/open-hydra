"""The facts a chart shows beyond core ties (wiki/facts.py): which Events qualify, one line for one act read on two pages,
a label that starts with the verb, and the card JSON and the Org Chart data carrying them."""
import json

import pytest

from hydra.cli import init as hinit
from hydra.universe import build
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import facts, org

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def _make(root):
    root = hinit.create(root, name="fx", prefix="fx")
    recs = [
        P("ann", "Person", name="Ann Reed"), P("bo", "Person", name="Bo Lane"),
        P("bureau", "PublicBody", name="Bureau of Tests", alias="Bureau"),
        P("council", "PublicBody", name="Test Council"),
        P("head", "Position", name="Chief Inspector", organization="Bureau of Tests"),
        P("t1", "Employment", employee="Ann Reed", employer="Bureau of Tests", role="analyst"),
        P("t2", "UnknownLink", subject="Ann Reed", object="Bureau of Tests", role="involvement"),
        P("e1", "Event", name="Ann joins the Bureau as analyst", involved=["ann", "bureau"]),                # restates t1 on p. 5
        P("e2", "Event", name="Ann Reed applies for a post at Bureau of Tests", involved=["ann", "bureau"]),
        P("e3", "Event", name="Chief Inspector orders Ann to report", involved=["ann", "head"]),
        P("e4", "Event", name="Ann files a grievance against the Council", involved=["ann", "council"], organizer=["ann"]),
        P("e5", "Event", name="Ann files a grievance against the Council", involved=["ann", "council"], organizer=["ann"]),
        P("e6", "Event", name="Ann walks alone", involved=["ann"]),
        P("e7", "Event", name="Ann is investigated by Council", involved=["ann", "bo"]),
        P("t3", "Employment", employee="Ann Reed", employer="Test Council", role="detailed part-time"),
        P("e9", "Event", name="Ann's part-time detail to Test Council", involved=["ann", "council"]),
        P("e10", "Event", name="Ann made several false statements to Test Council supervisor", involved=["ann", "council"]),
        P("e8", "Event", name="Bo questioned by Bureau", involved=["bo", "bureau"]),
    ]
    (root / "collections" / "fx.json").write_text(json.dumps(recs), encoding="utf-8")
    cites = [("t1", "5"), ("t2", "10"), ("e1", "5"), ("e2", "6"), ("e3", "7"), ("e4", "8"), ("e5", "9"), ("e6", "9"), ("e7", "10"), ("e8", "10"), ("t3", "11"), ("e9", "11"), ("e10", "11")]
    d = root / ".hydra" / "sources"
    d.mkdir(parents=True, exist_ok=True)
    (d / "citations.jsonl").write_text("".join(json.dumps({"record": f"fx:{r}", "source": "fx:doc", "pages": p, "quote": f"quote of {r}"}) + "\n" for r, p in cites),
                                       encoding="utf-8")
    build.build(root)
    return root


@pytest.fixture
def wiki(tmp_path, built):
    return site.Wiki(built("facts", _make, "fx"))


def by(w):
    return {w.pages[b]["title"]: b for b in w.pages}


def rows(groups):
    return [r for g in groups for r in g["rows"]]


def test_an_event_naming_two_entries_is_a_fact_unless_it_restates_a_tie_on_the_same_page(wiki):
    t = by(wiki)
    got = {r["v"]: r for r in rows(facts.of(wiki, t["Bureau of Tests"]))}
    assert "Joins the Bureau" not in got and not any("joins" in v.lower() for v in got)            # Employment t1, same pair, p. 5
    assert "Applies for a post" in got and got["Applies for a post"]["pg"] == "p. 6"
    assert got["Applies for a post"]["o"] == [{"b": t["Ann Reed"], "t": "Ann Reed"}]
    assert not any("alone" in v for v in got)                                                       # names nobody else


def test_an_unknownlink_is_not_a_fact_and_does_not_hide_one(wiki):
    t = by(wiki)
    got = [r["v"] for r in rows(facts.of(wiki, t["Bo Lane"]))]
    assert any(v.startswith("Questioned") for v in got)          # p. 10, the page the UnknownLink "involvement" is read on
    assert not any(v == "involvement" for v in got)


def test_the_same_act_on_two_pages_is_one_line_with_both_pages(wiki):
    t = by(wiki)
    [g] = [r for r in rows(facts.of(wiki, t["Test Council"])) if r["v"].startswith("Files a grievance")]
    assert g["pg"] == "pp. 8 · 9" and g["dir"] == "←"             # the organizer is the other end


def test_a_posts_facts_reach_its_body_and_name_the_post(wiki):
    t = by(wiki)
    # the build leaves a post named in `involved` a red name here; the page the wiki reads when it does resolve it holds its h
    [e3] = [p for p in wiki.pages.values() if p["title"].startswith("Chief Inspector orders")]
    e3["infobox"] = [{"prop": "involved", "label": "Involved", "values": [{"h": t["Ann Reed"], "value": None}, {"h": t["Chief Inspector"], "value": None}]}]
    wiki._facts_index = None
    [r] = [r for r in rows(facts.of(wiki, t["Bureau of Tests"])) if r["v"].startswith("Orders")]
    assert r["via"] == ["Chief Inspector"] and r["dir"] == "" and r["q"] == "quote of e3"
    [mine] = [r for r in rows(facts.of(wiki, t["Ann Reed"])) if r["v"].startswith("Files a grievance")]
    assert mine["dir"] == "→" and mine["via"] == []


def test_the_label_starts_with_the_verb_and_the_kind_is_one_word(wiki):
    assert facts.label_of("Ann Reed applies for a post at Bureau of Tests", ["Ann Reed", "Bureau of Tests"]) == "Applies for a post"
    assert facts.label_of("Pollard's false statements to TF-168 supervisor", ["Pollard", "TF-168"]) == "False statements"
    assert facts.label_of("Plea bargain", ["Pollard"]) == "Plea bargain"
    assert [facts.kind_of(x) for x in ("Applies for a post", "Opens investigation", "Ordered a psychiatrist", "Memorandum", "Meets Eitan")] == \
        ["Applications", "Probes", "Orders", "Acts", "Acts"]
    heads = [g["k"] for g in facts.of(wiki, by(wiki)["Ann Reed"])]
    assert heads == [h for h in facts.HEADS if h in heads] and all(" " not in h for h in heads)


def test_pages_come_from_one_helper_and_ranges_and_lists_read(wiki):
    c = {("r", "s1"): {"pages": "14-15"}, ("r", "s2"): {"pages": "9, 14-15"}, ("x", "s"): {"pages": "1"}}
    assert facts.pages_of(c, "r") == ["9", "14-15"]
    assert facts.show_pages(["9", "14-15"]) == "pp. 9 · 14–15" and facts.show_pages(["20"]) == "p. 20" and facts.show_pages([]) == ""


def test_the_card_json_and_the_org_data_carry_the_facts(wiki):
    t = by(wiki)
    L = Links(static=False)
    card = wiki.card(L, t["Bureau of Tests"])
    assert facts.count(card["fx"]) == facts.count(facts.of(wiki, t["Bureau of Tests"])) >= 2
    json.dumps(card)
    m = org.model(wiki, L)
    assert facts.count(m["units"][t["Bureau of Tests"]]["fx"]) == facts.count(card["fx"])
    assert "fx" not in m["units"].get(t["Test Council"], {}) or facts.count(m["units"][t["Test Council"]]["fx"]) > 0


def test_an_event_beside_a_tie_on_the_same_page_stays_unless_it_says_the_tie(wiki):
    t = by(wiki)
    got = [r["v"] for r in rows(facts.of(wiki, t["Test Council"]))]
    assert "Made several false statements" in got                 # same pair, same page as the Employment "detailed part-time"
    assert not any("detail" in v.lower() for v in got)            # this one says the Employment itself
    assert "Made several false statements" in [r["v"] for r in rows(facts.of(wiki, t["Ann Reed"]))]


def test_the_head_comes_from_the_leading_verb_then_a_keyword_then_acts():
    k = facts.kind_of
    assert k("Orders Pollard to bring Navy earnings statement to Paris") == "Orders"
    assert k("Assigns Hebrew letters to pay telephones") == "Orders"
    assert k("Requests the RASIN Manual") == "Orders" and k("Directs listing of pay telephones") == "Orders"
    assert k("Made several false statements") == "Claims" and k("False statements") == "Claims"
    assert k("Claims his supervisor spoke to him") == "Claims" and k("Pledge to take care of Pollard") == "Claims"
    assert k("Removed from SCI access") == "Clearances" and k("Reinstatement") == "Clearances"
    assert k("Science camp in Israel") == "Acts"
    assert k("Applies for analytical position") == "Applications"
    assert k("Opens investigation") == "Probes" and k("Polygraph") == "Probes" and k("Arrests Pollard") == "Probes"
    assert k("Assembles NSA information") == "Acts" and k("Sentencing memoranda") == "Acts"
    assert k("Memorandum to Commanding Officer, NISC") == "Acts"


def test_a_date_shows_at_the_precision_recorded():
    d = facts.show_date
    assert d("1980-02-12") == "12 Feb 1980" and d("1980-02") == "Feb 1980" and d("1980") == "1980"
    assert d("1980", "1985") == "1980–1985" and d("1985-02", "1985-11") == "Feb–Nov 1985"
    assert d("1985-02-12", "1985-03-03") == "12 Feb – 3 Mar 1985" and d("1980-02", "1985") == "Feb 1980–1985"
    assert d("1985-02", "1985-02") == "Feb 1985" and d("", "") == "" and d("1985-02", "") == "Feb 1985"
    assert d("garbled") == ""


def test_a_fact_carries_its_date_and_a_merged_one_shows_both(tmp_path, built):
    def make(root):
        root = hinit.create(root, name="fd", prefix="fd")
        recs = [P("a", "Person", name="Ann Reed"), P("c", "PublicBody", name="Test Council"),
                P("g1", "Event", name="Ann files a grievance", involved=["a", "c"], date="1980-02-12"),
                P("g2", "Event", name="Ann files a grievance", involved=["a", "c"], startDate="1981-03", endDate="1981-09"),
                P("u", "Event", name="Ann attends a hearing", involved=["a", "c"])]
        (root / "collections" / "fd.json").write_text(json.dumps(recs), encoding="utf-8")
        d = root / ".hydra" / "sources"
        d.mkdir(parents=True, exist_ok=True)
        (d / "citations.jsonl").write_text("".join(json.dumps({"record": f"fd:{r}", "source": "fd:doc", "pages": p}) + "\n" for r, p in (("g1", "3"), ("g2", "8"), ("u", "9"))), encoding="utf-8")
        build.build(root)
        return root
    w = site.Wiki(built("factsdate", make, "fd"))
    got = {r["v"]: r for r in rows(facts.of(w, by(w)["Test Council"]))}
    assert got["Files a grievance"]["d"] == "12 Feb 1980 · Mar–Sep 1981" and got["Files a grievance"]["pg"] == "pp. 3 · 8"
    assert got["Attends a hearing"]["d"] == ""
