"""The Bazaar's widgets and its per-archive installs (wiki/bazaar.py): art per kind, browse-only, Get and Remove."""
import gzip
import json

import pytest
import yaml

from hydra import packages as P
from hydra.wiki import bazaar

THEME = """label: Tint map
base: dune
map:
  light: {background: "#f3ecd6", earth: "#fdf6e3", water: "#c5dbe0", boundaries: "#93a1a1", city_label: "#073642"}
  dark: {water: "url(http://x)", earth: "#002b36"}
"""
ARCH = """spot:
  label: Spot
  icon: map-pin
  colour: "#336699"
  schema: [Place]
  geometry: point
  signs:
    - {name: spot}
    - {prop: country}
    - {key: wikidata}
    - {link: Located}
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    return tmp_path, root


def pkg(tmp, name, files, provides, **extra):
    d = tmp / ("src-" + name.replace("/", "-"))
    for n, text in files.items():
        (d / n).parent.mkdir(parents=True, exist_ok=True)
        (d / n).write_text(text, encoding="utf-8")
    (d / P.MANIFEST).write_text(yaml.safe_dump({"name": name, "version": "1.0.0", "licence": ["MIT"], "provides": provides, **extra}), encoding="utf-8")
    return d


def test_a_themes_own_map_colours_keep_only_plain_colours(env):
    tmp, _ = env
    d = pkg(tmp, "t/map-tint", {"themes/tint.yaml": THEME}, {"themes": ["themes/tint.yaml"]})
    doc, _t, files = P.read_zip(P.build(d).read_bytes())
    art = bazaar.build_art(doc, files)
    assert bazaar.category(doc) == "theme"
    assert art["map"]["light"] == {"background": "#f3ecd6", "earth": "#fdf6e3", "water": "#c5dbe0", "boundaries": "#93a1a1"}
    assert art["map"]["dark"] == {"earth": "#002b36"}                      # a value that is not a plain colour is dropped


def test_archetype_art_carries_geometry_and_two_field_names(env):
    tmp, _ = env
    d = pkg(tmp, "t/arch", {"rules/a.yaml": ARCH}, {"archetypes": "rules/a.yaml"})
    doc, _t, files = P.read_zip(P.build(d).read_bytes())
    (row,) = bazaar.build_art(doc, files)["archetypes"]
    assert row["geometry"] == "point" and row["fields"] == ["country", "wikidata"]


def test_an_icons_only_package_is_an_icon_set():
    assert bazaar.category({"provides": {"symbology": {"icons": "icons/"}}}) == "icons"
    assert bazaar.category({"provides": {"symbology": {"icons": "icons/", "badges": "b.yaml"}}}) == "symbology"


def test_fit_outline_fills_the_box_with_each_layer_in_its_own_path():
    ring = lambda x, y, d: [[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]
    big = gzip.compress(json.dumps({"features": [{"geometry": {"type": "Polygon", "coordinates": [ring(40, 35, 4)]}}]}).encode())
    small = gzip.compress(json.dumps({"features": [{"geometry": {"type": "Polygon", "coordinates": [ring(41, 36, 1)]}}]}).encode())
    one, two = bazaar.fit_outline([big, small])
    nums = [float(n) for n in one.replace("M", " ").replace("L", " ").replace("Z", " ").split()]
    assert max(nums[1::2]) <= 150 and max(nums[0::2]) <= 360 and two.startswith("M")


def test_the_built_in_registry_has_geographic_contexts_and_no_map_styles():
    rows = {r["name"]: r for r in P.index(str(P.BUILTIN))}
    assert "hydra/context-kurdistan" in rows and not [n for n in rows if "/map-" in n]
    assert bazaar.category(rows["hydra/context-kurdistan"]) == "geographic-context"
    assert rows["hydra/context-kurdistan"]["size"] < 100 * 1024
    assert "Geographic contexts" in bazaar.CATEGORY_LABEL.values() and "Map styles" not in bazaar.CATEGORY_LABEL.values()


def test_an_installed_context_is_this_archives_only_and_answers_resolve_and_query(env):
    from hydra import layout
    from hydra.geo import bind, query
    tmp, root = env
    P.install("hydra/context-kurdistan", root=root, registries=[str(P.BUILTIN)])
    names = {c["name"] for c in P.context(root)}
    assert names == {"kurdistan-governorates", "kurdistan-districts"}
    other = tmp / "other"
    (other / ".hydra").mkdir(parents=True)
    assert P.context(other) == []                                   # per archive: the lock decides
    erbil = [44.01, 36.19]
    chain = bind._with_context(root, [], erbil)
    assert any(c["name"] == "Erbil" and c.get("context") == "hydra/context-kurdistan" and c["level"] == "adm1" for c in chain)
    assert not any(c.get("context") for c in bind._with_context(other, [], erbil))
    assert query._area(query.Model(root=root), {"context": "Erbil"})
    with pytest.raises(query.GeoError):
        query._area(query.Model(root=other), {"context": "Erbil"})
    fc = P.context_display(root, "kurdistan-governorates")
    assert {f["properties"]["n"] for f in fc["features"]} == {"Dohuk", "Erbil", "Al-Sulaimaniyah"}
