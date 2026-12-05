"""An entry's effective rarity (shape/rarityof.py), the archetype fields it reads, the mark and the theme tokens (B62)."""
import pytest

from hydra.rarity import layer
from hydra.shape import archetypes as A, rarityof
from hydra.wiki.look import icons, rarity, themes

DEFS = """
head:
  label: Head of state
  icon: tabler-crown
  schema: [Person]
  rarity: 5
  rarity_reason: Heads a state
  show: position
  fit: 50
  signs:
    - {prop: position, value: "king|president"}
    - {name: "king"}
"""


def page(body, schema, title, props=(), rels=(), members=()):
    return {"body": body, "h": f"H-c0-{body}", "schema": schema, "title": title, "aliases": [], "keys": [],
            "infobox": [{"prop": p, "label": p.capitalize(), "values": [{"value": v}]} for p, v in props],
            "relations": [{"edge": "Occupancy", "side": "source", "other": o} for o in rels], "members": list(members)}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    r = tmp_path / "arch"
    (r / ".hydra" / "rules").mkdir(parents=True)
    return r


def test_the_entry_first_then_the_highest_position_then_an_archetype(root):
    (root / ".hydra/rules/archetypes.yaml").write_text(DEFS, encoding="utf-8")
    pages = {"king": page("king", "Position", "King", members=["self/saud:pos-k"]),
             "gov": page("gov", "Position", "Governor", members=["self/saud:pos-g"]),
             "a": page("a", "Person", "Alpha", rels=["gov", "king"]),
             "b": page("b", "Person", "Beta", rels=["gov"]),
             "c": page("c", "Person", "Gamma", props=[("position", "King of Somewhere")]),
             "d": page("d", "Person", "Delta", rels=["king"], members=["self/saud:per-d"]),
             "e": page("e", "Person", "Epsilon")}
    layer.set_many(root, {"pos-k": {"level": 5, "reason": "Heads a state.", "icon": "tabler:crown", "show": "position"}, "pos-g": {"level": 3, "reason": "Runs a province."},
                          "per-d": {"level": 2, "reason": "Only a deputy."}}, "person")
    got = rarityof.Resolver(root, pages)
    assert got.of("a")["level"] == 5 and got.of("a")["source"] == "position" and got.of("a")["via"] == "King"
    assert got.of("a")["icon"] == "tabler:crown" and got.of("a")["show"] == "position"
    assert got.of("b")["level"] == 3 and got.of("b")["why"] == "Runs a province."
    assert got.of("c")["source"] == "archetype" and got.of("c")["icon"] == "tabler-crown" and got.of("c")["via"] == "Head of state" and got.of("c")["why"] == "Heads a state"
    assert got.of("d")["source"] == "set" and got.of("d")["level"] == 2         # set on the entry beats the position it holds
    assert got.of("e") is None and set(got.all()) == {"king", "gov", "a", "b", "c", "d"}
    assert rarityof.Resolver.title(got.of("a")) == "Legendary · Heads a state. · from King"
    assert rarityof.Resolver.title({**got.of("b"), "why": "Governor: runs a province."}) == "Rare · Governor: runs a province."
    assert rarityof.Resolver.title(got.of("c")) == "Legendary · Heads a state · from Head of state"
    assert rarityof.Resolver.title(got.of("d")) == "Uncommon · Only a deputy."


def test_a_person_set_level_over_an_agents_and_keys_by_h_id(root):
    pages = {"x": page("x", "Person", "Xi")}
    layer.put(root, "H-c0-x", 2, "agent", "r1", "a reason")
    assert rarityof.Resolver(root, pages).of("x")["by"] == "agent"
    layer.put(root, "H-c0-x", 4, "person", reason="Mine.")
    assert rarityof.Resolver(root, pages).of("x")["level"] == 4


def test_the_archetype_fields_are_checked_and_documented(root):
    for bad in ("rarity: 7", "rarity: true", "show: not a field"):
        (root / ".hydra/rules/archetypes.yaml").write_text(DEFS.replace("rarity: 5", bad if "rarity" in bad else "rarity: 5")
                                                           .replace("show: position", bad if "show" in bad else "show: position"), encoding="utf-8")
        with pytest.raises(A.ArchetypeError):
            A.definitions(root)
    reason = "  rarity_reason: Heads a state" + chr(10)
    for text in (DEFS.replace(reason, ""), DEFS.replace(reason, "  rarity_reason: ' '" + chr(10))):      # a rarity without its reason is refused
        (root / ".hydra/rules/archetypes.yaml").write_text(text, encoding="utf-8")
        with pytest.raises(A.ArchetypeError, match="rarity_reason"):
            A.definitions(root)
    (root / ".hydra/rules/archetypes.yaml").write_text(DEFS.replace("show: position", "show: P39"), encoding="utf-8")
    assert A.definitions(root)["head"]["rarity"] == 5 and A.definitions(root)["head"]["rarity_reason"] == "Heads a state" and A.definitions(root)["head"]["show"] == "P39"
    assert {"rarity", "rarity_reason", "show"} <= set(A.READS["*"])                                  # an unknown key is reported, these are known
    assert "rarity:" in A.SHIPPED.read_text(encoding="utf-8") and A.definitions(root)["intelligence-service"]["rarity"] is None


def test_a_wikidata_code_names_the_hydra_field_it_fills(root):
    assert rarityof.field(root, "Person", "birthDate") == "birthDate"
    assert rarityof.field(root, "Person", "P569") == "birthDate"
    assert rarityof.field(root, "Person", "P21") == "gender"                        # `to:` form
    assert rarityof.field(root, "Person", "P999999") == ""


class Wiki:
    def __init__(self, root, pages):
        self.root, self.pages = root, pages


def test_the_mark_is_the_solid_icon_a_disc_or_a_gem(root, monkeypatch):
    have = {"tabler:crown-filled": "<svg id=solid></svg>", "tabler:diamond-filled": "<svg id=gem></svg>", "shield": "<svg id=line></svg>"}
    monkeypatch.setattr(icons, "svg", lambda root, token, size=14: have.get(token, ""))
    w = Wiki(root, {})
    r = lambda icon: {"level": 5, "name": "Legendary", "source": "position", "by": "person", "via": "King", "why": "Heads a state", "icon": icon, "show": ""}
    solid, disc, gem = (rarity.mark(w, r(i)) for i in ("tabler:crown", "shield", ""))
    assert "id=solid" in solid and "disc" not in solid and "rar-5" in solid and "title='Legendary · Heads a state · from King'" in solid
    assert "id=line" in disc and "rar-5 disc" in disc
    assert "id=gem" in gem and "disc" not in gem
    assert "title" not in rarity.mark(w, r(""), title=False) and rarity.mark(w, None) == ""
    assert rarity.glyph(root, "tabler-crown")[0] == "<svg id=solid></svg>"            # an imported file name takes the same filled one


def test_the_portrait_line_shows_the_field_label_never_a_code(root):
    p = page("a", "Person", "Alpha", props=[("birthDate", "1935")])
    w = Wiki(root, {"a": p})
    r = {"level": 5, "name": "Legendary", "source": "set", "by": "person", "via": "", "icon": "", "show": "P569"}
    assert rarity.line(w, p, r) == "<span class='rar-line rar-5' title='Birthdate'>1935</span>"        # the value only: the mark says the rank
    assert rarity.line(w, p, {**r, "show": "deathDate"}) == "" and rarity.line(w, p, {**r, "show": ""}) == ""
    assert rarity.said(w, p, {**r, "show": ""}) == "" and "Legendary" not in rarity.said(w, p, r)


def test_a_mark_names_its_rank_in_its_hover_and_aria_label_only(root, monkeypatch):
    monkeypatch.setattr(icons, "svg", lambda root, token, size=14: "<svg></svg>")
    got = rarity.gems(Wiki(root, {}))
    assert list(got) == [n for n, _ in layer.SCALE]
    assert "aria-label='Legendary'" in got["Legendary"] and "title='Legendary'" in got["Legendary"] and "rar-5" in got["Legendary"]
    assert ">Legendary<" not in got["Legendary"]


def test_every_theme_carries_the_scale_light_and_dark():
    for name in ("shore", "dune", "tide"):
        css = themes.theme_vars(name) + themes.theme_vars(name, mode="dark")
        assert all(f"--rarity-{i}:" in css for i in range(1, 7)) and "--rarity-5:var(--gold)" in css and "--gold:#b8892b" in css and "--gold:#d9a93f" in css
    assert "--rarity-6:#d4702a" in themes.theme_vars("light")                           # a light-only theme still has the scale
    assert "--rarity-3:#6a9be0" in themes.theme_vars("dune", {"dark": {"bg": "#000"}}, "dark")


def test_the_facet_orders_the_scale_then_unrated():
    assert rarity.ORDER == ["Mythic", "Legendary", "Epic", "Rare", "Uncommon", "Common", "Unrated"]
    assert rarity.COLOURS["Legendary"] == "var(--rarity-5)"


def test_the_rolodex_has_a_rarity_facet_only_when_something_is_rated(tmp_path):
    from hydra.wiki import site
    from hydra.wiki.links import Links
    from hydra.wiki.pages import facets
    from tests.test_wiki import dynasty
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    assert "rarity" not in {f["key"] for f in facets.compute(w)["facets"]}
    b = next(b for b in w.listed if w.pages[b]["schema"] == "Person")
    layer.set_many(root, {w.pages[b]["h"]: {"level": 4, "reason": "Test."}}, "person")
    w = site.Wiki(root)
    got = facets.compute(w)
    f = next(f for f in got["facets"] if f["key"] == "rarity")
    assert f["order"][-1] == "Unrated" and f["k"]["Epic"] == "var(--rarity-4)"
    by = {e["b"]: e["f"]["rarity"] for e in got["entities"]}
    assert by[b] == ["Epic"] and {v[0] for k, v in by.items() if k != b} == {"Unrated"}
    html = w.render_domains(Links(static=False))
    assert '"rar":{"4:"' in html and '"r":["4:"' in html
    assert "class='rar-row'" in w.render_page(Links(static=False), b).replace("class=rar-row", "class='rar-row'")
    assert w.card(Links(static=False), b)["rar"].startswith("<span class='rar rar-4'")
