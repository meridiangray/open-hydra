"""Archetypes (hydra/archetypes.py), themes (wiki/themes.py) and the views' shared column (wiki/viewside.py)."""
import json

import pytest

from hydra.shape import archetypes as A
from hydra.wiki import site
from hydra.wiki.links import Links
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
    t = themes.load("nord")
    assert t["light"]["bg"] == "#eceff4" and "--map-dark-water" in themes.css(t)


def test_the_column_data_and_the_card(tmp_path):
    root = dynasty(tmp_path)
    w, L = site.Wiki(root), Links(static=False)
    d = viewside.data(w, L, sorted(w.listed), "radial")
    assert d["icons"]["wiki-w"] and d["schema"]["Person"] == "user" and d["go"]["card"] == "/card/{}.json"
    king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    card = w.card(L, king)
    assert ["Born" in f[0] or "Birth" in f[0] for f in card["facts"]].count(True) == 1
    assert viewside.data(w, Links(static=True), sorted(w.listed), "radial")["go"]["card"] is None


# ---- B74: the theme picker ----

def _contrast_ok(a, b, need):
    return themes.contrast(a, b) >= need


def test_the_picker_lists_each_palette_beside_its_night_and_offers_neither_tan_nor_solarized_nor_the_archives():
    names = [r["name"] for r in themes.listing()]
    assert names[:8] == ["dune", "dune-night", "shore", "shore-night", "tide", "tide-night", "heath", "heath-night"]
    assert "nord" in names and "nord-night" in names and "catppuccin-latte" in names and "vsc-tokyo-night" in names
    assert "tan" not in names and "solarized" not in names and "tan" not in themes.THEMES
    assert themes.load("tan")["name"] == "dune" and themes.load("solarized")["name"] == "dune"      # a stored pick falls back quietly


def test_every_theme_has_one_mode_and_a_palettes_dark_set_is_its_night():
    rows = {r["name"]: r for r in themes.listing()}
    assert all(r["mode"] in ("light", "dark") for r in rows.values())
    assert rows["light"]["mode"] == "light" and rows["dune"]["mode"] == "light" and rows["dune-night"]["mode"] == "dark"
    assert rows["dune-night"]["label"] == "Dune Night" and "light-night" not in rows
    assert "--theme-mode:light" in themes.css(themes.load("light")) and "--theme-mode:dark" in themes.css(themes.load("tide-night"))
    css = themes.css(themes.load("tide-night"))
    assert "color-scheme:dark" in css and "color-scheme:light" not in css and themes.DARK["tide"]["bg"] in css
    assert rows["tide"]["pv"]["bg"] != rows["tide-night"]["pv"]["bg"]


def test_light_s_warm_line_reads_against_white_and_its_warning_ground():
    light = themes.THEMES["light"]
    assert _contrast_ok(light["warnline"], light["bg"], 4.5) and _contrast_ok(light["warnline"], light["warn"], 4.5)


def test_a_dark_vscode_theme_s_edges_are_no_lighter_than_other_dark_themes_and_on_colours_read(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path))
    (tmp_path / "themes").mkdir()
    doc = ('{"type":"dark","colors":{"editor.background":"#1f1f1f","editor.foreground":"#cccccc","panel.border":"#2b2b2b",'
           '"badge.background":"#616161","textLink.foreground":"#059669"}}')
    (tmp_path / "themes" / "grey-dark.json").write_text(doc, encoding="utf-8")
    d = themes.load("grey-dark")["dark"]
    assert themes.contrast(d["chip"], d["bg"]) <= themes.DARK_EDGE + .02
    assert themes.contrast(d.get("on_link", d["bg"]), d["link"]) >= 4.5
    assert "on_chip" not in d and ".badge" not in themes.css(themes.load("grey-dark"))


def test_a_light_theme_whose_chip_is_blue_gets_white_chip_text():
    doc = {"type": "light", "colors": {"editor.background": "#ffffff", "editor.foreground": "#0e1116",
                                       "badge.background": "#0349b4", "textLink.foreground": "#0349b4"}}
    mode, v, _ = themes.from_vscode(doc)
    assert mode == "light" and v["on_chip"] == "#ffffff" and "on_link" not in v
    assert themes.contrast(v["on_chip"], v["chip"]) >= 4.5


def test_the_picker_cards_carry_a_header_preview_and_there_is_no_archives_card(tmp_path):
    html = site.Wiki(dynasty(tmp_path)).palette_picker()
    assert "The archive" not in html and html.count("class=pv ") == html.count("class=pal ")
    assert "--l-bg:" in html and "--d-bg:" in html and html.index("data-theme='dune'") < html.index("data-theme='shore'")


def _vsc_dark(ground, accent, hover, border="#2b2b2b"):
    return {"type": "dark", "colors": {"editor.background": ground, "editor.foreground": "#cccccc", "panel.border": border,
                                       "sideBar.background": "#181818", "badge.background": "#3a3a3a", "focusBorder": accent,
                                       "textLink.foreground": accent, "list.hoverBackground": hover}}


def test_a_dark_vscode_theme_on_flat_grey_with_a_vivid_accent_gets_a_lining_tinted_from_that_accent():
    _, v, _ = themes.from_vscode(_vsc_dark("#1f1f1f", "#059669", "#064e3b"))     # Dark Emerald's own colours
    for k in ("line", "chip", "bg", "soft"):
        r, g, b = themes._rgb(v[k])
        assert g > r and g > b, k                                                   # green-leaning, no longer plain grey
    assert themes.contrast(v["line"], v["bg"]) <= 1.32 and themes.contrast(v["chip"], v["bg"]) <= themes.DARK_EDGE + .02
    assert themes.contrast(v["line"], v["bg"]) > 1.1


def test_the_accent_lining_leaves_other_dark_themes_alone():
    plain = themes.from_vscode(_vsc_dark("#1f1f1f", "#059669", "#2a2a2a"))[1]          # hover fill is grey: the theme is not accent-led
    assert plain["bg"] == "#1f1f1f" and plain["line"] == "#2b2b2b"
    tinted = themes.from_vscode(_vsc_dark("#172025", "#37b8b0", "#1f2d35"))[1]          # the ground already carries a hue
    assert tinted["bg"] == "#172025"


def test_the_bar_line_takes_a_themes_own_barline_colour_and_the_others_fall_back_to_accent():
    css = lambda name, mode: themes.theme_vars(name, None, mode)
    assert "--barline:#b5446e;" in css("heath", "light") and "--barline:#e48fb4;" in css("heath", "dark")
    assert "--barline:var(--link);" in css("quay", "dark") and "--barline:var(--link);" in css("fen", "dark")
    assert all("--barline" not in css(n, m) for n in ("dune", "shore", "tide") for m in ("light", "dark"))
    assert "--barline:var(--link);" in themes.css(themes.load("nord")) and "--barline:var(--link);" in themes.css(themes.load("nord-night"))


def test_export_look_gives_every_fill_a_text_colour_that_reads():
    import re
    from hydra.wiki.look import themes as T
    bad = []
    for t in T.export_look()["themes"]:
        v = dict(re.findall(r"--([\w-]+):(#[0-9a-fA-F]{6})", t["css"]))
        for fill in ("link", "chip", "accent"):
            if fill in v and not (v.get("on-" + fill) and T.contrast(v[fill], v["on-" + fill]) >= 4.5):
                bad.append((t["name"], fill))
    assert not bad, bad
