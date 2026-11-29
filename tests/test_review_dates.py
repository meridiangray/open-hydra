"""Review: a missing date another date expects (review/missing.py), a typed date on an open end, Neither beside Both,
and the refusals (Neither / No / Different) kept as decisions that the views honour."""
import shutil
from pathlib import Path

import pytest
import yaml

from hydra.shape import archetypes as A
from hydra.archive import collections_io, layout
from hydra.review import cutoffs, verdicts as vd
from hydra.review import decide
from hydra.wiki.pages import reviewqueue as rq

from tests.conftest import demo_id

EITAN_ID = demo_id("demo-pollard", "person-rafael-eitan")
EITAN = f"pollard-espionage-case:{EITAN_ID}"
KEY = f"dat-{EITAN}.birthDate"


@pytest.fixture
def pol(tmp_path, demos):
    dst = tmp_path / "p"
    shutil.copytree(demos / "demo-pollard", dst)
    f = collections_io.path(dst, "pollard-damage-assessment")
    recs, lines = collections_io.read(f)
    for r in recs:
        if r["id"] == EITAN_ID:
            r["properties"]["deathDate"] = ["2004-11-23"]
    collections_io.write(f, recs, lines)
    v = dst / layout.VERDICTS
    doc = {k: x for k, x in (yaml.safe_load(v.read_text(encoding="utf-8")) or {}).items() if not k.startswith("end-")}
    v.write_text(yaml.safe_dump(doc), encoding="utf-8")
    from hydra.build import run as build
    from hydra.universe import build as ubuild
    build.build_archive(dst)
    ubuild.build(dst)
    return dst


def test_a_death_without_a_birth_asks_for_the_birth(pol):
    card = next(c for c in rq.cards(pol) if c["key"] == KEY)
    assert card["g"] == "date" and card["q"] == "When was “Rafael Eitan” born?"


def test_unknown_is_recorded_and_not_asked_again(pol):
    rq.answer(pol, KEY, "unknown")
    assert vd.load(pol)[0][KEY] == "unknown"
    assert KEY not in {c["key"] for c in rq.cards(pol)}
    assert any(d["key"] == KEY and d["said"] == "Unknown" for d in rq.decided(pol))
    rq.answer(pol, KEY, "clear")
    assert KEY in {c["key"] for c in rq.cards(pol)}


def test_a_date_needs_a_state(pol):
    with pytest.raises(ValueError, match="source, or a state"):
        rq.answer(pol, KEY, "set:1915|")
    with pytest.raises(ValueError, match="YYYY"):
        rq.answer(pol, KEY, "set:soon|assumed")


def test_a_date_with_a_state_is_written_with_it(pol):
    rq.answer(pol, KEY, "set:1915-03|estimated")
    f = collections_io.path(pol, "pollard-damage-assessment")
    rec = next(r for r in collections_io.read(f)[0] if r["id"] == EITAN_ID)
    assert rec["properties"]["birthDate"] == ["1915-03"] and rec["_meta"]["basis"]["birthDate"] == "estimated"
    assert KEY not in {c["key"] for c in rq.cards(pol)}


def test_approximate_is_kept_as_approx(pol):
    rq.answer(pol, KEY, "set:1915|approximate")
    f = collections_io.path(pol, "pollard-damage-assessment")
    rec = next(r for r in collections_io.read(f)[0] if r["id"] == EITAN_ID)
    assert rec["_meta"]["approx"]["birthDate"] == "circa"


def test_a_typed_end_replaces_the_judgement(pol):
    link = next(x for x in cutoffs.links(pol) if not x["state"])
    with pytest.raises(ValueError, match="source, or a state"):
        rq.answer(pol, link["key"], "set:1991|")
    rq.answer(pol, link["key"], "unknown")
    rq.answer(pol, link["key"], "set:1990|reported")
    assert link["key"] not in vd.load(pol)[0]
    assert link["key"] not in {c["key"] for c in rq.cards(pol)}
    rec = next(r for _, r in collections_io.find(pol, link["rec"]))
    assert rec["properties"]["endDate"] == ["1990"] and rec["_meta"]["basis"]["endDate"] == "reported"


def test_neither_sits_beside_both():
    html = (rq.Path(__file__).parents[1] / "src/hydra/wiki/assets/review.js").read_text(encoding="utf-8")
    assert html.count('b("both"') == html.count('b("neither"') == 1


# ---- a refusal is a decision the views read (a rejected merge pair: tests/test_review.py) ----

def test_neither_rejects_every_archetype_and_the_fits_honour_it(tmp_path, monkeypatch):
    saved = {}
    monkeypatch.setattr(A, "decide", lambda root, body, aid, choice: saved.setdefault(aid, choice) or f"{aid} {choice}")
    monkeypatch.setattr(decide, "_open_arch", lambda root: {"n": [{"archetype": "spy"}, {"archetype": "army"}]})
    decide._answer_arch(tmp_path, "arc-n--*", "neither")
    assert saved == {"spy": "no", "army": "no"}
    defs = {"spy": {"fit": 50}, "army": {"fit": 50}}
    got = {"n": {"spy": {"score": 90, "said": "no"}, "army": {"score": 90, "said": "yes"}}}
    assert A.fits(got, defs) == {"n": ["army"]}


def test_a_reference_card_offers_neither_and_no_both():
    js = (rq.Path(__file__).parents[1] / "src/hydra/wiki/assets/review.js").read_text(encoding="utf-8")
    ref = next(l for l in js.splitlines() if 'c.type === "ref"' in l and "rv-acts" in l)
    assert 'b("none", "Neither", "no", "N")' in ref and "Both" not in ref.split("//")[0] and "None" not in ref.split("//")[0]      # a ref pin holds one record
    assert 'x.dataset.answer === "none"' in js                                                        # the N key reaches it
