"""The Review page's archetype cards: one card per entry, Both / Neither / one choice, undo per archetype."""
import pytest

from hydra.shape import archetypes as A
from hydra.review import decide
from hydra.wiki.pages import reviewqueue as rq

DEFS = """
spy:
  label: Intelligence service
  icon: shield
  colour: "#aa3355"
  schema: [PublicBody]
  signs: [{name: "navy", weight: 1}]
army:
  label: Military body
  colour: "#3355aa"
  schema: [PublicBody]
  signs: [{name: "navy", weight: 1}]
"""


def pg(body, title, schema="PublicBody"):
    return {"body": body, "schema": schema, "title": title, "aliases": [], "infobox": [], "relations": [], "keys": []}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    r = tmp_path / "arch"
    (r / ".hydra" / "rules").mkdir(parents=True)
    (r / ".hydra" / "rules" / "archetypes.yaml").write_text(DEFS, encoding="utf-8")
    pages = {"n": pg("n", "Naval Intelligence Navy")}
    monkeypatch.setattr(decide, "_pages", lambda root: pages)
    real = A.definitions
    monkeypatch.setattr(A, "definitions", lambda root=None: {k: v for k, v in real(root).items() if k in ("spy", "army")})
    return r


def test_an_entry_fitting_two_archetypes_is_one_card_with_each_option(root):
    cards = {c["ent"]["name"]: c for c in rq.arch_cards(root)}
    c = cards["Naval Intelligence Navy"]
    assert c["key"] == "arch-n--*" and {o["id"] for o in c["opts"]} == {"spy", "army"}
    assert all(o["colour"].startswith("#") for o in c["opts"])
    assert c["ent"]["icon"].startswith("<svg")
    assert any("<svg" in o["icon"] for o in c["opts"] if o["id"] == "spy")


def test_both_neither_and_one_choice(root):
    rq.answer(root, "arch-n--*", "both")
    assert A.decisions(root) == {"n": {"spy": "yes", "army": "yes"}}


def test_choosing_one_confirms_it_and_rejects_the_other(root):
    rq.answer(root, "arch-n--*", "spy")
    assert A.decisions(root)["n"] == {"spy": "yes", "army": "no"}
    rq.answer(root, "arch-n--army", "clear")                     # undo is per archetype
    assert A.decisions(root)["n"] == {"spy": "yes"}


def test_neither_rejects_all_listed_and_a_bad_choice_is_refused(root):
    with pytest.raises(ValueError):
        rq.answer(root, "arch-n--*", "nonsense")
    rq.answer(root, "arch-n--*", "neither")
    assert A.decisions(root)["n"] == {"spy": "no", "army": "no"}


def test_a_single_fit_keeps_yes_no(root, monkeypatch):
    rq.answer(root, "arch-n--army", "reject")
    cards = {c["ent"]["name"]: c for c in rq.arch_cards(root)}
    c = cards["Naval Intelligence Navy"]
    assert c["key"] == "arch-n--spy" and len(c["opts"]) == 1


def test_pair_values_are_shown_the_wiki_way():
    """A duplicates row's raw values carry the wiki's own html: a country as flag and name, a date as written."""
    nodes = {"x:1": {"caption": "Ministry of Energy"}}
    assert "Saudi Arabia" in rq._show_one("nationality", "sa", nodes) and "flag" in rq._show_one("nationality", "sa", nodes)
    assert rq._show_one("birthDate", "1876-01-15", nodes) != "1876-01-15"
    assert rq._show_one("name", "A & B", nodes) == "A &amp; B"
