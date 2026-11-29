import pytest

from hydra.text import a


@pytest.mark.parametrize("word,want", [
    ("embassy", "an embassy"), ("consulate", "a consulate"), ("Israeli national", "an Israeli national"),
    ("Saudi", "a Saudi"), ("hour", "an hour"), ("honour", "an honour"), ("university", "a university"),
    ("European", "a European"), ("one-off", "a one-off"), ("MP", "an MP"), ("FBI agent", "an FBI agent"),
    ("US citizen", "a US citizen"), ("UK", "a UK"), ("organization", "an organization"), ("unit", "a unit"),
    ("umbrella", "an umbrella"), ("id key", "an id key"), ("", "a")])
def test_a(word, want):
    assert a(word) == want


def test_archetype_question_uses_an(tmp_path, monkeypatch):
    from hydra.shape import archetypes as A
    from hydra.wiki.pages import reviewqueue as rq
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    r = tmp_path / "arch"
    (r / ".hydra" / "rules").mkdir(parents=True)
    (r / ".hydra" / "rules" / "archetypes.yaml").write_text(
        'emb:\n  label: Embassy or consulate\n  colour: "#aa3355"\n  schema: [PublicBody]\n'
        '  signs: [{name: "embassy", weight: 1}]\n', encoding="utf-8")
    pages = {"e": {"body": "e", "schema": "PublicBody", "title": "Embassy of Saudi Arabia in Austria",
                   "aliases": [], "infobox": [], "relations": [], "keys": []}}
    from hydra.review import decide
    monkeypatch.setattr(decide, "_pages", lambda root: pages)          # arch_cards reads pages through review.decide
    real = A.definitions
    monkeypatch.setattr(A, "definitions", lambda root=None: {k: v for k, v in real(root).items() if k == "emb"})
    (card,) = rq.arch_cards(r)
    assert card["q"] == "Is “Embassy of Saudi Arabia in Austria” an embassy or consulate?"


def test_lead_says_an_israeli_national(tmp_path):
    from hydra.cli import init as hinit
    from hydra.universe import build
    from hydra.wiki import site
    from hydra.wiki.links import Links
    from hydra.wiki.views import methods as views, pagectx
    root = hinit.create(tmp_path / "p", name="p", prefix="p")
    (root / "collections" / "x.json").write_text(
        '[{"id":"j","schema":"Person","properties":{"name":["Jay Pollard"],"nationality":["il"],"birthDate":["1954"]}}]',
        encoding="utf-8")
    build.build(root)
    w, L = site.Wiki(root), Links(static=False)
    p = next(p for p in w.pages.values() if p["title"] == "Jay Pollard")
    lead = views.lead(p, pagectx.Ctx(w, L, p))
    assert " an Israeli national" in lead and " a Israeli" not in lead


def test_new_entries_leave_out_kept_sources():
    from hydra.wiki.pages import landing
    pages = {"s": {"schema": "Article"}, "w": {"schema": "Person"}}

    class W:
        listed = {"s", "w"}
        def __init__(self): self.pages = pages
        def body_of_record(self, rid): return rid
    d = {"collections": [{"added": ["s", "w"]}]}
    assert landing.new_entries(W(), d) == ["w"]


def test_archetype_key_sign_uses_an():
    from hydra.shape import archetypes
    assert archetypes.explain({"signs": [{"kind": "key", "key": "id"}]}, 0) == "has an id key"


def test_code_names_read_as_words():
    from hydra.text import words
    assert words("birthPlace") == "Birth Place" and words("incorporation_date") == "Incorporation Date"
    assert words("dateOfBirth") == "Date of Birth" and words("sourceUrl") == "Source URL"
    assert words("wikidataID") == "Wikidata ID" and words("ISOCode") == "ISO Code" and words("") == ""
