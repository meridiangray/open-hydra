"""The cut-off review (review/cutoffs.py): open-ended posts, their candidates, the `end-` verdict, the inferred end the
universe build draws (never a stated endDate), the Review cards and routes, and the Timeline's reading of it."""
import http.client
import json
import shutil
import threading
import time
from datetime import date
from pathlib import Path

import pytest
import yaml

from hydra.archive import layout, resources
from hydra.review import cutoffs, verdicts as vd
from hydra.universe import build as ubuild
from hydra.wiki import site
from hydra.wiki.views import timelineview as T
from hydra.wiki.pages import reviewqueue as rq

TODAY = date(2026, 11, 18)
from tests.conftest import demo_id

P = "pollard-espionage-case"
ANALYST, ANALYST2, RESEARCH_ANALYST, MEMBERSHIP2 = (demo_id("demo-pollard", k) for k in (
    "employment-analyst", "employment-analyst-2", "employment-research-analyst", "membership-membership-2"))
KEY = f"end-{P}:{RESEARCH_ANALYST}"
ENDED = f"ended:{P}:{ANALYST2}"
KEY2 = f"end-{P}:{MEMBERSHIP2}"


@pytest.fixture(scope="module")
def pollard(tmp_path_factory, demos):
    dst = tmp_path_factory.mktemp("cut") / "pollard"
    shutil.copytree(demos / "demo-pollard", dst)
    ubuild.build(dst)                       # the demo's pages can be older than its canon after "Re-mint bespoke ids"
    return dst


@pytest.fixture
def fresh(pollard, tmp_path):
    """A copy with no end- decision, so each test starts open."""
    dst = tmp_path / "p"
    shutil.copytree(pollard, dst)
    f = dst / layout.VERDICTS
    doc = {k: v for k, v in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).items() if not k.startswith("end-")}
    f.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return dst


# ---- candidates --------------------------------------------------------------------------------------------

def pg(body, title, schema="Person", infobox=(), relations=()):
    return {"body": body, "schema": schema, "title": title, "infobox": list(infobox), "relations": list(relations),
            "citations": [], "scope": {"in": True}}


def box(prop, value, h=None):
    return {"prop": prop, "label": prop, "type": "date", "values": [{"value": value, "h": h, "cites": [1]}]}


def occ(rec, other, start, side="source", **kw):
    return {"edge": "Occupancy", "side": side, "other": other, "startDate": start, "rec": rec, "cites": [], "notes": [], **kw}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Ann held the Chair from 1990 and died in 2000; Ben took the Chair in 1995; Ann is in a 1992 Event."""
    pages = {
        "ann": pg("ann", "Ann", infobox=[box("deathDate", "2000-05")], relations=[occ("c:o1", "chair", "1990")]),
        "ben": pg("ben", "Ben", relations=[occ("c:o2", "chair", "1995"), occ("c:o3", "chair2", "2010", endDate="2012")]),
        "cat": pg("cat", "Cat", relations=[occ("c:o4", "chair", "2001")]),
        "chair": pg("chair", "Chair", "Position", relations=[occ("c:o1", "ann", "1990", "target"), occ("c:o2", "ben", "1995", "target"),
                                                              occ("c:o4", "cat", "2001", "target")]),
        "chair2": pg("chair2", "Other chair", "Position"),
        "ev": pg("ev", "A strike", "Event", infobox=[box("date", "1992-03"),
                                                     {"prop": "involved", "label": "involved", "type": "entity",
                                                      "values": [{"h": "ann", "value": None, "cites": [1]}, {"h": "chair", "value": None, "cites": [1]}]}]),
        "ev2": pg("ev2", "A yacht sale", "Event", infobox=[box("date", "1993-04"),
                                                          {"prop": "involved", "label": "involved", "type": "entity",
                                                           "values": [{"h": "ann", "value": None, "cites": [1]}]}]),
    }
    pages["ann"]["relations"][0]["notes"] = ["Recorded as: chair since 1990, still named in 1998"]
    monkeypatch.setattr(cutoffs, "_pages", lambda root: pages)
    return tmp_path


def test_every_kind_of_evidence_is_a_candidate_with_its_source(world):
    (x,) = [x for x in cutoffs.links(world, "2026-11-18") if x["rec"] == "c:o1"]
    got = {c["kind"]: c for c in x["cands"]}
    assert set(got) == {"death", "successor", "event", "mention"}
    assert (got["death"]["date"], got["death"]["h"], got["death"]["label"]) == ("2000-05", "ann", "Died")
    assert (got["successor"]["date"], got["successor"]["h"]) == ("1995", "ben")        # the next holder's start, in the same post
    assert (got["event"]["date"], got["event"]["h"], got["event"]["label"]) == ("1992-03", "ev", "A strike")
    assert got["mention"]["date"] == "1998"                                            # the last year the link's own text names
    assert got["death"]["choice"] == "2000-05@death:ann" and got["death"]["src"] == "Ann"
    assert [c["kind"] for c in x["cands"]] == ["death", "successor", "event", "mention"]      # strongest evidence first


def test_an_event_ends_a_post_only_when_it_involves_the_post_or_its_holders_other_posts(world):
    (x,) = [x for x in cutoffs.links(world, "2026-11-18") if x["rec"] == "c:o1"]
    assert [c["id"] for c in x["cands"] if c["kind"] == "event"] == ["ev"]            # the yacht sale names Ann alone


def test_links_honour_the_collection(world, monkeypatch):
    pages = cutoffs._pages(world)
    pages["ann"]["collection"] = ["one"]
    pages["ben"]["collection"] = ["two"]
    assert {x["b"] for x in cutoffs.links(world, "2026-11-18", collection="one")} == {"ann"}
    assert {x["b"] for x in cutoffs.links(world, "2026-11-18", collection="two")} == {"ben"}


def test_a_holder_alive_with_nothing_against_it_still_gets_a_card_that_leads_with_still_holds(world):
    (x,) = [x for x in cutoffs.links(world, "2026-11-18") if x["rec"] == "c:o4"]
    assert x["cands"] == [] and x["state"] is None
    card = next(c for c in cutoffs.cards(world) if c["key"] == "end-c:o4")
    assert card["first"] == "holds" and card["cands"] == [] and card["q"] == "Until when did “Cat” hold “Chair”?"
    dead = next(c for c in cutoffs.cards(world) if c["key"] == "end-c:o1")
    assert dead["first"] == "cands"                                                  # a holder who died: the death leads


def test_a_link_with_a_stated_end_is_not_asked(world):
    assert "c:o3" not in {x["rec"] for x in cutoffs.links(world)}


def test_candidates_never_reach_back_before_the_start_or_into_the_future(world):
    (x,) = [x for x in cutoffs.links(world, "1993-01-01") if x["rec"] == "c:o1"]
    assert {c["kind"] for c in x["cands"]} == {"event"}                              # death 2000 and the 1995 successor are yet to come


# ---- the verdict --------------------------------------------------------------------------------------------

def test_choice_strings_and_the_verdict_grammar():
    assert cutoffs.choice_value("holds") == {"state": "holds"} and cutoffs.choice_value("unknown") == {"state": "unknown"}
    assert cutoffs.choice_value("1985-11@ended:c:o9") == {"end": "1985-11", "basis": "ended:c:o9"}
    for bad in ("1985-11", "soon@death:x", "1985-11@x", ""):
        with pytest.raises(ValueError):
            cutoffs.choice_value(bad)
    assert vd.valid("end-x", {"end": "1985", "basis": "death:h"}) and vd.valid("end-x", {"state": "unknown"})
    assert not vd.valid("end-x", "confirmed") and not vd.valid("end-x", {"end": "1985"}) and not vd.valid("end-x", {"state": "ended"})
    assert vd.ends({"end-a": {"state": "holds"}, "end-b": "junk", "merge-1": "confirmed"}) == {"a": {"state": "holds"}}


def test_the_schema_names_the_end_kind():
    from hydra.archive import archivespec
    spec = yaml.safe_load((Path(archivespec.__file__).parents[1] / "template" / ".hydra" / "schema" / "archive" /
                           "verdicts.schema.yaml").read_text(encoding="utf-8"))
    assert "end" in spec["propertyNames"]["pattern"] and "^end-.+$" in spec["patternProperties"]


# ---- the build: an inferred end, never a stated one -------------------------------------------------------------

def pages_of(root):
    return {p["title"]: p for p in resources.read_jsonl(Path(root) / layout.UNIVERSE_PARSED / "pages.jsonl")}


def rel(root, rec_suffix):
    p = pages_of(root)["Jonathan Jay Pollard"]
    return next(r for r in p["relations"] if (r.get("rec") or "").endswith(rec_suffix))


def test_pollard_has_two_open_links_and_the_other_post_that_ended_is_a_candidate(fresh):
    ubuild.build(fresh)
    links = cutoffs.links(fresh, "2026-11-18")
    assert {x["key"] for x in links} == {KEY, KEY2} and all(x["state"] is None for x in links)
    assert all(["1985-11"] == [c["date"] for c in x["cands"]] and x["cands"][0]["kind"] == "ended" for x in links)


def test_an_answer_is_built_as_inferred_and_never_as_endDate(fresh):
    rq.answer(fresh, KEY, f"1985-11@{ENDED}")
    rq.answer(fresh, KEY2, "holds")
    r = rel(fresh, RESEARCH_ANALYST)
    assert r["inferred"] == {"endDate": "1985-11", "basis": ENDED}
    assert "endDate" not in r                                                       # a judgement, not a stated end
    assert rel(fresh, MEMBERSHIP2)["answered"] == "holds" and "endDate" not in rel(fresh, MEMBERSHIP2)
    given, _ = vd.load(fresh)
    assert given[KEY] == {"end": "1985-11", "basis": ENDED}
    assert given[KEY2] == {"state": "holds"}
    assert not any(c["g"] == "end" for c in rq.cards(fresh))                       # answered: no longer open
    said = {d["key"]: d["said"] for d in rq.decided(fresh) if d["g"] == "end"}
    assert said == {KEY: "Until 1985-11", KEY2: "Still holds"}
    rq.answer(fresh, KEY, "clear")                                                  # undo takes the inferred end away
    assert "inferred" not in rel(fresh, RESEARCH_ANALYST)
    assert any(c["key"] == KEY for c in rq.cards(fresh))


def test_an_answer_needs_a_real_open_link_and_a_valid_choice(fresh):
    ubuild.build(fresh)
    with pytest.raises(SystemExit):
        rq.answer(fresh, "end-pollard-espionage-case:nothing", "holds")
    with pytest.raises(SystemExit):
        rq.answer(fresh, KEY, "tomorrow")
    assert not any(k.startswith("end-") for k in vd.load(fresh)[0])


def test_lint_flags_an_end_decision_whose_record_is_gone_or_malformed(fresh):
    from hydra.build import run as build
    v = fresh / layout.VERDICTS
    v.write_text(v.read_text(encoding="utf-8").rstrip("\n") + "\nend-pollard-espionage-case:gone: {state: holds}\n"
                 f"end-{P}:{ANALYST}: {{end: soon}}\n", encoding="utf-8")
    codes = {(i["code"], i["where"]) for i in build.build_archive(fresh, write=False)["issues"]}
    assert ("verdicts.dead-pin", "end-pollard-espionage-case:gone") in codes
    assert ("verdicts.bad-value", f"end-{P}:{ANALYST}") in codes


def test_the_cards_carry_who_post_start_and_candidates(fresh):
    ubuild.build(fresh)
    c = next(c for c in rq.cards(fresh) if c["key"] == KEY)
    assert c["g"] == c["type"] == "end" and c["who"]["name"] == "Jonathan Jay Pollard"
    assert c["post"] == {"name": "Naval Ocean Surveillance Information Center", "h": c["post"]["h"], "kind": "Employment"}
    assert c["start"] == "1979-09" and c["cands"][0]["choice"].startswith("1985-11@ended:")


# ---- the Timeline reads it -------------------------------------------------------------------------------------

def test_the_timeline_draws_inferred_holds_and_unknown(fresh):
    rq.answer(fresh, KEY, f"1985-11@{ENDED}")
    rq.answer(fresh, KEY2, "holds")
    w = site.Wiki(fresh)
    pj = next(b for b in w.listed if w.title(b) == "Jonathan Jay Pollard")
    fs = {f["o"] and w.title(f["o"]): f for f in T.facts(w, {pj}, TODAY) if f["k"] in ("Employment", "Membership") and f.get("rec")}
    inf = fs["Naval Ocean Surveillance Information Center"]
    assert inf["e"] == "1985-11-30" and inf["inf"].startswith("ended:") and not inf.get("q") and not inf["open"]
    holds = fs["Task Force 168"]
    assert holds["holds"] and holds["open"] and holds["e"] == "2026-11-18" and not holds.get("q")
    rq.answer(fresh, KEY2, "unknown")
    w = site.Wiki(fresh)
    unk = next(f for f in T.facts(w, {pj}, TODAY) if f["o"] and w.title(f["o"]) == "Task Force 168")
    assert unk["q"] and unk["unk"] and not unk.get("holds")                         # still faded, with its cap
    rq.answer(fresh, KEY2, "clear")
    w = site.Wiki(fresh)
    open_ = next(f for f in T.facts(w, {pj}, TODAY) if f["o"] and w.title(f["o"]) == "Task Force 168")
    assert open_["q"] and not open_.get("unk") and open_["rec"] == KEY2[4:]


# ---- the routes --------------------------------------------------------------------------------------------------

def test_the_review_page_and_its_answer_route(fresh):
    ubuild.build(fresh)                                    # the copy's pages were baked with the demo's own end- answer
    httpd, w = site.serve(fresh, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        def call(method, path, data=None, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", port)
            c.request(method, path, json.dumps(data) if data is not None else None, {"Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            raw = r.read()
            return r.status, raw
        code, raw = call("GET", "/review")
        assert code == 200 and b"rv-data" in raw and KEY.encode() in raw
        assert {c["key"] for c in json.loads(call("GET", "/review.json")[1]) if c["g"] == "end"} == {KEY, KEY2}
        assert call("POST", "/review/answer", {"key": KEY2, "choice": "holds"})[0] == 403                  # no header
        code, raw = call("POST", "/review/answer", {"key": KEY2, "choice": "holds"}, {"X-Hydra-Review": "1"})
        out = json.loads(raw)
        assert code == 200 and out["ok"] and out["building"]                    # written now, rebuilt behind the reader
        for _ in range(600):                                                    # the page asks until the rebuild is done
            out = json.loads(call("GET", "/review/state")[1])
            if not out["building"]:
                break
            time.sleep(.1)
        assert not out["building"] and not out["errors"] and [c["key"] for c in out["cards"] if c["g"] == "end"] == [KEY]
        assert any(d["key"] == KEY2 and d["said"] == "Still holds" for d in out["done"])
        code, raw = call("POST", "/review/answer", {"key": KEY, "choice": "later"}, {"X-Hydra-Review": "1"})
        assert code == 400 and "error" in json.loads(raw)
        code, page = call("GET", "/timeline")
        assert code == 200 and b"tl-data" in page
    finally:
        httpd.shutdown()
        httpd.server_close()
