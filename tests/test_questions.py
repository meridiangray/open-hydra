"""A question an agent asks the person (lag-check LC3): kept in .hydra/review/questions.yaml (review/questions.py), asked
and answered through the `ask_person` and `answer_question` operations (api/questions.py), and shown on Review as a card
beside the build's own (reviewqueue.question_cards, assets/review.js)."""
import http.client
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from hydra.api import ApiError, Ctx, registry
from hydra.api import questions as qapi  # noqa: F401  (registers the operations)
from hydra.api.records import ingest
from hydra.archive.history import store as history
from hydra.build import run as build
from hydra.cli import init as hinit
from hydra.review import questions as Q
from hydra.schema import loader as hschema
from hydra.universe import build as ubuild
from hydra.wiki import site
from hydra.wiki.pages import reviewqueue as rq

REVIEW_JS = Path(__file__).resolve().parents[1] / "src" / "hydra" / "wiki" / "assets" / "review.js"
SENT = "Jonathan Pollard's short but intensive espionage career on behalf of Israel lasted from June 1984 until his arrest."


def P(i, schema, **props):
    return {"id": i, "schema": schema, "properties": {k: v if isinstance(v, list) else [v] for k, v in props.items()}}


def clock():
    return datetime(2026, 11, 24, 9, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="cs")
    hschema.load(root=root)
    out = ingest(root, [P("person-pollard", "Person", name="Jonathan Jay Pollard"),
                        P("publicbody-israel", "PublicBody", name="State of Israel"),
                        P("p20-t5", "Representation", agent="person-pollard", client="publicbody-israel", notes=SENT)],
                 {"text": SENT, "title": "A damage assessment"}, "actors")
    assert out["saved"], out
    build.build_archive(root)
    ubuild.build(root)
    history.snapshot(root, "start", force=True)
    return root


@pytest.fixture
def src(arch):
    from hydra.api import sources as hs
    return hs.source_entries(arch)[0]["id"]


def agent(root, **kw):
    return Ctx(root, actor="agent:claude-code", run="smoke-run", task="tsk-2tm6rpa6hj", clock=clock, **kw)


ASK = {"question": "Representation.client takes a LegalEntity, but 'State of Israel' is a Place.",
       "records": ["p20-t5"], "quote": SENT, "page": 20,
       "suggestion": "Use a LegalEntity for `client`, or change the record's schema.", "kind": "schema range"}


# ---- storage ----------------------------------------------------------------------------------------------------------

def test_a_question_is_kept_once_and_its_answer_with_it():
    q = Q.make("Are these one entity?", ["b", "a"], "A and  B.", "src-1", 3, ["One", "Two", "One"],
               asked_by={"actor": "agent:x", "task": None}, asked="2026-11-24T09:00:00Z")
    assert q["id"] == Q.key("Are  these one entity?", ["a", "b"], "A and B.") and re.fullmatch(r"ask-[0-9a-f]{12}", q["id"])
    assert q["options"] == ["One", "Two"] and q["asked_by"] == {"actor": "agent:x"} and q["quote"] == "A and B."
    rows = Q.add(Q.add([], q), dict(q))
    assert len(rows) == 1 and Q.status(rows[0]) == "open"
    done = Q.change(rows, q["id"], choice="One", text="the same  man", at="t")
    assert done[0]["answer"] == {"choice": "One", "text": "the same man", "by": "person", "at": "t"}
    assert Q.status(done[0]) == "answered" and Q.said(done[0]) == "One — the same man" and "answer" not in rows[0]
    with pytest.raises(ValueError, match="already answered"):
        Q.change(done, q["id"], dismiss=True)
    with pytest.raises(ValueError, match="not one of"):
        Q.change(rows, q["id"], choice="Three")
    with pytest.raises(ValueError, match="no question"):
        Q.change(rows, "ask-000000000000", text="x")
    again = Q.change(Q.change(done, q["id"], reopen=True), q["id"], dismiss=True)
    assert Q.status(again[0]) == "dismissed" and Q.said(again[0]) == "Dismissed"


# ---- the operations ---------------------------------------------------------------------------------------------------

def test_ask_person_previews_then_writes_one_step(arch, src):
    op = registry.get("ask_person")
    before = len(history.log(arch))
    pv = op(agent(arch), {**ASK, "source": src})
    assert pv["preview"] is True and pv["would"]["ask"]["records"] == ["p20-t5"] and not Q.path(arch).exists()
    out = op(agent(arch, confirm=True), {**ASK, "source": src})
    assert out["applied"] and out["result"]["asked"] and out["result"]["status"] == "open"
    assert out["changed"] == [".hydra/review/questions.yaml"] and len(history.log(arch)) == before + 1
    assert "run smoke-run, task tsk-2tm6rpa6hj" in history.log(arch)[0]["message"]
    (q,) = Q.load(arch)
    assert q["asked_by"] == {"actor": "agent:claude-code", "task": "tsk-2tm6rpa6hj", "run": "smoke-run"}
    assert q["to"] == "person"
    assert q["asked"] == "2026-11-24T09:00:00Z" and q["source"] == src and q["page"] == 20
    assert yaml.safe_load(Q.path(arch).read_text(encoding="utf-8"))["questions"][0]["id"] == q["id"]
    twice = op(agent(arch, confirm=True), {**ASK, "source": src})                      # the same question: one card
    assert twice["result"] == {"id": q["id"], "status": "open", "asked": False} and twice["step"] is None
    assert len(Q.load(arch)) == 1


def test_ask_person_refuses_what_it_cannot_point_at(arch, src):
    op = registry.get("ask_person")
    for args, why in (({**ASK, "records": ["p99-t1"]}, "no record p99-t1"), ({**ASK, "source": "doc-nope"}, "no source"),
                      ({**ASK}, "a page needs its source"), ({**ASK, "source": src, "options": ["x" * 201]}, "short answer")):
        with pytest.raises(ApiError) as e:
            op(agent(arch, confirm=True), args)
        assert e.value.code == "invalid" and why in e.value.message, (args, e.value.message)
    with pytest.raises(ApiError):
        op(agent(arch), {**ASK, "confirm": "true"})                                     # a strict bool, as every write
    assert not Q.path(arch).exists()


def test_answer_question_keeps_the_answer_with_the_question(arch, src):
    qid = registry.get("ask_person")(agent(arch, confirm=True), {**ASK, "source": src, "options": ["Keep", "Change"]})["result"]["id"]
    op = registry.get("answer_question")
    person = Ctx(arch, actor="person", clock=clock)
    assert op(person, {"id": qid, "choice": "Change"})["preview"] is True and Q.status(Q.find(arch, qid)) == "open"
    out = op(person.replace(confirm=True), {"id": qid, "choice": "Change", "text": "the client is the Israeli government"})
    assert out["result"] == {"id": qid, "status": "answered", "said": "Change — the client is the Israeli government"}
    assert Q.find(arch, qid)["answer"]["by"] == "person" and Q.open_(arch) == []
    with pytest.raises(ApiError) as e:
        op(person.replace(confirm=True), {"id": qid, "action": "dismiss"})
    assert e.value.code == "invalid"
    with pytest.raises(ApiError) as e:
        op(person.replace(confirm=True), {"id": "ask-000000000000", "text": "x"})
    assert e.value.code == "not_found"


# ---- the card ---------------------------------------------------------------------------------------------------------

def test_an_open_question_is_a_card_and_an_answer_moves_it_to_decided(arch, src):
    registry.get("ask_person")(agent(arch, confirm=True), {**ASK, "source": src, "records": ["p20-t5", "publicbody-israel"]})
    (c,) = [c for c in rq.cards(arch) if c["g"] == "questions"]
    assert c["type"] == "ask" and c["key"].startswith("ask-") and c["q"] == ASK["question"] and c["why"] == ASK["suggestion"]
    assert c["quote"] == SENT and c["page"] == 20 and c["src"] == "A damage assessment" and c["opts"] == []
    rel, place = c["recs"]
    assert rel["id"] == "p20-t5" and rel["schema"] == "Representation" and rel["h"] is None
    assert "Jonathan Jay Pollard" in rel["name"] and "State of Israel" in rel["name"]
    assert place["name"] == "State of Israel" and place["h"] and c["ent"] == {"body": place["h"]}
    assert rq.answer(arch, c["key"], "text:Israel acts through its government") == "Israel acts through its government"
    assert not [c for c in rq.cards(arch) if c["g"] == "questions"]
    (d,) = [d for d in rq.decided(arch) if d["g"] == "questions"]
    assert d["key"] == c["key"] and d["said"] == "Israel acts through its government"
    rq.answer(arch, c["key"], "clear")                                                 # Undo opens it again
    assert [x["key"] for x in rq.cards(arch) if x["g"] == "questions"] == [c["key"]]
    rq.answer(arch, c["key"], "dismiss")
    assert [d["said"] for d in rq.decided(arch) if d["g"] == "questions"] == ["Dismissed"]
    with pytest.raises(ValueError):
        rq.answer(arch, c["key"], "7")


def test_the_review_page_draws_the_card_and_takes_its_answer(arch, src):
    qid = registry.get("ask_person")(agent(arch, confirm=True), {**ASK, "source": src, "options": ["Keep", "Change"]})["result"]["id"]
    httpd, _w = site.serve(arch, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        def call(method, path, data=None, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
            c.request(method, path, json.dumps(data) if data is not None else None, {"Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            return r.status, r.read()
        code, raw = call("GET", "/review")
        data = json.loads(re.search(rb"id=rv-data>(.*?)</script>", raw, re.S).group(1))
        (card,) = [c for c in data["cards"] if c["g"] == "questions"]
        assert code == 200 and card["key"] == qid and card["opts"] == ["Keep", "Change"]
        code, raw = call("POST", "/review/answer", {"key": qid, "choice": "2"}, {"X-Hydra-Review": "1"})
        out = json.loads(raw)
        assert code == 200 and out["ok"] and out["said"] == "Change"
        out = json.loads(call("GET", "/review/state")[1])                                 # the queue, once the page asks
        assert not out["building"] and not [c for c in out["cards"] if c["g"] == "questions"]
        assert any(d["key"] == qid and d["said"] == "Change" for d in out["done"])
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert Q.find(arch, qid)["answer"] == {"choice": "Change", "by": "person", "at": Q.find(arch, qid)["answer"]["at"]}


def test_review_js_draws_a_question_card():
    js = REVIEW_JS.read_text(encoding="utf-8")
    assert '{id: "questions", label: "Questions"}' in js                                 # one word in the menu
    assert "function askBody(c)" in js and 'c.type === "ask"' in js and 'b("dismiss", "Dismiss", "no")' in js
    assert '"text:" + v' in js and "rv-quote" in js
