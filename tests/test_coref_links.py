"""Coreference inside one source (identity/coref.py), the Merge suggestions it settles (enrich/suggest.py), the whole
Suggest-links pass (enrich/links.py) with its count step (`verify: links_left`), and the party-type suggestions of the
range check (checks/ranges.py) with their one-click Review options (review/actions.py)."""
import json

import pytest

from hydra.agents import tasks
from hydra.api import Ctx, registry
from hydra.api import questions as qapi  # noqa: F401  (registers the operations)
from hydra.archive import collections_io
from hydra.checks import rules
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.enrich import links, suggest
from hydra.identity import coref
from hydra.review import questions as Q

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


# ---- the rule ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("short,full,kind,ok", [
    ("Tom Scott", "Thomas A. Scott", "Person", True),
    ("Mr. Rockefeller", "John D. Rockefeller", "Person", True),
    ("Mr. Rockefeller", "William Rockefeller", "Person", True),
    ("John Rockefeller", "John D. Rockefeller", "Person", True),
    ("John Rockefeller", "William Rockefeller", "Person", False),
    ("J. D. Rockefeller", "John D. Rockefeller", "Person", True),
    ("John D. Rockefeller", "John D. Rockefeller Jr.", "Person", False),
    ("Mrs. Scott", "Thomas A. Scott", "Person", False),
    ("Mr. Clark", "Horace F. Clark", "Person", True),
    ("Thomas A. Scott", "Thomas A. Scott", "Person", False),
    ("the Central", "New York Central Railroad", "Company", True),
    ("Standard", "Standard Oil Company", "Company", True),
    ("Standard Oil Company", "Standard Oil Company of Cleveland", "Company", False),
    ("Navy", "Navy Field Operational Intelligence Office", "PublicBody", False),
    ("Central", "Lake Shore and New York Central Railroads", "Company", False),
    ("Pennsylvania", "Franklin, Pennsylvania", "Place", False),
])
def test_a_short_form_is_contained_in_a_fuller_name(short, full, kind, ok):
    assert coref.contains(short, full, kind) is ok


def test_the_page_decides_before_the_chapter():
    c = lambda i, n, k="Person": {"id": i, "name": n, "kind": k}
    page = [c("jd", "John D. Rockefeller"), c("w", "William Rockefeller")]
    assert coref.pick("Mr. Rockefeller", "Person", page, [c("x", "Xavier Rockefeller")])["verdict"] == "question"
    got = coref.pick("Tom Scott", "Person", [], [c("tas", "Thomas A. Scott"), c("jd", "John D. Rockefeller")])
    assert got["verdict"] == "same" and got["where"] == "chapter" and got["candidates"][0]["id"] == "tas"
    assert coref.pick("Tom Scott", "Person", [], [])["verdict"] == "none"


def test_chapters_come_from_printed_headings():
    pages = {1: "CHAPTER ONE\nThe start.", 2: "More.", 3: "         CHAPTER TWO\nNext.", 4: "End."}
    ch = coref.chapters(pages)
    assert coref.chapter_pages(ch, 2) == {1, 2} and coref.chapter_pages(ch, 4) == {3, 4}
    assert coref.chapters({1: "no heading", 2: "none"}) == {}


# ---- a small Tarbell-like archive: one source, the run's collections, citations by page -------------------------------

ACTORS = [
    ("person-tom-scott", "Tom Scott", "46", "The persons to be won over were Tom Scott, of the Pennsylvania, and others."),
    ("person-thomas-a-scott", "Thomas A. Scott", "47", "Thomas A. Scott was then the head of the Pennsylvania road."),
    ("person-mr-clark", "Mr. Clark", "46", "Mr. Clark was to see the Lake Shore men about the rates."),
    ("person-horace-f-clark", "Horace F. Clark", "46", "Horace F. Clark was president of the Lake Shore road then."),
    ("person-mr-rockefeller", "Mr. Rockefeller", "40", "Mr. Rockefeller was a brooding, cautious, secretive man."),
    ("person-john-d-rockefeller", "John D. Rockefeller", "40", "John D. Rockefeller led the largest firm in Cleveland."),
    ("person-william-rockefeller", "William Rockefeller", "40", "William Rockefeller handled the trade in New York."),
]
BODIES = [
    ("company-standard-oil-company", "Standard Oil Company", "38", "The Standard Oil Company was organised in 1870."),
    ("company-standard-oil-company-of-cleveland", "Standard Oil Company of Cleveland", "38",
     "The Standard Oil Company of Cleveland held the refineries of the town."),
]


@pytest.fixture
def tb(tmp_path):
    root = hinit.create(tmp_path / "tb", name="tb", prefix="tb", universe=True)
    for coll, rows, schema in (("tb-actors", ACTORS, "Person"), ("tb-bodies", BODIES, "Company")):
        recs = [P(i, schema, name=n, notes=q, sources="doc-tarbell") for i, n, _p, q in rows]
        (root / "collections" / f"{coll}.json").write_text(json.dumps(recs), encoding="utf-8")
    cites = [{"record": f"tb:{i}", "source": "tb:doc-tarbell", "pdfPages": p, "quote": q} for i, _n, p, q in ACTORS + BODIES]
    f = root / ".hydra" / "sources" / "citations.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(c) + "\n" for c in cites), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    suggest._CACHE.clear()
    return root


def body(root, title):
    return next(b for b, p in suggest._ctx(root)["pages"].items() if p["title"] == title)


def merges(root, title):
    return [s for s in suggest.suggestions(root, body(root, title)) if s["kind"] == "merge"]


def test_tom_scott_merges_into_thomas_a_scott_on_the_chapters_passage(tb):
    (s,) = [s for s in merges(tb, "Tom Scott") if (s["preview"].get("evidence") or {}).get("verdict") == "same"]
    ev = s["preview"]["evidence"]
    assert s["auto"] and ev["names"] == ["Thomas A. Scott"] and ev["where"] == "chapter"
    assert ev["quotes"] == [ACTORS[0][3], ACTORS[1][3]]                       # both sentences, the short form's first
    assert s["apply"]["tool"] in ("pin_upstream", "answer")
    (c,) = [s for s in merges(tb, "Mr. Clark") if s.get("auto")]
    assert c["preview"]["evidence"]["where"] == "page" and c["preview"]["evidence"]["names"] == ["Horace F. Clark"]


def test_mr_rockefeller_beside_john_d_and_william_is_asked_not_merged(tb):
    got = merges(tb, "Mr. Rockefeller")
    assert got and not any(s.get("auto") for s in got)
    (ask,) = [s for s in got if s["rule"] == "coref"]
    assert ask["apply"] is None and {c["title"] for c in ask["preview"]["candidates"]} == {"John D. Rockefeller",
                                                                                           "William Rockefeller"}


def test_standard_oil_company_and_its_cleveland_company_stay_apart(tb):
    assert not any(s.get("auto") for s in merges(tb, "Standard Oil Company"))
    assert not any(s.get("auto") for s in merges(tb, "Standard Oil Company of Cleveland"))


# ---- the whole pass, and its count ----------------------------------------------------------------------------------------

def test_the_sweep_applies_what_a_passage_settles_asks_the_rest_and_leaves_none(tb):
    pv = links.sweep(tb, ["tb-actors", "tb-bodies"], wikidata=False)
    assert pv["preview"] and pv["counts"]["apply"] >= 2 and pv["counts"]["ask"] >= 1
    asked = []

    def ask(q):
        asked.append(q)
        out = registry.get("ask_person")(Ctx(tb, actor="agent:test", confirm=True), q)
        return out["result"]
    out = links.sweep(tb, ["tb-actors", "tb-bodies"], wikidata=False, confirm=True, ask=ask, task="tsk-1")
    assert not out["errors"], out["errors"]
    page_of = lambda rid: suggest._ctx(tb)["by_record"].get(f"tb:{rid}")
    assert page_of("person-tom-scott") == page_of("person-thomas-a-scott") is not None      # merged into the full names
    assert page_of("person-mr-clark") == page_of("person-horace-f-clark") is not None
    assert len({page_of(r) for r in ("person-mr-rockefeller", "person-john-d-rockefeller", "person-william-rockefeller",
                                     "company-standard-oil-company", "company-standard-oil-company-of-cleveland")}) == 5
    q = [q for q in asked if "Mr. Rockefeller" in q["question"]][-1]           # the fixture keeps no source: quote only
    assert "source" not in q and set(q["options"]) == {"John D. Rockefeller", "William Rockefeller", links.NONE}
    assert q["actions"]["John D. Rockefeller"]["do"] == "pin" and q["quote"] == ACTORS[4][3]
    assert out["left"] == 0 and links.left(tb, None, "tsk-1")["open"] == 0


def test_the_count_step_ticks_only_at_zero_and_cannot_be_skipped(tb):
    tid = tasks.create_task(tb, "Links", "links", confirm=True, context="general", authorized=["links_sweep"])["id"]
    tasks.checkout_task(tb, tid, holder="agent:one")
    with pytest.raises(tasks.TaskError, match="cannot be skipped"):
        tasks.step_task(tb, tid, "S3", status="skipped", reason="sampled two", holder="agent:one")
    with pytest.raises(tasks.TaskError, match="links_sweep not run"):
        tasks.step_task(tb, tid, "S3", result="sampled two", reason="enough", holder="agent:one")
    links.sweep(tb, ["tb-actors", "tb-bodies"], wikidata=False, confirm=True, task=tid,
                ask=lambda q: registry.get("ask_person")(Ctx(tb, actor="agent:test", confirm=True), q)["result"])
    ok = tasks.step_task(tb, tid, "S3", result="0 left", holder="agent:one")
    assert ok["verification"]["ok"] is True


# ---- a party that is a Place or a Position ------------------------------------------------------------------------------

RANGE_RECS = [
    P("place-israel", "Place", name="State of Israel", placeType="country", country="il"),
    P("place-atlantis", "Place", name="Atlantis", placeType="country", country="zz"),
    P("publicbody-gov-il", "PublicBody", name="Government of Israel"),
    P("gl-gov-il", "GeoLink", entity="publicbody-gov-il", location="place-israel", role="jurisdiction"),
    P("publicbody-nisc", "PublicBody", name="Naval Investigative Service Command"),
    P("position-co-nisc", "Position", name="Commanding Officer, NISC", organization="publicbody-nisc"),
    P("person-agee", "Person", name="Lewis Agee"),
    P("occ-agee", "Occupancy", holder="person-agee", post="position-co-nisc", startDate="1984-01", endDate="1986-12"),
    P("person-pollard", "Person", name="Jonathan Pollard"),
    P("ev-1", "Event", name="Meeting", date="1984-06", involved=["person-pollard", "place-israel"],
      notes="In June 1984 Pollard met representatives of the State of Israel."),
    P("ev-2", "Event", name="Briefing", date="1985-11", organizer="position-co-nisc", involved="person-pollard",
      notes="In November 1985 the Commanding Officer, NISC, briefed Pollard."),
    P("ev-3", "Event", name="Review", date="1990", organizer="position-co-nisc", involved="person-pollard",
      notes="In 1990 the Commanding Officer, NISC, reviewed the case."),
    P("rep-1", "Representation", agent="person-pollard", client="place-atlantis",
      notes="Pollard acted for Atlantis in the deal."),
]


@pytest.fixture
def rg(tmp_path):
    root = hinit.create(tmp_path / "rg", name="rg", prefix="rg", universe=True)
    (root / "collections" / "rg.json").write_text(json.dumps(RANGE_RECS), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    return root


def ranges_of(root):
    return {(f["records"][0], f["prop"]): f for f in rules.rule_check(root)["findings"] if f.get("rule") == "schema range"}


def test_the_range_error_carries_the_ends_it_could_mean(rg):
    got = ranges_of(rg)
    gov = got[("ev-1", "involved")]["suggest"]
    assert [(s["kind"], s["to"]) for s in gov] == [("government", "publicbody-gov-il")]
    held = got[("ev-2", "organizer")]["suggest"]
    assert [(s["kind"], s["to"], s["role"]) for s in held] == [("holder", "person-agee", "Commanding Officer, NISC")]
    body = got[("ev-3", "organizer")]["suggest"]                                  # 1990: nobody held it then
    assert [(s["kind"], s["to"]) for s in body] == [("organization", "publicbody-nisc")]
    new = got[("rep-1", "client")]["suggest"]
    assert new[0]["kind"] == "create" and new[0]["label"] == "Government of Atlantis"
    assert {r["schema"] for r in new[0]["create"]} == {"PublicBody", "GeoLink"}


def test_a_one_click_option_amends_and_keep_as_written_settles(rg):
    ask = lambda q: registry.get("ask_person")(Ctx(rg, actor="agent:test", confirm=True), q)["result"]
    rec = next(r for r in RANGE_RECS if r["id"] == "ev-1")
    fixed = json.loads(json.dumps(rec))
    fixed["properties"]["involved"] = ["person-pollard", "publicbody-gov-il"]
    a = ask({"question": "Who is the party?", "records": ["ev-1"], "options": ["Government of Israel", "Keep as written"],
             "actions": {"Government of Israel": {"do": "amend", "collection": "rg", "records": [fixed]},
                         "Keep as written": {"do": "keep-as-written", "record": "ev-1", "prop": "involved",
                                             "end": "place-israel", "note": "Kept as written."}}})
    out = registry.get("answer_question")(Ctx(rg, actor="person", confirm=True), {"id": a["id"], "choice": "Government of Israel"})
    assert out["result"]["did"]["changed"] == ["ev-1"], out
    held = {r["id"]: r for r in collections_io.read(collections_io.path(rg, "rg"))[0]}
    assert held["ev-1"]["properties"]["involved"] == ["person-pollard", "publicbody-gov-il"]
    b = ask({"question": "Who organised it?", "records": ["ev-3"], "options": ["Naval Investigative Service Command",
                                                                              "Keep as written"],
             "actions": {"Keep as written": {"do": "keep-as-written", "record": "ev-3", "prop": "organizer",
                                             "end": "position-co-nisc", "note": "Kept as written."}}})
    out = registry.get("answer_question")(Ctx(rg, actor="person", confirm=True), {"id": b["id"], "choice": "Keep as written"})
    assert out["result"]["did"] == {"kept": "Kept as written."} and Q.status(Q.find(rg, b["id"])) == "answered"
    assert ("ev-3", "organizer") not in ranges_of(rg) and ("ev-2", "organizer") in ranges_of(rg)
