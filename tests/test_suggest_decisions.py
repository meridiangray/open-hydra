"""Dismiss on a Merge or Classify is Review's own answer, and Reset brings it back (but not Review's own answers)."""
import shutil

import pytest

from hydra.shape import archetypes
from hydra.enrich import enrichlog, suggest
from hydra.review import verdicts as vd
from hydra.wiki.pages import reviewqueue
from hydra.wiki.labels import suggestview
from test_suggest import body, case, of, register  # noqa: F401  (the fixtures)


@pytest.fixture()
def arch(case, tmp_path):
    out = tmp_path / "c"
    shutil.copytree(case, out)
    return out


def pair(root):
    r = next(iter({r["id"]: r for rows in suggest._ctx(root)["merges"].values() for r in rows}.values()))
    return r, suggest._ctx(root)["by_record"][r["a"]]


def test_dismissing_a_merge_answers_review_and_reset_asks_again(arch):
    r, b = pair(arch)
    sid = f"merge.{r['id']}"
    plan = suggestview.preview(arch, b, "reset")
    assert not plan["apply"]["enabled"]
    suggest.dismiss(arch, b, sid)
    assert sid not in {s["id"] for s in suggest.suggestions(arch, b)}
    assert not any(k.startswith("sug-") for k in vd.load(arch)[0])             # one place: no second line
    assert any(d["key"] == r["id"] and d["said"] == "Different entities" for d in reviewqueue.decided(arch))
    assert r["id"] not in {x["id"] for x in suggest._ctx(arch)["merges"].get(r["a"], ())}
    pv = suggestview.preview(arch, b, "reset")
    assert pv["apply"]["enabled"] and "Merge" in pv["html"]
    enrichlog.reset(arch, b)
    suggest._CACHE.clear()
    assert sid in {s["id"] for s in suggest.suggestions(arch, b)}
    assert not any(d["key"] == r["id"] for d in reviewqueue.decided(arch))


def test_reset_leaves_a_merge_answer_made_in_review(arch):
    r, b = pair(arch)
    suggest.dismiss(arch, b, f"merge.{r['id']}")
    reviewqueue.answer(arch, r["id"], "confirm")                  # the person later says: the same
    assert enrichlog.reset_plan(arch, b)["decided"] == []
    enrichlog.reset(arch, b)
    assert vd.status_of(vd.load(arch)[0], r["id"]) == "confirmed"


def test_a_review_rejection_is_not_undone_by_reset(arch):
    r, b = pair(arch)
    reviewqueue.answer(arch, r["id"], "reject")
    assert enrichlog.reset_plan(arch, b)["decided"] == []
    enrichlog.reset(arch, b)
    assert vd.status_of(vd.load(arch)[0], r["id"]) == "rejected"


def test_dismissing_a_classify_is_the_archetypes_no(arch, monkeypatch):
    ann = body(arch, "Ann Lee")
    defs = {"diplomat": {"label": "Diplomat", "fit": 1}}
    monkeypatch.setattr(archetypes, "definitions", lambda root=None: defs)
    fit = {ann: [{"id": "diplomat", "label": "Diplomat", "score": 80, "met": ["name says envoy"]}]}
    monkeypatch.setattr(suggest, "_pending_archetypes",
                        lambda ctx: {b: [a for a in x if archetypes.decisions(arch).get(b, {}).get(a["id"]) is None]
                                     for b, x in fit.items()})
    sid = next(s["id"] for s in of(arch, "Ann Lee") if s["rule"] == "classify")
    suggest.dismiss(arch, ann, sid)
    assert archetypes.decisions(arch)[ann]["diplomat"] == "no"
    assert not any(k.startswith("sug-") for k in vd.load(arch)[0])
    assert sid not in {s["id"] for s in suggest.suggestions(arch, ann)}
    assert enrichlog.reset_plan(arch, ann)["decided"][0]["archetype"] == "diplomat"
    enrichlog.reset(arch, ann)
    assert "diplomat" not in archetypes.decisions(arch).get(ann, {})
    assert sid in {s["id"] for s in suggest.suggestions(arch, ann)}
    archetypes.decide(arch, ann, "diplomat", "no")                 # Review's own No stays through a Reset
    assert enrichlog.reset_plan(arch, ann)["decided"] == []
