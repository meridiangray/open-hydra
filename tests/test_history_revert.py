"""history: `revert` (take back what ranges of steps did), `delete_tag`, `compare` on a file map, and the merge rules
for hydra.yaml and the H change log."""
import json

import pytest
import yaml

from hydra.archive import layout
from hydra.archive.history import store as H, branches, merge, read
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.review import questions
from hydra.sources import citations

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def write(root, name, recs):
    (root / "collections" / f"{name}.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")


def ids(root, name):
    return [r["id"] for r in json.loads((root / "collections" / f"{name}.json").read_text(encoding="utf-8"))]


def name_of(root, name, rid):
    rec = next(r for r in json.loads((root / "collections" / f"{name}.json").read_text(encoding="utf-8")) if r["id"] == rid)
    return rec["properties"]["name"][0]


def ask(text):
    return questions.make(text, options=["yes", "no"], asked="2026-11-28T10:00:00Z")


def put_citations(root, rows):
    p = root / citations.PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    write(root, "case", [P("p1", "Person", name="Ann Lee")])
    H.snapshot(root, "base")
    return root


def step(root, msg):
    return H.snapshot(root, msg)


def test_revert_one_range_in_a_straight_line(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    questions.save(arch, [ask("who is Bo?")])
    put_citations(arch, [{"record": "p2", "source": "s", "pages": "1", "quote": "Bo"}])
    s1 = step(arch, "run")
    pre = merge.revert(arch, [(s0, s1)])
    assert pre["preview"] and not pre["reverted"] and not pre["conflicts"]
    assert pre["collections"][0]["removed"] == ["p2"] and len(pre["questions"]["removed"]) == 1
    assert len(pre["citations"]["removed"]) == 1
    assert ids(arch, "case") == ["p1", "p2"]                               # the preview wrote nothing
    assert set(pre["file_map"]) >= {"collections/case.json"} and not H.dirty(arch)
    res = merge.revert(arch, [(s0, s1)], confirm=True)
    assert res["reverted"] and res["snapshot"] == H.head(arch)[1]
    assert ids(arch, "case") == ["p1"] and not H.dirty(arch)
    assert not (arch / questions.FILE).exists()                            # it was not there before the run
    assert H.snap(arch, res["snapshot"])["parents"] == [s1]               # one snapshot on top


def test_two_ranges_around_a_foreign_step_which_stays(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    s1 = step(arch, "run one")
    write(arch, "mine", [P("m1", "Person", name="Cy Vale")])
    s2 = step(arch, "owner")
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant"),
                         P("p3", "Person", name="Di Moss")])
    s3 = step(arch, "run two")
    res = merge.revert(arch, [(s0, s1), (s2, s3)], confirm=True)
    assert res["reverted"] and not res["conflicts"]
    assert ids(arch, "case") == ["p1"] and ids(arch, "mine") == ["m1"]


def test_a_record_changed_later_is_a_conflict_and_prefer_settles_it(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Leigh"), P("p2", "Person", name="Bo Grant")])
    s1 = step(arch, "run")
    write(arch, "case", [P("p1", "Person", name="Ann Lee-Smith"), P("p2", "Person", name="Bo Grant Jr"),
                         P("p9", "Person", name="Zed Moe")])
    step(arch, "owner edit")
    pre = merge.revert(arch, [(s0, s1)])
    assert pre["conflicts"] == {"collections/case.json": ["p1", "p2"]}
    refused = merge.revert(arch, [(s0, s1)], confirm=True)
    assert not refused["reverted"] and "conflicts" in refused["reason"] and ids(arch, "case") == ["p1", "p2", "p9"]
    ours = merge.revert(arch, [(s0, s1)], prefer="ours")                    # the preview, settled: later edits stay
    assert ours["changed"] == [] and not ours["conflicts"]
    theirs = merge.revert(arch, [(s0, s1)], prefer="theirs", confirm=True)
    assert theirs["reverted"]
    assert ids(arch, "case") == ["p1", "p9"] and name_of(arch, "case", "p1") == "Ann Lee"


def test_prefer_ours_keeps_the_later_edits_and_takes_the_rest_back(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Leigh"), P("p2", "Person", name="Bo Grant"),
                         P("p3", "Person", name="Di Moss")])
    s1 = step(arch, "run")
    write(arch, "case", [P("p1", "Person", name="Ann Lee-Smith"), P("p2", "Person", name="Bo Grant"),
                         P("p3", "Person", name="Di Moss")])
    step(arch, "owner edit")
    res = merge.revert(arch, [(s0, s1)], prefer="ours", confirm=True)
    assert res["reverted"]
    assert ids(arch, "case") == ["p1"] and name_of(arch, "case", "p1") == "Ann Lee-Smith"


def test_a_decision_clash_is_reported_not_settled(arch):
    v = arch / layout.VERDICTS
    v.write_text("merge-aaa: proposed\n", encoding="utf-8")
    s0 = step(arch, "base verdicts")
    v.write_text("merge-aaa: confirmed\n", encoding="utf-8")
    s1 = step(arch, "run decides")
    v.write_text("merge-aaa: rejected\n", encoding="utf-8")
    step(arch, "owner decides")
    pre = merge.revert(arch, [(s0, s1)])
    assert pre["conflicts"] == {layout.VERDICTS: ["merge-aaa"]}
    assert not merge.revert(arch, [(s0, s1)], confirm=True)["reverted"]
    assert yaml.safe_load(v.read_text(encoding="utf-8")) == {"merge-aaa": "rejected"}
    res = merge.revert(arch, [(s0, s1)], prefer="ours", confirm=True)       # settled by the person's choice, not the safe answer
    assert not res["reverted"] and yaml.safe_load(v.read_text(encoding="utf-8")) == {"merge-aaa": "rejected"}


def test_skip_keeps_a_path(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    write(arch, "extra", [P("x1", "Person", name="Ed Fox")])
    s1 = step(arch, "run")
    res = merge.revert(arch, [(s0, s1)], skip=["collections/extra.json"], confirm=True)
    assert res["reverted"] and ids(arch, "case") == ["p1"] and ids(arch, "extra") == ["x1"]
    assert "collections/extra.json" not in res["changed"]


def test_a_published_h_stays(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    (arch / "universe").mkdir(exist_ok=True)
    row = json.dumps({"h": "H-p-abcdef", "seq": 1, "state": "published"}) + "\n"
    (arch / layout.CANON).write_text(row, encoding="utf-8")
    (arch / layout.CHANGES).write_text(json.dumps({"at": "2026-11-28T10:00:00Z", "h": "H-p-abcdef", "verb": "published"}) + "\n",
                                       encoding="utf-8")
    s1 = step(arch, "run publishes")
    res = merge.revert(arch, [(s0, s1)], confirm=True)
    assert res["reverted"] and ids(arch, "case") == ["p1"]
    assert (arch / layout.CANON).read_text(encoding="utf-8") == row and (arch / layout.CHANGES).is_file()
    assert layout.CANON not in res["changed"] and layout.CHANGES not in res["changed"]


def test_reverting_the_revert_gives_the_files_back(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    questions.save(arch, [ask("who is Bo?")])
    s1 = step(arch, "run")
    before = H.snap(arch, s1)["files"]
    r1 = merge.revert(arch, [(s0, s1)], confirm=True)["snapshot"]
    assert ids(arch, "case") == ["p1"]
    back = merge.revert(arch, [(s1, r1)], confirm=True)
    assert back["reverted"] and not back["conflicts"]
    assert H.snap(arch, back["snapshot"])["files"] == before


def test_revert_refuses_unsnapshotted_changes(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    s1 = step(arch, "run")
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant"), P("p3", "Person", name="X Y")])
    with pytest.raises(SystemExit):
        merge.revert(arch, [(s0, s1)], confirm=True)


# ---------------------------------------------------------------- merge rules

def put_manifest(root, **sections):
    p = root / layout.MANIFEST
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    for k, v in sections.items():
        doc.setdefault(k, {}).update(v)
    p.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")


def test_two_branches_adding_collections_to_hydra_yaml_merge(arch):
    step(arch, "base")
    branches.switch(arch, "run/x", create=True)
    put_manifest(arch, collections={"alpha": {"title": "Alpha"}}, collection_groups={"g1": {"title": "G", "collections": ["alpha"]}})
    step(arch, "run adds alpha")
    branches.switch(arch, "main")
    put_manifest(arch, collections={"beta": {"title": "Beta"}})
    step(arch, "owner adds beta")
    res = merge.merge(arch, "run/x")
    assert res["merged"] and not res["settled"]
    doc = yaml.safe_load((arch / layout.MANIFEST).read_text(encoding="utf-8"))
    assert doc["collections"]["alpha"] == {"title": "Alpha"} and doc["collections"]["beta"] == {"title": "Beta"}
    assert doc["collection_groups"]["g1"]["collections"] == ["alpha"]


def test_hydra_yaml_one_collection_changed_on_both_sides_is_a_conflict(arch):
    put_manifest(arch, collections={"alpha": {"title": "Alpha"}})
    step(arch, "base")
    branches.switch(arch, "run/x", create=True)
    put_manifest(arch, collections={"alpha": {"title": "A1"}})
    step(arch, "run")
    branches.switch(arch, "main")
    put_manifest(arch, collections={"alpha": {"title": "A2"}})
    step(arch, "owner")
    res = merge.merge(arch, "run/x")
    assert not res["merged"] and res["conflicts"][layout.MANIFEST] == ["collections.alpha"]
    assert merge.merge(arch, "run/x", prefer="theirs")["merged"]
    assert yaml.safe_load((arch / layout.MANIFEST).read_text(encoding="utf-8"))["collections"]["alpha"] == {"title": "A1"}


def test_changes_jsonl_rows_only_grow(arch):
    (arch / "universe").mkdir(exist_ok=True)
    row = lambda at, h: json.dumps({"at": at, "h": h, "verb": "seeded"}) + "\n"
    log = arch / layout.CHANGES
    log.write_text(row("2026-11-28T09:00:00Z", "H-p-000001"), encoding="utf-8")
    step(arch, "base")
    branches.switch(arch, "run/x", create=True)
    log.write_text(log.read_text(encoding="utf-8") + row("2026-11-28T11:00:00Z", "H-p-000003"), encoding="utf-8")
    step(arch, "run row")
    branches.switch(arch, "main")
    log.write_text(log.read_text(encoding="utf-8") + row("2026-11-28T10:00:00Z", "H-p-000002"), encoding="utf-8")
    step(arch, "owner row")
    res = merge.merge(arch, "run/x")
    assert res["merged"] and layout.CHANGES not in res["settled"]
    rows = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
    assert [r["h"] for r in rows] == ["H-p-000001", "H-p-000002", "H-p-000003"]


# ---------------------------------------------------------------- tags, compare

def test_delete_tag(arch):
    sid = branches.tag(arch, "run/x/start")
    branches.tag(arch, "run/x/end")
    assert branches.delete_tag(arch, "run/x/start") == sid
    assert list(H.tags(arch)) == ["run/x/end"]
    branches.delete_tag(arch, "run/x/end")
    assert H.tags(arch) == {} and not (H._h(arch) / "refs" / "tags" / "run").exists()
    with pytest.raises(SystemExit):
        branches.delete_tag(arch, "run/x/end")
    assert H.snap(arch, sid)                                              # the snapshot stays
    branches.tag(arch, "t1")
    assert cli(["history", str(arch), "tag", "-d", "t1"]) == 0 and H.tags(arch) == {}


def test_compare_takes_a_file_map(arch):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    s1 = step(arch, "run")
    pre = merge.revert(arch, [(s0, s1)])
    res = read.compare(arch, s1, pre["file_map"])
    assert res["entities"]["removed"] == ["Bo Grant"]
    assert read._kind(layout.MANIFEST) == "manifest" and read._kind(layout.CHANGES) == "changes"


def test_cli_revert_previews_then_writes(arch, capsys):
    s0 = H.head(arch)[1]
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    s1 = step(arch, "run")
    assert cli(["history", str(arch), "revert", s0, s1]) == 0
    assert "preview only" in capsys.readouterr().out and ids(arch, "case") == ["p1", "p2"]
    assert cli(["history", str(arch), "revert", s0, s1, "--confirm"]) == 0
    assert ids(arch, "case") == ["p1"]
