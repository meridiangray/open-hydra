"""Archetypes (hydra/archetypes.py), themes (wiki/themes.py) and the views' shared column (wiki/viewside.py)."""
import json

import pytest

from hydra.shape import archetypes as A
from hydra.wiki import site
from hydra.wiki.views import viewside
from hydra.wiki.look import themes

from test_wiki import dynasty


def page(body, schema, title, props=(), links=(), keys=()):
    return {"body": body, "schema": schema, "title": title, "aliases": [],
            "infobox": [{"prop": p, "values": [{"value": v}]} for p, v in props],
            "relations": [{"edge": e, "other": o} for e, o in links],
            "keys": [{"ns": ns, "key": k} for ns, k in keys]}


DEFS = """
service:
  label: Service
  schema: [PublicBody]
  signs:
    - {name: "intelligence", weight: 2}
    - {prop: country}
    - {wikidata: {P31: [Q1]}, weight: 2}
officer:
  label: Officer
  schema: [Person]
  signs:
    - {link: Employment, to: service, weight: 3}
    - {prop: position}
"""


def own(root):
    return {k: v for k, v in A.definitions(root).items() if k in ("service", "officer")}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    r = tmp_path / "arch"
    (r / ".hydra" / "rules").mkdir(parents=True)
    (r / ".hydra" / "rules" / "archetypes.yaml").write_text(DEFS, encoding="utf-8")
    return r


def test_a_score_is_the_weight_of_the_signs_shown_and_unknown_wikidata_is_left_out(root):
    pages = {"s": page("s", "PublicBody", "Office of Intelligence", props=[("country", "us")]),
             "p": page("p", "Person", "An Analyst", links=[("Employment", "s")]),
             "q": page("q", "Person", "A Baker", links=[("Employment", "x")])}
    got = A.measure(root, pages, own(root))
    assert got["s"]["service"]["score"] == 100          # 3 of 3: the Wikidata sign is unknown, not missing
    assert got["p"]["officer"]["score"] == 75             # works for an entry that fits `service`
    assert "officer" not in got.get("q", {})              # no sign shown, nothing said: not listed
    assert A.fits(got, own(root)) == {"s": ["service"], "p": ["officer"]}


def test_a_cached_wikidata_item_counts(root):
    items = root / ".hydra" / "cache" / "wikidata" / "items"
    items.mkdir(parents=True)
    (items / "Q9.json").write_text(json.dumps({"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q2"}}}}]}}))
    pages = {"s": page("s", "PublicBody", "Office of Intelligence", keys=[("wikidata", "Q9")])}
    assert A.measure(root, pages, own(root))["s"]["service"]["score"] == 40      # name 2 of 5: the item says Q2, not Q1


def test_a_decision_outranks_the_score_and_is_kept_by_body(root):
    pages = {"s": page("s", "PublicBody", "Office of Intelligence", props=[("country", "us")])}
    A.decide(root, "s", "service", "no")
    defs = own(root)
    assert A.fits(A.measure(root, pages, defs), defs) == {}
    A.decide(root, "s", "service", "clear")
    assert A.decisions(root) == {}


def test_a_bad_definition_says_where(root):
    (root / ".hydra" / "rules" / "archetypes.yaml").write_text("x:\n  schema: [Person]\n  signs: [{colour: red}]\n")
    with pytest.raises(A.ArchetypeError, match="archetypes.yaml: x"):
        A.definitions(root)


def test_the_shipped_archetypes_are_valid():
    defs = A.definitions(None)
    assert {"diplomatic-mission", "intelligence-service", "company", "settlement"} <= set(defs)


VSCODE = """// a theme as VS Code writes it
{
  "name": "Test Dark", "type": "dark",
  "colors": {
    "editor.background": "#101010", /* the page */
    "editor.foreground": "#eeeeee",
    "textLink.foreground": "#66aaff",
    "focusBorder": "#00000000",
  },
}"""


def test_a_vscode_theme_is_read_with_its_comments_and_trailing_commas(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path))
    (tmp_path / "themes").mkdir()
    (tmp_path / "themes" / "test-dark.json").write_text(VSCODE, encoding="utf-8")
    t = themes.load("test-dark")
    assert t["mode"] == "dark" and t["dark"]["bg"] == "#101010" and t["dark"]["link"] == "#66aaff"
    assert "accent" not in t["dark"]                       # a transparent colour is no colour
    css = themes.css(t)
    assert "--bg:#101010" in css and "--map-dark-background:#101010" in css and "--theme-mode:dark" in css
    assert any(r["name"] == "test-dark" for r in themes.listing())


def test_an_unknown_theme_is_an_error_and_a_shipped_file_loads():
    with pytest.raises(themes.ThemeError, match="hydra-ctl wiki themes"):
        themes.load("no-such-theme")
    t = themes.load("solarized")
    assert t["light"]["bg"] == "#fdf6e3" and "--map-dark-water" in themes.css(t)


def test_the_column_data_and_the_card(tmp_path):
    root = dynasty(tmp_path)
    w, L = site.Wiki(root), site.Links(static=False)
    d = viewside.data(w, L, sorted(w.listed), "radial")
    assert d["icons"]["wiki-w"] and d["schema"]["Person"] == "user" and d["go"]["card"] == "/card/{}.json"
    king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    card = w.card(L, king)
    assert ["Born" in f[0] or "Birth" in f[0] for f in card["facts"]].count(True) == 1
    assert viewside.data(w, site.Links(static=True), sorted(w.listed), "radial")["go"]["card"] is None
