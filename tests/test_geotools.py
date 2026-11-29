"""The rail's geo Tools tab (assets/geotools.js, viewside.js `tools:` option, the Atlas turning it on): what Python can see
of it: the script is shipped with the Atlas page, the icons its tiles name are sent with the page, and the rail has the option."""
import json
import re
import threading
import urllib.request

import pytest

from hydra.wiki import site
from hydra.wiki.look import assets
from hydra.wiki.views import geomap

from test_geo import P, make


@pytest.fixture
def atlas(tmp_path):
    root = make(tmp_path, [P("gp", "RealEstate", name="Glympton Park", country="gb")], name="tools")
    httpd, _ = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield base, urllib.request.urlopen(base + "/atlas", timeout=20).read().decode()
    httpd.shutdown()
    httpd.server_close()


def test_the_atlas_ships_geotools_as_a_hashed_asset(atlas):
    base, page = atlas
    src = re.search(r"<script src='(/a/geotools\.[0-9a-f]{8}\.js)'", page)
    assert src and page.index("id=geomap-data") < page.index(src.group(1))       # a classic script, there before geomap.js runs
    r = urllib.request.urlopen(base + src.group(1))
    assert r.headers["Content-Type"].startswith("text/javascript") and b"window.HydraTools" in r.read()


def test_the_tiles_icons_come_with_the_atlas_page(atlas):
    _, page = atlas
    data = json.loads(page.split("id=geomap-data>")[1].split("</script>")[0])
    ids = set(re.findall(r"^        (\w+): \{word: '", assets.text("geotools.js"), re.M))                # every tool in the JS table
    assert ids and ids | {"close", "chev", "check"} == set(geomap.TOOL_ICONS)      # the Python table is the one home of the icon names
    kinds = {f"g:{k}" for k in data["kinds"]}                                      # each GeoLink kind brings its icon (geo.yaml names the file)
    new = {f"n:{a['id']}" for a in data["archetypes"]}                          # and each archetype that draws, its tile in New
    assert kinds and new and set(data["toolIcons"]) - set(geomap.LAYER_ICONS) == set(geomap.TOOL_ICONS) | kinds | new and all(s.startswith("<svg") for s in data["toolIcons"].values())


def test_the_rail_has_a_tools_option_only_the_atlas_turns_on():
    side, atlas_js = assets.text("viewside.js"), assets.text("geomap.js")
    assert "opts.tools" in side and "data-tab': 'tools'" in side and "tools?.off()" in side
    assert re.search(r"tools: \{map, ml, vendor: D\.vendor, float: true, icons: D\.toolIcons, kinds: D\.kinds, archetypes: D\.archetypes, roles: D\.roles, levels: D\.levels, edit: !!D\.edit,", atlas_js)
    others = [f.name for f in assets.DIR.glob("*.js") if f.name not in ("viewside.js", "geotools.js") and "HydraSide(" in f.read_text(encoding="utf-8")
              and re.search(r"tools: *{", f.read_text(encoding="utf-8"))]
    assert others == ["geomap.js"]              # Labels gives `tools:` a ternary (launch, no map): see test_labtools


def test_the_atlas_ships_geopick_before_geotools_runs(atlas):
    base, page = atlas
    pick = re.search(r"<script src='(/a/geopick\.[0-9a-f]{8}\.js)'", page)
    assert pick and page.index(pick.group(1)) < page.index("/a/geotools.")
    assert b"window.HydraPick" in urllib.request.urlopen(base + pick.group(1)).read()


def test_the_atlas_sends_the_kinds_the_tools_tab_offers_and_no_tile_without_a_writer(atlas):
    _, page = atlas
    data = json.loads(page.split("id=geomap-data>")[1].split("</script>")[0])
    kinds = data["kinds"]
    assert {"adm0", "adm1", "adm2", "city", "building", "office", "home", "local", "estate", "embassy", "address", "airport", "airstrip",
            "helipad", "port", "route", "vessel", "plane", "nearby", "radius", "selection", "site"} == set(kinds)
    assert kinds["estate"]["more"] and kinds["office"]["roles"][0] == "seat" and kinds["radius"]["draw"] == ["circle"]
    assert data["roles"]["landing"] == "Landing" and data["roles"]["portcall"] == "Port call"


def test_the_sketch_tools_are_the_ones_designed():
    js = assets.text("geotools.js")
    for word in ("Distance", "Area", "Radius", "Point", "Line", "Polygon", "Circle", "Vertices", "Move"):
        assert f"word: '{word}'" in js
    for unit in ("km", "mi", "nmi"):
        assert f"['{unit}', '{unit}']" in js
    assert "GeoLink" in js and "window.HydraPick.card" in js                         # L6c: the GeoLink kinds, placed through the card (geopick.js)
    assert "GeoLink" in assets.text("geopick.js") and "/geo/site" in assets.text("geopick.js")


def test_the_new_section_lists_the_archetypes_that_draw_and_saves_through_the_draw_route(atlas):
    base, page = atlas
    data = json.loads(page.split("id=geomap-data>")[1].split("</script>")[0])
    arch = {a["id"]: a for a in data["archetypes"]}
    assert {"airfield", "border-crossing", "campus", "embassy", "military-base", "palace", "pipeline", "port", "prison", "road"} <= set(arch)
    assert arch["pipeline"]["kind"] == "line" and arch["embassy"]["kind"] == "point" and arch["port"]["kind"] == "area"
    assert all(f"n:{i}" in data["toolIcons"] for i in arch)
    js = assets.text("geotools.js")
    assert "{id: 'new', word: 'New'" in js and "window.HydraNew.card" in js
    src = re.search(r"<script src='(/a/geonew\.[0-9a-f]{8}\.js)'", page)
    assert src and page.index(src.group(1)) < page.index("/a/geotools.")
    card = assets.text("geonew.js")
    assert "/geo/draw" in card and "archetype: arch.id" in card


def test_a_new_place_of_an_archetype_is_written_and_named_back(tmp_path):
    root = make(tmp_path, [P("gp", "RealEstate", name="Glympton Park", country="gb")], name="newplace")
    from hydra.geo import draw
    out = draw.write(root, {"archetype": "airfield", "new": {"name": "Kidlington Field", "schema": "RealEstate"}, "name": "Kidlington Field",
                            "geometry": {"type": "Polygon", "coordinates": [[[-1.30, 51.83], [-1.29, 51.83], [-1.29, 51.84], [-1.30, 51.83]]]},
                            "confirm": True}, "test")
    assert out["written"] and out["body"]


def test_the_atlas_tools_open_their_card_on_the_map_not_in_the_rail():
    js, atlas_js, css = assets.text("geotools.js"), assets.text("geomap.js"), assets.text("wiki.css")
    assert "float = false" in js and "gt-card" in js and "pane: () => host" in js         # the card's host is the map's own container
    assert "map.getContainer().append(cardEl)" in js and "cardEl.hidden = !p.innerHTML.trim()" in js    # a tool with nothing to fill opens no card
    assert "classList.toggle('away')" in js and ".gt-card.away" in css                    # it steps aside for a sketch in progress
    block = css[css.index("/* B44: Atlas layers + tool card */"):]
    assert ".gt-card{position:absolute" in block and "top:50%" in block and "left:.75rem" in block and "max-content" in block
    assert "pane: () => pane" not in js                                                  # the Labels pop-up keeps the panel in its rail (no float)
    assert "float: true" in atlas_js


def test_the_layers_tab_has_one_kind_of_switch_and_the_features_tab_is_gone():
    js, py, css = assets.text("geomap.js"), geomap, assets.text("wiki.css")
    assert "type: 'checkbox'" not in js and "ly-cb" not in js and "ly-seg" not in js and "ly-tile" not in js and "draggable" not in js
    assert js.count("'aria-pressed'") >= 1 and "class: 'ly-sw'" in js and "features: false" in js
    assert not any(x in css for x in (".ly-cb", ".ly-seg", ".ly-tile", ".ly-row", ".ly-grip"))      # the obsolete controls' CSS goes with them
    assert "roads" in js and "'road-a'" in js and set(py.LAYER_ICONS) >= {"l:roads", "l:atlas", "l:none", "l:bounds"}
    assert "reference" not in json.dumps(py.model.__code__.co_names) and not hasattr(py, "_reference")
