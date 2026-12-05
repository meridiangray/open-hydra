"""The clusters layer (hydra/clusters/layer.py): the file, the checks on a write, a person's entry kept, re-pointing, derived pages."""
import json

import pytest

from hydra.api import mint
from hydra.archive import layout
from hydra.clusters import layer

A, B, C = "clu-aaaaaaaaaa", "clu-bbbbbbbbbb", "clu-cccccccccc"


def test_a_missing_file_is_empty_and_an_entry_round_trips_without_collection_tags(tmp_path):
    assert layer.read(tmp_path) == {} and layer.get(tmp_path, A) is None
    assert layer.put(tmp_path, A, "  Paris   meetings ", ["draft:per-1", "evt-2", "per-1"], "agent", run="r1", anchor="draft:evt-2") == "set"
    assert layer.get(tmp_path, A) == {"label": "Paris meetings", "members": ["per-1", "evt-2"], "anchor": "evt-2", "basis": "free",
                                      "by": "agent", "run": "r1"}
    assert (tmp_path / layout.CLUSTERS).is_file()


def test_a_bad_id_author_basis_label_members_or_anchor_is_refused_and_nothing_is_written(tmp_path):
    for bad in ({"cid": "per-aaaaaaaaaa"}, {"by": "robot"}, {"basis": "phase"}, {"label": " "}, {"members": []}, {"anchor": "evt-9"}):
        kw = {"cid": A, "label": "x", "members": ["per-1"], "by": "agent", **bad}
        with pytest.raises(ValueError):
            layer.put(tmp_path, kw["cid"], kw["label"], kw["members"], kw["by"], basis=kw.get("basis", "free"), anchor=kw.get("anchor", ""))
    with pytest.raises(ValueError):
        layer.set_many(tmp_path, {A: {"label": "ok", "members": ["per-1"]}, B: {"label": "", "members": ["per-1"]}}, "agent")
    assert layer.read(tmp_path) == {}


def test_a_persons_entry_is_never_replaced_by_an_agents(tmp_path):
    layer.put(tmp_path, A, "First", ["per-1"], "agent", "r1")
    assert layer.put(tmp_path, A, "Mine", ["per-1", "per-2"], "person") == "set"
    assert layer.put(tmp_path, A, "Again", ["per-3"], "agent", "r2") == "kept"
    assert layer.get(tmp_path, A)["label"] == "Mine" and layer.get(tmp_path, A)["by"] == "person"
    assert layer.set_many(tmp_path, {A: {"label": "x", "members": ["per-1"]}, B: {"label": "y", "members": ["per-1"]}}, "agent", "r3") == {"set": 1, "kept": 1}


def test_drop_removes_the_named_clusters_in_one_write(tmp_path):
    layer.set_many(tmp_path, {A: {"label": "a", "members": ["per-1"]}, B: {"label": "b", "members": ["per-1"]}}, "agent")
    assert layer.drop(tmp_path, [A, "clu-zzzzzzzzzz"]) == 1 and set(layer.read(tmp_path)) == {B} and layer.drop(tmp_path, []) == 0


def test_repoint_follows_the_merge_map_and_marks_a_missing_member_stale_never_dropping_it(tmp_path):
    layer.set_many(tmp_path, {A: {"label": "a", "members": ["per-1", "org-2", "org-3"], "anchor": "org-3"},
                              B: {"label": "b", "members": ["per-1", "evt-4"]}}, "agent")
    got = layer.repoint(tmp_path, known={"per-1", "org-2", "evt-4"}, merged={"org-3": "draft:org-2"})
    doc = layer.read(tmp_path)
    assert got == {"repointed": 1, "stale": 0}
    assert doc[A]["members"] == ["per-1", "org-2"] and doc[A]["anchor"] == "org-2" and "stale" not in doc[A]
    got = layer.repoint(tmp_path, known={"per-1", "org-2"})
    assert got == {"repointed": 1, "stale": 1}
    assert layer.read(tmp_path)[B]["members"] == ["per-1", "evt-4"] and layer.read(tmp_path)[B]["stale"] == ["evt-4"]
    assert layer.repoint(tmp_path, known={"per-1", "org-2", "evt-4"}) == {"repointed": 1, "stale": 0}       # it is back
    assert "stale" not in layer.read(tmp_path)[B]


def test_pages_are_derived_from_the_members_citations_printed_label_first_then_the_files_page(tmp_path):
    cites = {("draft:per-1", "draft:doc-1"): {"pages": "5", "pdfPages": "24"},
             ("draft:org-2", "draft:doc-1"): {"pages": "I-16, I-18", "pdfPages": "60"},
             ("draft:evt-4", "draft:doc-1"): {"pages": "", "pdfPages": "30-32"},
             ("draft:per-9", "draft:doc-1"): {"pages": "99", "pdfPages": "99"}}
    assert layer.pages_of(tmp_path, ["per-1", "org-2", "evt-4"], cites) == ["5", "30", "31", "32", "I-16", "I-18"]
    assert layer.pages_of(tmp_path, ["nobody"], cites) == []


def test_clu_is_reserved_and_no_record_code_takes_it():
    assert "clu" in mint.RESERVED and "clu" not in mint.CODES.values() and layer.PREFIX == "clu"
    assert layer.ID.match(layer.new_id()) and layer.new_id(taken={A}) != A
    with pytest.raises(mint.MintError):
        mint.code_for("Cluster")


def test_the_file_is_in_the_rule_key_check(tmp_path):
    from hydra.checks import lint
    assert (layout.CLUSTERS, layer.READS) in lint.RULE_KEYS
    assert json.dumps(sorted(layer.READS["*"])) == json.dumps(sorted(["label", "members", "anchor", "basis", "by", "run", "stale"]))
