"""history: `fetch` (a branch brought home from another archive that shares the history) and the merge rules for
the question file and the citation log."""
import json
import shutil

import pytest

from hydra.archive.history import store as H, branches, merge, fetch as hfetch
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.review import questions
from hydra.sources import citations

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def write(root, name, recs):
    (root / "collections" / f"{name}.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")


def ask(text):
    return questions.make(text, options=["yes", "no"], asked="2026-11-28T10:00:00Z")


def put_questions(root, rows):
    questions.save(root, rows)


def put_citations(root, rows):
    p = root / citations.PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def cite(record, source, quote, pages="1"):
    return {"record": record, "source": source, "pages": pages, "quote": quote}


@pytest.fixture
def pair(tmp_path):
    """Two archives with one shared first snapshot: `draft` and `work` (a copy, as a run's work folder is)."""
    draft = hinit.create(tmp_path / "draft", name="d", prefix="d")
    write(draft, "case", [P("p1", "Person", name="Ann Lee")])
    H.snapshot(draft, "base")
    work = tmp_path / "work"
    shutil.copytree(draft, work)
    return draft, work


# ---------------------------------------------------------------- fetch

def test_fetch_brings_a_branch_home(pair):
    draft, work = pair
    branches.switch(work, "run/x", create=True)
    write(work, "more", [P("m1", "Person", name="Bo Grant")])
    H.snapshot(work, "step one")
    write(work, "more", [P("m1", "Person", name="Bo Grant"), P("m2", "Person", name="Cy Vale")])
    head = H.snapshot(work, "step two")
    res = hfetch.fetch(draft, work, "run/x")
    assert res["head"] == head and res["moved"] and res["snapshots"] == 2 and res["objects"] == 2
    assert H.branches(draft)["run/x"] == head
    assert [r["message"] for r in H.log(draft, "run/x")][:2] == ["step two", "step one"]
    assert H.branches(draft)["main"] == H.resolve(draft, "main")           # main did not move
    assert not (draft / "collections/more.json").exists()                 # the working files are untouched
    assert H.get(draft, H.snap(draft, head)["files"]["collections/more.json"]) == (work / "collections/more.json").read_bytes()


def test_fetch_twice_is_a_no_op(pair):
    draft, work = pair
    branches.switch(work, "run/x", create=True)
    write(work, "more", [P("m1", "Person", name="Bo Grant")])
    H.snapshot(work, "step")
    first = hfetch.fetch(draft, work, "run/x")
    again = hfetch.fetch(draft, work, "run/x")
    assert first["moved"] and not again["moved"] and again["snapshots"] == 0 and again["objects"] == 0
    assert again["head"] == first["head"]


def test_fetch_moves_a_branch_forward_but_never_overwrites(pair):
    draft, work = pair
    branches.switch(work, "run/x", create=True)
    write(work, "more", [P("m1", "Person", name="Bo Grant")])
    H.snapshot(work, "one")
    hfetch.fetch(draft, work, "run/x")
    write(work, "more", [P("m1", "Person", name="Bo Grant"), P("m2", "Person", name="Cy Vale")])
    two = H.snapshot(work, "two")
    assert hfetch.fetch(draft, work, "run/x")["head"] == two            # an ancestor: moves forward
    # the branch grows on the draft side: the work side's line is no longer an ancestor of it
    branches.switch(draft, "run/x")
    write(draft, "extra", [P("e1", "Person", name="Di Moss")])
    mine = H.snapshot(draft, "draft edit")
    branches.switch(draft, "main")
    with pytest.raises(SystemExit) as e:
        hfetch.fetch(draft, work, "run/x")
    assert "not overwritten" in str(e.value) and H.branches(draft)["run/x"] == mine


def test_fetch_refuses_a_missing_branch(pair):
    draft, work = pair
    with pytest.raises(SystemExit):
        hfetch.fetch(draft, work, "run/none")


def test_fetch_verb(pair, capsys):
    draft, work = pair
    branches.switch(work, "run/x", create=True)
    write(work, "more", [P("m1", "Person", name="Bo Grant")])
    H.snapshot(work, "step")
    assert cli(["history", str(draft), "fetch", str(work), "run/x"]) == 0
    assert cli(["history", str(draft), "log", "run/x", "-n", "1"]) == 0
    assert "step" in capsys.readouterr().out


# ---------------------------------------------------------------- merge rules

def branch_edit(draft, work_rows, main_rows, put):
    """Both sides edit one file after a base; the run's side is a branch of `draft`."""
    put(draft, [])
    H.snapshot(draft, "base file")
    branches.switch(draft, "run/x", create=True)
    put(draft, work_rows)
    H.snapshot(draft, "run side")
    branches.switch(draft, "main")
    put(draft, main_rows)
    H.snapshot(draft, "main side")
    return merge.merge(draft, "run/x")


def test_both_sides_add_questions(pair):
    draft, _ = pair
    a, b = ask("Is A one entity?"), ask("Is B one entity?")
    res = branch_edit(draft, [a], [b], put_questions)
    assert res["merged"], res
    assert [q["id"] for q in questions.load(draft)] == [b["id"], a["id"]]


def test_one_side_answers_while_the_other_adds(pair):
    draft, _ = pair
    a, b, c = ask("Q a"), ask("Q b"), ask("Q c")
    put_questions(draft, [a])
    H.snapshot(draft, "asked a")
    branches.switch(draft, "run/x", create=True)
    put_questions(draft, [a, b])                                                    # the run asks b
    H.snapshot(draft, "run asks")
    branches.switch(draft, "main")
    put_questions(draft, questions.change([a], a["id"], choice="yes", by="person", at="2026-11-28T11:00:00Z"))
    H.snapshot(draft, "person answers")
    res = merge.merge(draft, "run/x")
    assert res["merged"], res
    got = {q["id"]: q for q in questions.load(draft)}
    assert set(got) == {a["id"], b["id"]} and got[a["id"]]["answer"]["choice"] == "yes" and "answer" not in got[b["id"]]
    assert c["id"] not in got


def test_a_question_answered_two_ways_is_a_clash(pair):
    draft, _ = pair
    a = ask("Q a")
    put_questions(draft, [a])
    H.snapshot(draft, "asked")
    branches.switch(draft, "run/x", create=True)
    put_questions(draft, questions.change([a], a["id"], choice="yes", by="agent:x", at="2026-11-28T11:00:00Z"))
    H.snapshot(draft, "run answers")
    branches.switch(draft, "main")
    put_questions(draft, questions.change([a], a["id"], choice="no", by="person", at="2026-11-28T12:00:00Z"))
    H.snapshot(draft, "person answers")
    before = (draft / questions.FILE).read_bytes()
    res = merge.merge(draft, "run/x")
    assert not res["merged"] and res["conflicts"][questions.FILE] == [a["id"]]
    assert (draft / questions.FILE).read_bytes() == before
    res = merge.merge(draft, "run/x", prefer="theirs")
    assert res["merged"] and questions.load(draft)[0]["answer"]["choice"] == "yes"


def test_both_add_citations(pair):
    draft, _ = pair
    r1, r2, r3 = cite("d:p1", "d:s1", "one"), cite("d:p2", "d:s1", "two"), cite("d:p3", "d:s2", "three")
    put_citations(draft, [r1])
    H.snapshot(draft, "base cites")
    branches.switch(draft, "run/x", create=True)
    put_citations(draft, [r1, r2])
    H.snapshot(draft, "run cites")
    branches.switch(draft, "main")
    put_citations(draft, [r1, r3])
    H.snapshot(draft, "main cites")
    res = merge.merge(draft, "run/x")
    assert res["merged"], res
    assert citations.load(draft).keys() == {("d:p1", "d:s1"), ("d:p2", "d:s1"), ("d:p3", "d:s2")}
    lines = (draft / citations.PATH).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and json.loads(lines[0]) == r1


def test_a_citation_changed_two_ways_is_a_clash(pair):
    draft, _ = pair
    r1 = cite("d:p1", "d:s1", "one")
    put_citations(draft, [r1])
    H.snapshot(draft, "base cites")
    branches.switch(draft, "run/x", create=True)
    theirs = cite("d:p1", "d:s1", "one, run", pages="5")
    put_citations(draft, [r1, theirs])
    H.snapshot(draft, "run recites")
    branches.switch(draft, "main")
    ours = cite("d:p1", "d:s1", "one, wiki", pages="7")
    put_citations(draft, [r1, ours])
    H.snapshot(draft, "wiki recites")
    res = merge.merge(draft, "run/x")
    assert not res["merged"] and res["conflicts"][citations.PATH] == ["d:p1/d:s1"]
    res = merge.merge(draft, "run/x", prefer="theirs")
    assert res["merged"] and citations.load(draft)[("d:p1", "d:s1")]["pages"] == "5"
