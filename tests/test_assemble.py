"""The old Links flow split in two (hydra-docs plans/assemble.md): the Wikidata pass (enrich/links.py, Match only) and
Assemble (structure/assemble.py: what a source settles across pages, open ends, the graph's shape, the rules), the
`links` name kept for old tasks, and Consolidate refusing until rekey exists. Wikidata is faked: no network."""
import json
import socket

import pytest

from hand_workflows import install

from hydra.agents import tasks, workflows
from hydra.api import Ctx, registry
from hydra.api import questions as qapi  # noqa: F401  (registers the operations)
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.enrich import links, suggest
from hydra.structure import assemble as asm

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}

ACTORS = [
    ("person-tom-scott", "Tom Scott", "46", "The persons to be won over were Tom Scott, of the Pennsylvania, and others."),
    ("person-thomas-a-scott", "Thomas A. Scott", "47", "Thomas A. Scott was then the head of the Pennsylvania road."),
    ("person-mr-rockefeller", "Mr. Rockefeller", "40", "Mr. Rockefeller was a brooding, cautious, secretive man."),
    ("person-john-d-rockefeller", "John D. Rockefeller", "40", "John D. Rockefeller led the largest firm in Cleveland."),
    ("person-william-rockefeller", "William Rockefeller", "40", "William Rockefeller handled the trade in New York."),
]
BODIES = [
    ("company-standard-oil-company", "Standard Oil Company", "38", "The Standard Oil Company was organised in 1870."),
    ("company-lone-refinery", "Lone Refinery Company", "52", "The Lone Refinery Company kept to itself on the creek."),
]
TIES = [
    P("mem-jdr-soc", "Membership", member="person-john-d-rockefeller", organization="company-standard-oil-company",
      notes="John D. Rockefeller led the largest firm in Cleveland.", sources="doc-tarbell"),
    P("mem-rogers-soc", "Membership", member="Henry H. Rogers", organization="company-standard-oil-company",
      notes="Henry H. Rogers sat with the Standard men.", sources="doc-tarbell"),
]
COLLS = ["tb-actors", "tb-bodies", "tb-ties"]
HITS = {"John D. Rockefeller": [{"qid": "Q115", "label": "John D. Rockefeller", "description": "American businessman (1839-1937)"}],
        "Thomas A. Scott": [{"qid": "Q7", "label": "Thomas A. Scott", "description": "American railroad executive"}]}


@pytest.fixture
def tb(tmp_path, monkeypatch):
    monkeypatch.setattr(suggest, "places_for", lambda root, text, countries: [])
    monkeypatch.setitem(suggest.SOURCES, "wikidata.search",
                        lambda page, req: {"query": page["title"], "hits": HITS.get(page["title"], [])})
    real = socket.socket.connect

    def refuse(self, addr, *a, **k):
        if isinstance(addr, tuple) and str(addr[0]) not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network used: {addr}")
        return real(self, addr, *a, **k)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    root = hinit.create(tmp_path / "tb", name="tb", prefix="tb", universe=True)
    for coll, rows, schema in (("tb-actors", ACTORS, "Person"), ("tb-bodies", BODIES, "Company")):
        recs = [P(i, schema, name=n, notes=q, sources="doc-tarbell") for i, n, _p, q in rows]
        (root / "collections" / f"{coll}.json").write_text(json.dumps(recs), encoding="utf-8")
    (root / "collections" / "tb-ties.json").write_text(json.dumps(TIES), encoding="utf-8")
    cites = [{"record": f"tb:{i}", "source": "tb:doc-tarbell", "pdfPages": p, "quote": q} for i, _n, p, q in ACTORS + BODIES]
    f = root / ".hydra" / "sources" / "citations.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(c) + "\n" for c in cites), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    suggest._CACHE.clear()
    return root


def ask_for(root, asked=None):
    def ask(q):
        if asked is not None:
            asked.append(q)
        return registry.get("ask_person")(Ctx(root, actor="agent:test", confirm=True), q)["result"]
    return ask


def page_of(root, rid):
    return suggest._ctx(root)["by_record"].get(f"tb:{rid}")


# ---- Wikidata only --------------------------------------------------------------------------------------------------------

def test_the_wikidata_pass_matches_only_and_merges_nothing(tb):
    pv = links.sweep(tb, COLLS, kinds=links.WIKIDATA)
    assert pv["preview"] and pv["total"] == 0 and pv["kinds"] == ["match"]
    assert {"John D. Rockefeller", "Thomas A. Scott"} <= set(pv["to_match_names"])
    asked = []
    out = links.sweep(tb, COLLS, kinds=links.WIKIDATA, confirm=True, ask=ask_for(tb, asked), task="tsk-w")
    assert not out["errors"] and not out["applied"] and out["asked"]
    assert all(q["kind"] == "wikidata" for q in asked)
    assert page_of(tb, "person-tom-scott") != page_of(tb, "person-thomas-a-scott")          # no merge in this pass
    lt = links.left(tb, None, "tsk-w")
    assert lt["open"] == 0 and lt["kinds"] == ["match"]


def test_two_passes_in_one_task_add_up(tb):
    links.sweep(tb, COLLS, kinds=links.WIKIDATA, confirm=True, ask=ask_for(tb), task="tsk-2")
    links.sweep(tb, COLLS, kinds=links.ASSEMBLE, wikidata=False, confirm=True, ask=ask_for(tb), task="tsk-2")
    lt = links.left(tb, None, "tsk-2")
    assert lt["kinds"] == list(links.KINDS) and lt["open"] == 0


# ---- the old name ---------------------------------------------------------------------------------------------------------

def test_links_is_the_wikidata_workflow_for_old_tasks(tb):
    assert workflows.load_workflow("links")["name"] == "wikidata"
    assert "links" not in {w["name"] for w in workflows.list_workflows()}
    assert {"wikidata", "assemble"} <= {w["name"] for w in workflows.list_workflows()}
    tid = tasks.create_task(tb, "Links: old", "links", confirm=True, context="general", authorized=["links_sweep"])["id"]
    f = tasks.task_path(tb, tid)
    f.write_text(f.read_text(encoding="utf-8").replace("workflow: wikidata", "workflow: links")
                 .replace("- wikidata", "- links"), encoding="utf-8")          # as an old task file names it
    t = tasks.get_task(tb, tid)
    assert t["workflow"] == "links" and tasks._spec(tb, tasks._read(tb, tid)[1], "S3")["verify"] == "links_left"
    tasks.checkout_task(tb, tid, holder="agent:one")
    links.sweep(tb, COLLS, wikidata=False, confirm=True, task=tid, ask=ask_for(tb))      # the old pass: every kind
    assert tasks.step_task(tb, tid, "S3", result="0 left", holder="agent:one")["verification"]["ok"] is True


# ---- Assemble -------------------------------------------------------------------------------------------------------------

def test_assemble_previews_merges_open_ends_and_shape(tb):
    out = asm.run(tb, COLLS)
    assert out["preview"] and not (tb / links.LEDGER).exists()
    rows = {r["title"]: r["action"] for r in out["merges"]["rows"]}
    assert rows.get("Tom Scott") == "apply" and rows.get("Mr. Rockefeller") == "ask"
    assert not any(r["rule"] == links.MATCH for r in out["merges"]["rows"])
    (end,) = [e for e in out["open_ends"] if e["name"] == "Henry H. Rogers"]
    assert end["field"] == "Membership.member" and end["record"] == "mem-rogers-soc" and end["candidates"] == 0
    untied = {u["title"] for u in out["shape"]["untied"]}
    assert "Lone Refinery Company" in untied and not {"John D. Rockefeller", "Standard Oil Company"} & untied
    said = " ".join(out["said"])
    assert "Henry H. Rogers" in said and "Lone Refinery Company" in said and "Mr. Rockefeller" in out["said"][0]


def test_assemble_applies_what_the_source_settles_and_asks_two_candidates(tb):
    asked = []
    out = asm.run(tb, COLLS, confirm=True, ask=ask_for(tb, asked), task="tsk-a")
    assert not out["merges"]["errors"], out["merges"]["errors"]
    assert page_of(tb, "person-tom-scott") == page_of(tb, "person-thomas-a-scott") is not None   # across pages 46 / 47
    assert len({page_of(tb, r) for r in ("person-mr-rockefeller", "person-john-d-rockefeller",
                                         "person-william-rockefeller")}) == 3
    q = next(q for q in asked if "Mr. Rockefeller" in q["question"])
    assert set(q["options"]) == {"John D. Rockefeller", "William Rockefeller", links.NONE}
    assert out["merges"]["left"] == 0 and links.left(tb, None, "tsk-a")["kinds"] == list(links.ASSEMBLE)
    assert out["said"][0].startswith("Merges and links: ") and "applied (Tom Scott" in out["said"][0]
    assert out["counted"]["open_ends"] == 1 and out["counted"]["untied"] >= 1


def test_consolidate_is_not_run_from_the_name_pass(tb):
    with pytest.raises(asm.AssembleError, match="folds merges a reader settled"):
        asm.run(tb, COLLS, confirm=True, consolidate=True, ask=ask_for(tb))
    assert not (tb / links.LEDGER).exists()                                        # nothing ran
    with pytest.raises(asm.AssembleError, match="no collection"):
        asm.run(tb, ["nope"])


# ---- Timeline and Finance: their count steps -------------------------------------------------------------------------------

MONEY = [
    P("ev-meet", "Event", name="Meeting at the hotel", date="1873", involved="person-john-d-rockefeller",
      notes="The men met at the hotel in 1872."),
    P("ev-plan", "Event", name="The plan", notes="The plan was laid before the railroads."),
    P("pay-rebate", "Payment", payer="company-standard-oil-company", beneficiary="person-tom-scott", amount="5000",
      currency="USD", date="1872", notes="In 1872 the company paid $4,000 in rebates."),
    P("pay-road", "Payment", payer="company-standard-oil-company", beneficiary="person-tom-scott", amount="2000",
      date="1872", notes="In 1872 the company paid 2000 to the road."),
]


@pytest.fixture
def money(tb):
    install(tb)
    (tb / "collections" / "tb-money.json").write_text(json.dumps(MONEY), encoding="utf-8")
    assert cli(["build", str(tb)]) == 0
    assert cli(["universe", str(tb), "build"]) == 0
    return tb


def test_the_dates_and_amounts_checks_count_findings_and_list_gaps(money):
    from hydra.structure import runcheck
    d = runcheck.check(money, ["tb-money"], "dates")
    assert [f["records"] for f in d["left"]] == [["ev-meet"]] and "1873" in d["left"][0]["what"]
    assert {x["record"] for x in d["listed"]} == {"ev-plan"}                        # undated: listed, not counted
    a = runcheck.check(money, ["tb-money"], "amounts")
    assert [f["records"] for f in a["left"]] == [["pay-rebate"]]
    assert [x["record"] for x in a["listed"]] == ["pay-road"] and "no currency" in a["listed"][0]["why"]
    with pytest.raises(runcheck.RunCheckError):
        runcheck.check(money, ["tb-money"], "weather")


def test_the_dates_count_step_ticks_once_each_finding_is_asked(money):
    from hydra.structure import runcheck
    tid = tasks.create_task(money, "Timeline", "timeline", confirm=True, context="general", views=[])["id"]
    tasks.checkout_task(money, tid, holder="agent:one")
    with pytest.raises(tasks.TaskError, match="cannot be skipped"):
        tasks.step_task(money, tid, "D6", status="skipped", reason="later", holder="agent:one")
    with pytest.raises(tasks.TaskError, match="not confirmed"):
        tasks.step_task(money, tid, "D6", result="1 left", holder="agent:one")
    runcheck.keep(money, tid, "dates", ["tb-money"])
    with pytest.raises(tasks.TaskError, match="dates findings left"):
        tasks.step_task(money, tid, "D6", result="1 left", holder="agent:one")
    ask_for(money)({"question": "Did the men meet in 1872 or 1873?", "records": ["ev-meet"],
                    "quote": "The men met at the hotel in 1872.", "kind": "dates"})
    assert tasks.step_task(money, tid, "D6", result="0 left", holder="agent:one")["verification"]["ok"] is True
    assert links.left(money, None, tid)["swept"] is False                           # its own entry, apart from a sweep's


def test_a_source_note_is_kept_and_extended_never_dropped(tmp_path):
    from hydra.archive import layout
    from hydra.records import sourcenote
    root = tmp_path / "arch"
    root.mkdir()
    one = '## Who is who\n- **John D. Rockefeller** (c-1): founder. Short forms: "Mr. Rockefeller" (p. 12).\n## Pages covered\n1-20'
    p = sourcenote.write(root, "doc-abc", one, "tsk-1")
    assert p["entities"] == 1 and not p["extends"]
    f = root / layout.NOTES_DIR / "doc-abc.md"
    assert f.read_text(encoding="utf-8").startswith("<!-- source doc-abc; task tsk-1; saved ")
    assert sourcenote.read(root, "doc-abc").count("Rockefeller") >= 2
    with pytest.raises(sourcenote.Refused, match="Rockefeller"):                       # a rewrite that loses an earlier line
        sourcenote.plan(root, "doc-abc", "## Who is who\n- **William Rockefeller** (c-2): brother.")
    two = one + "\n- **William Rockefeller** (c-2): brother."
    p = sourcenote.write(root, "doc-abc", two, "tsk-2")
    assert p["extends"] and p["entities"] == 2 and "tsk-2" in f.read_text(encoding="utf-8").splitlines()[0]
    with pytest.raises(sourcenote.Refused):
        sourcenote.path(root, "../x")
    with pytest.raises(sourcenote.Refused):
        sourcenote.plan(root, "doc-abc", "  ")


# ---- the fold (plans/assemble.md §4) --------------------------------------------------------------------------------------

def test_fold_writes_one_record_per_entity_and_repoints_the_ties():
    recs = {"thomas": P("thomas", "Person", name="Thomas A. Scott", notes="Thomas A. Scott was then the head.", sources="doc-a"),
            "tom": P("tom", "Person", name="Tom Scott", notes="Tom Scott met the refiners.", sources="doc-b"),
            "prr": P("prr", "Company", name="Pennsylvania Railroad"),
            "emp": P("emp", "Employment", employee="tom", employer="prr", notes="Tom Scott ran the road."),
            "assoc": P("assoc", "Associate", person="tom", associate="thomas", notes="Tom Scott and Thomas A. Scott.")}
    got = asm.fold(recs, [("thomas", "tom")])
    t = got["changed"]["thomas"]
    assert t["properties"]["alias"] == ["Tom Scott"] and t["referents"] == ["tom"]
    assert t["properties"]["notes"] == ["Thomas A. Scott was then the head.", "Tom Scott met the refiners."]
    assert t["properties"]["sources"] == ["doc-a", "doc-b"]
    assert got["changed"]["emp"]["properties"]["employee"] == ["thomas"]
    assert set(got["removed"]) == {"assoc", "tom"} and got["self_ties"] == ["assoc"]      # a tie of one entity to itself goes
    assert not got["refused"]


def test_fold_refuses_a_stranger_itself_a_kind_it_cannot_hold_and_a_stated_clash():
    recs = {"a": P("a", "Person", name="William Rockefeller", birthDate="1841"),
            "b": P("b", "Person", name="William Rockefeller", birthDate="1810"),
            "c": P("c", "Company", name="Rockefeller and Andrews")}
    got = asm.fold(recs, [("a", "b"), ("a", "a"), ("a", "c"), ("a", "zz")])
    why = [r["why"] for r in got["refused"]]
    assert "different birthDate" in why[0] and "one record already" in why[1] and "cannot hold" in why[2] and "no record" in why[3]
    assert not got["changed"] and not got["removed"]
