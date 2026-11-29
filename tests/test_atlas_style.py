"""The Atlas style (geo/atlasstyle.py) and the Bazaar package hydra/atlas-standard that can replace it: the built-in table holds
every Atlas layer; the package's table is well formed with light and dark for every class; every role and geo-tool kind has a
specific icon that exists in the local Tabler set and travels in the package; line and point colours keep 3:1 against land; and an
installed package takes over the map's style, the icons and the Symbology page's Atlas classes."""
import re
from pathlib import Path

import pytest
import yaml

from hydra.wiki.look import symbology  # noqa: F401  (imported first: hydra.geo.aspects is only importable after the app chain)
from hydra.archive import layout
from hydra.geo import atlasstyle
from hydra.machine import iconlib, packages as P

SOURCE = Path(__file__).resolve().parents[1] / "packages" / "atlas-standard" / "style" / "atlas.yaml"
SHIPPED = Path(P.BUILTIN) / "hydra-atlas-standard-0.0.2.hydrapkg"
GENERIC = {"map-pin", "tabler-map-pin", "circle-dashed", "point"}
GEO_YAML = Path(__file__).resolve().parents[1] / "src" / "hydra" / "template" / ".hydra" / "rules" / "geo.yaml"
GEOMAP_JS = Path(__file__).resolve().parents[1] / "src" / "hydra" / "wiki" / "assets" / "geomap.js"


def table() -> dict:
    return yaml.safe_load(SOURCE.read_text(encoding="utf-8"))


def lum(h: str) -> float:
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def over(fg: str, bg: str, a: float) -> str:
    """fg at opacity a over bg, as #rrggbb."""
    mix = [round(int(fg[i:i + 2], 16) * a + int(bg[i:i + 2], 16) * (1 - a)) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(mix)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + .05) / (lb + .05)


def test_builtin_holds_every_atlas_layer():
    b = atlasstyle.builtin()
    assert atlasstyle.problems(b) == []
    assert {d["atlas"] for d in b["lines"].values()} == set(atlasstyle.ATLAS_LINES)
    assert {d["atlas"] for d in b["areas"].values()} == set(atlasstyle.ATLAS_AREAS)
    m = atlasstyle.for_map(None)
    assert m["source"] == "built-in" and set(m["lines"]) == set(atlasstyle.ATLAS_LINES) and set(m["areas"]) == set(atlasstyle.ATLAS_AREAS)
    assert m["flavour"]["light"]["earth"] == "#f3ece4" and m["flavour"]["dark"]["water"] == "#0e1416"


def test_map_has_no_second_copy_of_the_atlas_colours():
    """geomap.js reads the table: the Atlas's own land, water, road, river and boundary colours are not in its constants."""
    js = GEOMAP_JS.read_text(encoding="utf-8")
    for key in ("earth", "water", "boundaries", "region", "district"):
        assert not re.search(rf"\b{key}: '#", js), key


def test_package_table_is_well_formed():
    t = table()
    assert atlasstyle.problems(t) == []
    assert {d["atlas"] for d in t["lines"].values() if d.get("atlas")} == set(atlasstyle.ATLAS_LINES)
    assert {d["atlas"] for d in t["areas"].values() if d.get("atlas")} == set(atlasstyle.ATLAS_AREAS)
    for sect in ("lines", "areas"):
        for i, d in t[sect].items():
            assert d["light"] and d["dark"], i
    assert set(t["groups"]) == set(atlasstyle.GROUPS)
    assert len(t["lines"]) >= 14 and len(t["areas"]) >= 10
    for want in ("motorway", "trunk", "primary", "secondary", "tertiary", "track", "rail", "pipeline", "river", "border", "ferry"):
        assert want in t["lines"], want
    for want in ("land", "water", "builtup", "park", "protected", "military", "campus", "airport", "desert", "ice"):
        assert want in t["areas"], want


def test_flavour_names_are_protomaps_colours():
    """A class sets a Streets colour the map's own flavour list knows (geomap.js LIGHT, or the five the table owns)."""
    js = GEOMAP_JS.read_text(encoding="utf-8")
    known = set(re.findall(r"(\w+): '#[0-9a-f]{6}'", js[js.index("const LIGHT"):js.index("const DARK")])) | {"earth", "water", "boundaries", "region", "district"}
    t = table()
    names = set()
    for d in [*t["lines"].values(), *t["areas"].values()]:
        names |= set(atlasstyle._keys(d.get("flavour"))) | set(atlasstyle._keys((d.get("casing") or {}).get("flavour")))
    assert names and names <= known, sorted(names - known)


def test_every_role_and_tool_kind_has_a_specific_icon():
    t = table()
    geo = yaml.safe_load(GEO_YAML.read_text(encoding="utf-8"))
    roles = {d["role"]: d for d in t["points"].values() if d.get("role")}
    kinds = {d["kind"]: d for d in t["points"].values() if d.get("kind")}
    assert set(geo["roles"]) - {"label"} <= set(roles), sorted(set(geo["roles"]) - set(roles))
    assert set(geo["kinds"]) <= set(kinds), sorted(set(geo["kinds"]) - set(kinds))
    assert not {d["icon"] for d in [*roles.values(), *kinds.values()]} & GENERIC
    from hydra.geo import aspects
    assert set(aspects.ICONS) - {"label"} <= set(roles)
    for place in ("capital", "city", "town", "village", "airport", "airstrip", "helipad", "port", "station", "embassy", "military", "palace",
                  "prison", "university", "hospital", "government", "office", "house", "landmark", "mosque", "church", "temple", "border",
                  "oilfield", "refinery", "mine", "powerplant", "dam", "bridge", "monument", "stadium"):
        assert "place." + place in t["points"], place
    assert {d["group"] for d in t["points"].values()} == set(atlasstyle.GROUPS)


def test_every_icon_exists_in_the_local_tabler_set_and_travels_in_the_package():
    names = sorted({d["icon"] for d in table()["points"].values()})
    assert all(n.startswith("tabler-") for n in names)
    if iconlib.available():
        assert [n for n in names if not iconlib.path("tabler:" + n.removeprefix("tabler-"))] == []
    doc, _, files = P.read_zip(SHIPPED.read_bytes())
    assert [n for n in names if f"icons/{n}.svg" not in files] == []
    assert "icons/LICENSE-tabler.txt" in files
    assert doc["provides"]["symbology"] == {"icons": "icons/", "atlas": "style/atlas.yaml"}
    assert yaml.safe_load(files["style/atlas.yaml"]) == table()          # the shipped package is the source


def test_marks_keep_three_to_one_against_land():
    t = table()
    for m in ("light", "dark"):
        land = t["areas"]["land"][m]["fill"]
        for i, d in t["lines"].items():
            assert contrast(over(d[m], land, d.get("opacity", 1)), land) >= 3, (i, m)
        for g, d in t["groups"].items():
            assert contrast(d[m], land) >= 3, (g, m)


@pytest.fixture
def installed(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    root = tmp_path / "arch"
    (root / layout.INTERNAL).mkdir(parents=True)
    return root


def test_installed_package_takes_over_the_map_style(installed):
    before = atlasstyle.for_map(installed)
    assert before["source"] == "built-in"
    P.install(SHIPPED, "machine", installed)
    after = atlasstyle.for_map(installed)
    assert after["source"] == "hydra/atlas-standard"
    assert set(after["lines"]) == set(atlasstyle.ATLAS_LINES) and set(after["areas"]) == set(atlasstyle.ATLAS_AREAS)
    assert after["lines"]["road-a"]["light"] != before["lines"]["road-a"]["light"]
    assert after["flavour"]["light"]["highway"] == table()["lines"]["motorway"]["light"]         # Streets takes the classes it binds
    assert after["flavour"]["dark"]["earth"] == table()["areas"]["land"]["dark"]["fill"]
    assert atlasstyle.role_icons(installed)["detention"] == "tabler-prison"
    assert atlasstyle.kind_icons(installed)["airstrip"] == "tabler-windsock"
    from hydra.geo import aspects
    assert aspects.icon({"roles": {"work": {"icon": "briefcase"}}}, "detention", atlasstyle.role_icons(installed)) == "tabler-prison"
    P.remove("hydra/atlas-standard", root=installed)
    assert atlasstyle.for_map(installed) == before and atlasstyle.role_icons(installed) == {}


def test_symbology_atlas_classes_come_from_the_active_style(installed):
    from hydra.wiki.look import symbology
    built = symbology._atlas(installed)
    assert built["source"] == "built-in" and {x["id"] for x in built["lines"]} >= {"road-a", "river-a", "border"}
    assert built["points"] and all(x["svg"] or x["icon"] for x in built["points"])
    P.install(SHIPPED, "machine", installed)
    pkg = symbology._atlas(installed)
    t = table()
    assert pkg["source"] == "hydra/atlas-standard"
    assert (len(pkg["points"]), len(pkg["lines"]), len(pkg["areas"])) == (len(t["points"]), len(t["lines"]), len(t["areas"]))
    assert all(x["svg"].startswith("<svg") for x in pkg["points"])               # every icon resolves from the package
    assert pkg["land"]["light"]["fill"] == t["areas"]["land"]["light"]["fill"]
