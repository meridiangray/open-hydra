"""Drawing on the Atlas (D10): the geometry fields an archetype may carry, the starter set, the writer that turns a drawn
shape into a Feature and a GeoLink (and a new entry), redrawing a Feature's vertices, and the /geo/draw routes."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from hydra.api import mint
from hydra.shape import archetypes as A
from hydra.geo import draw, query, register
from hydra.geo.query import GeoError
from hydra.wiki import site

from test_geo import P, SQUARE, make

STARTERS = {"airfield": ("polygon", {"aeroway": "aerodrome"}), "military-base": ("polygon", {"military": "base"}),
            "campus": ("polygon", {"amenity": "university"}), "embassy": ("point", {"office": "diplomatic"}),
            "palace": ("polygon", {"historic": "palace"}), "port": ("polygon", {"harbour": "yes"}),
            "prison": ("polygon", {"amenity": "prison"}), "border-crossing": ("point", {"barrier": "border_control"}),
            "pipeline": ("line", {"man_made": "pipeline"}), "road": ("line", {"highway": "*"})}
POINT = {"type": "Point", "coordinates": [-1.38, 51.875]}
LINE = {"type": "LineString", "coordinates": [[-1.40, 51.86], [-1.38, 51.87], [-1.36, 51.89]]}
MULTI_LINE = {"type": "MultiLineString", "coordinates": [[[-1.40, 51.86], [-1.38, 51.87]], [[-1.30, 51.80], [-1.28, 51.81]]]}


@pytest.fixture(autouse=True)
def no_register(tmp_path, monkeypatch):
    home = tmp_path / "register"
    home.mkdir()
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(home))
    monkeypatch.setattr(register, "_STORE", None)


@pytest.fixture
def root(tmp_path):
    return make(tmp_path, [
        P("gp", "RealEstate", name="Glympton Park", country="gb"),
        P("emb", "PublicBody", name="Embassy of Eastland in Westland", country="el"),
        P("f1", "Feature", name="Glympton Park outline", geometry=json.dumps(SQUARE), upstream="osm:way/111"),
        P("s1", "GeoLink", entity="gp", location="f1", role="boundary"),
    ], name="draw")


def records(root):
    return {r["id"]: r for r in json.loads((root / "collections" / "geo.json").read_text(encoding="utf-8"))}


def props(r):
    return {k: v[0] if len(v) == 1 else v for k, v in r["properties"].items()}


# ---- the archetype fields ----

def test_the_starter_set_carries_geometry_and_an_osm_tag():
    defs = A.definitions(None)
    for aid, (geometry, osm) in STARTERS.items():
        assert defs[aid]["geometry"] == geometry and defs[aid]["osm"] == osm, aid
        assert defs[aid]["aspect"] and defs[aid]["colour"] and defs[aid]["icon"]
    assert defs["pipeline"]["multi"] and not defs["airfield"]["multi"]
    assert defs["settlement"]["geometry"] == "" and defs["settlement"]["osm"] == {} and not defs["settlement"]["multi"]


@pytest.mark.parametrize("extra,msg", [
    ("geometry: circle", "geometry: one of point, line, polygon"),
    ("multi: true", "only with a geometry"),
    ("osm: {aeroway: aerodrome}", "only with a geometry"),
    ("geometry: point\n  osm: aeroway", "osm: a mapping"),
    ("geometry: point\n  osm: {aeroway: ''}", "osm: a mapping"),
    ("geometry: point\n  multi: maybe", "multi: true or false"),
    ("geometry: point\n  aspect: Seat Of Power", "aspect: a role name"),
])
def test_a_bad_geometry_field_says_where(tmp_path, extra, msg):
    root = tmp_path / "a"
    (root / ".hydra" / "rules").mkdir(parents=True)
    (root / ".hydra" / "rules" / "archetypes.yaml").write_text(
        f"x:\n  schema: [RealEstate]\n  signs:\n    - {{name: x}}\n  {extra}\n", encoding="utf-8")
    with pytest.raises(A.ArchetypeError, match=msg):
        A.definitions(root)


def test_an_archive_can_define_a_geographic_archetype(tmp_path):
    root = tmp_path / "a"
    (root / ".hydra" / "rules").mkdir(parents=True)
    (root / ".hydra" / "rules" / "archetypes.yaml").write_text(
        "dock:\n  label: Dock\n  schema: [RealEstate]\n  geometry: line\n  multi: true\n  osm: {man_made: pier}\n  aspect: access\n"
        "  signs:\n    - {name: dock}\n", encoding="utf-8")
    d = A.definitions(root)["dock"]
    assert (d["geometry"], d["multi"], d["osm"], d["aspect"]) == ("line", True, {"man_made": "pier"}, "access")


def test_kinds_lists_the_archetypes_that_draw_and_the_plain_three(root):
    k = draw.kinds(root)
    ids = {a["id"] for a in k["archetypes"]}
    assert set(STARTERS) <= ids and "settlement" not in ids and "company" not in ids
    emb = next(a for a in k["archetypes"] if a["id"] == "embassy")
    assert emb["kind"] == "point" and emb["aspect"] == "seat" and emb["osm"] == ["office=diplomatic"] and emb["schema"] == "PublicBody"
    assert next(a for a in k["archetypes"] if a["id"] == "road")["osm"] == []          # highway=* names a family, not a tag
    assert [p["kind"] for p in k["plain"]] == ["point", "line", "area"]


# ---- the writer ----

def test_an_embassy_point_for_an_existing_entry_is_previewed_then_written(root):
    data = {"entity": "Embassy of Eastland in Westland", "archetype": "embassy", "geometry": POINT, "name": "Chancery"}
    pre = draw.write(root, data)
    assert pre["written"] == 0 and pre["role"] == "seat" and pre["feature"]["osmTag"] == ["office=diplomatic"]
    assert any("a point" in x for x in pre["lines"]) and not pre["primary"] or pre["primary"] is False
    assert "fea-" not in json.dumps(records(root))
    done = draw.write(root, {**data, "confirm": True}, "test")
    assert done["written"] == 2
    rec = records(root)
    fea = props(rec[done["feature_record"]])
    assert fea["precision"] == "drawn" and fea["osmTag"] == "office=diplomatic" and fea["name"] == "Chancery"
    assert json.loads(fea["geometry"]) == POINT
    sit = props(rec[done["geolink"]])
    assert sit["role"] == "seat" and sit["location"] == done["feature_record"]
    m = query.load(root)
    row = next(r for b, r in m.rows.items() if m.title(b) == "Embassy of Eastland in Westland" and r["schema"] == "PublicBody")
    assert any(s["role"] == "seat" for s in row["geolinks"])


def test_a_polygon_archetype_at_an_aspect_its_type_does_not_draw_by_makes_it_the_place_when_it_has_none(root):
    done = draw.write(root, {"entity": "Embassy of Eastland in Westland", "archetype": "airfield",
                             "geometry": SQUARE, "confirm": True}, "test")
    m = query.load(root)
    row = next(r for b, r in m.rows.items() if m.title(b) == "Embassy of Eastland in Westland" and r["schema"] == "PublicBody")
    assert [x["role"] for x in row["geolinks"]] == ["base"] and row["primary"]    # PublicBody draws by seat, jurisdiction, location
    assert props(records(root)[done["feature_record"]])["osmTag"] == "aeroway=aerodrome"


def test_an_entry_that_has_a_main_place_keeps_it(root):
    draw.write(root, {"entity": "Glympton Park", "archetype": "airfield", "geometry": SQUARE, "confirm": True}, "test")
    m = query.load(root)
    row = next(r for b, r in m.rows.items() if m.title(b) == "Glympton Park" and r["schema"] == "RealEstate")
    assert [x["role"] for x in row["primary"]] == ["boundary"]
    assert len(row["geolinks"]) >= 2


def test_a_new_entry_of_the_archetypes_schema_is_drawn_as_a_point_by_default(root):
    pre = draw.write(root, {"new": {"name": "Test-only Crossing"}, "archetype": "border-crossing", "geometry": POINT})
    assert pre["entity"] == {"new": True, "name": "Test-only Crossing", "schema": "RealEstate"} and pre["written"] == 0
    done = draw.write(root, {"new": {"name": "Test-only Crossing"}, "archetype": "border-crossing", "geometry": POINT, "confirm": True})
    m = query.load(root)
    b, row = next((b, r) for b, r in m.rows.items() if m.title(b) == "Test-only Crossing" and r["schema"] == "RealEstate")
    assert row["primary"] and [x["role"] for x in row["geolinks"]] == ["location"]
    assert [shape for _, g in m.geometries(b) for shape in [g["type"]]] == ["Point"]
    assert done["written"] == 2 and done["feature_record"].startswith("fea-")


def test_a_new_entry_takes_a_minted_id_of_its_own_schema_and_confirming_it_again_writes_it_once(root):
    data = {"new": {"name": "Test-only Envoy", "schema": "Person"}, "kind": "point", "geometry": POINT, "confirm": True}
    draw.write(root, data)
    people = [i for i, r in records(root).items() if r["schema"] == "Person"]
    assert len(people) == 1 and people[0].startswith("per-") and mint.is_minted(people[0])     # a Person's code, not `ent-`
    draw.write(root, data)                                                                      # the same drawing again
    assert [i for i, r in records(root).items() if r["schema"] == "Person"] == people
    draw.write(root, {**data, "geometry": {"type": "Point", "coordinates": [-1.2, 51.7]}})        # elsewhere: another entry
    assert len([i for i, r in records(root).items() if r["schema"] == "Person"]) == 2


def test_a_plain_draw_takes_the_kind_and_allows_several(root):
    done = draw.write(root, {"new": {"name": "Test-only Track"}, "kind": "line", "geometry": MULTI_LINE, "confirm": True})
    rec = records(root)[done["feature_record"]]
    assert json.loads(props(rec)["geometry"])["type"] == "MultiLineString" and "osmTag" not in rec["properties"]
    ent = next(r for r in records(root).values() if props(r).get("name") == "Test-only Track" and r["schema"] != "Feature")
    assert ent["schema"] == "Asset"


@pytest.mark.parametrize("data,msg", [
    ({"entity": "Glympton Park", "archetype": "embassy", "geometry": SQUARE}, "draw a point"),
    ({"entity": "Glympton Park", "archetype": "airfield", "geometry": {"type": "MultiPolygon", "coordinates": [SQUARE["coordinates"], SQUARE["coordinates"]]}}, "one area"),
    ({"entity": "Glympton Park", "archetype": "nonesuch", "geometry": POINT}, "no archetype"),
    ({"entity": "Glympton Park", "archetype": "settlement", "geometry": POINT}, "carries no geometry"),
    ({"entity": "Glympton Park", "geometry": POINT}, "say what is drawn"),
    ({"entity": "Glympton Park", "kind": "point", "geometry": {"type": "Point", "coordinates": [-1.38, 95]}}, "geometry"),
    ({"entity": "Glympton Park", "kind": "point", "geometry": POINT, "aspect": "nonesuch"}, "not a role"),
    ({"new": {"name": ""}, "kind": "point", "geometry": POINT}, "needs a name"),
    ({"new": {"name": "X", "schema": "Document"}, "kind": "point", "geometry": POINT}, "not a kind of entry"),
    ({"kind": "point", "geometry": POINT}, "give the entry"),
    ({"entity": "Glympton Park", "new": {"name": "X"}, "kind": "point", "geometry": POINT}, "not both"),
    ({"entity": "Nobody At All", "kind": "point", "geometry": POINT}, "no entity"),
])
def test_a_drawing_that_cannot_be_kept_says_why(root, data, msg):
    with pytest.raises(GeoError, match=msg):
        draw.write(root, {**data, "confirm": True})
    assert "fea-" not in json.dumps(records(root))


def test_a_role_that_does_not_take_the_shape_is_a_warning(root):
    pre = draw.write(root, {"entity": "Glympton Park", "kind": "line", "geometry": LINE, "aspect": "seat"})
    assert pre["warnings"] and "seat takes" in pre["warnings"][0]


def test_redrawing_replaces_the_geometry_and_keeps_the_old_in_history(root):
    from hydra.archive.history import store as history
    m = query.load(root)
    fb = next(b for b, r in m.rows.items() if r["schema"] == "Feature")
    moved = json.loads(json.dumps(SQUARE))
    moved["coordinates"][0][0] = [-1.41, 51.85]
    moved["coordinates"][0][-1] = [-1.41, 51.85]
    pre = draw.edit(root, fb, moved)
    assert pre["written"] == 0 and pre["before"]["points"] == pre["after"]["points"] == 5
    assert json.loads(props(records(root)["f1"])["geometry"]) == SQUARE
    out = draw.edit(root, fb, moved, confirm=True, who="test")
    got = props(records(root)["f1"])
    assert out["written"] == 1 and got["precision"] == "drawn" and got["upstream"] == "osm:way/111"
    assert json.loads(got["geometry"])["coordinates"][0][0] == [-1.41, 51.85]
    assert history.log(root)[0]["author"] == "test"
    assert len(records(root)) == 4                                               # the same Feature, not a second one


def test_redrawing_must_keep_the_kind_and_refuses_what_is_not_drawn_here(root):
    m = query.load(root)
    fb = next(b for b, r in m.rows.items() if r["schema"] == "Feature")
    with pytest.raises(GeoError, match="draw a area|draw an? area"):
        draw.edit(root, fb, POINT)
    gp = next(b for b, r in m.rows.items() if r["schema"] == "RealEstate")
    with pytest.raises(GeoError, match="holds no geometry of its own"):
        draw.edit(root, gp, SQUARE)


# ---- the routes ----

@pytest.fixture
def server(root):
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(method, path, data=None, header=True):
        req = urllib.request.Request(url + path, json.dumps(data).encode() if data is not None else None,
                                     {"Content-Type": "application/json", **({"X-Hydra-Review": "1"} if header else {})}, method=method)
        try:
            r = urllib.request.urlopen(req)
            return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    yield call
    httpd.shutdown()
    httpd.server_close()


def test_the_draw_route_previews_then_writes_and_the_wiki_sees_it(server, root):
    call = server
    body = {"entity": "Embassy of Eastland in Westland", "archetype": "embassy", "geometry": POINT}
    code, out = call("POST", "/geo/draw", body)
    assert code == 200 and json.loads(out)["lines"] and "fea-" not in json.dumps(records(root))
    code, out = call("POST", "/geo/draw", {**body, "confirm": True})
    assert code == 200 and json.loads(out)["written"] == 2
    code, page = call("GET", "/atlas")
    assert code == 200 and b'"f":"' not in page or b'"f"' in page                 # the shape can be redrawn only when it is a Feature of its own
    assert b'id=map-add' not in page and b'/geo/vendor/terra-draw.mjs' in page and b'importmap' in page


def test_the_draw_route_refuses_what_the_card_refuses(server, root):
    call = server
    assert call("POST", "/geo/draw", {"kind": "point", "geometry": POINT}, header=False)[0] == 403
    code, out = call("POST", "/geo/draw", {"entity": "Glympton Park", "archetype": "embassy", "geometry": SQUARE})
    assert code == 400 and "draw a point" in json.loads(out)["error"]
    assert call("POST", "/geo/redraw", {"feature": "Glympton Park", "geometry": SQUARE})[0] == 400


def test_the_redraw_route_and_the_entries_search(server, root):
    call = server
    m = query.load(root)
    fb = next(b for b, r in m.rows.items() if r["schema"] == "Feature")
    moved = json.loads(json.dumps(SQUARE))
    moved["coordinates"][0][1] = [-1.35, 51.85]
    code, out = call("POST", "/geo/redraw", {"feature": fb, "geometry": moved, "confirm": True})
    assert code == 200 and json.loads(out)["written"] == 1
    code, out = call("GET", "/geo/entries?q=glympton")
    hits = json.loads(out)
    assert code == 200 and [h["t"] for h in hits] == ["Glympton Park"] and hits[0]["s"] == "RealEstate"    # never the Feature
    assert json.loads(call("GET", "/geo/entries?q=")[1]) == []
    assert call("GET", "/geo/geodraw.js")[0] == 404          # served only at its content-hashed address (/a/geodraw.<hash>.js)


def test_the_atlas_marks_the_shapes_that_can_be_redrawn(server, root):
    code, page = server("GET", "/atlas")
    data = json.loads(page.split(b"id=geomap-data>")[1].split(b"</script>")[0])
    fs = [f["properties"] for f in data["features"]["features"]]
    assert any(p.get("f") for p in fs) and data["draw"]["archetypes"]


def test_a_new_entry_in_a_scoped_archive_is_named_in_the_scope_so_it_is_on_the_atlas(tmp_path):
    root = make(tmp_path, [P("gp", "RealEstate", name="Glympton Park", country="gb")], name="scoped")
    (root / ".hydra" / "rules").mkdir(parents=True, exist_ok=True)
    (root / ".hydra" / "rules" / "scope.yaml").write_text("seeds:\n  entities: [Glympton Park]\n", encoding="utf-8")
    pre = draw.write(root, {"new": {"name": "Test-only Hangar"}, "kind": "point", "geometry": POINT})
    assert "added to the scope" in pre["lines"][0]
    draw.write(root, {"new": {"name": "Test-only Hangar"}, "kind": "point", "geometry": POINT, "confirm": True})
    assert "include" in (root / ".hydra" / "rules" / "scope.yaml").read_text(encoding="utf-8")
    m = query.load(root)
    row = next(r for b, r in m.rows.items() if m.title(b) == "Test-only Hangar" and r["schema"] == "RealEstate")
    assert row["in_scope"] and row["primary"]


@pytest.mark.parametrize("km2,text", [(0.00005, "50 m²"), (0.0042, "4,200 m²"), (0.01, "1 ha"), (0.123456, "12.3 ha"),
                                      (654.77042, "655 km²"), (99.9, "9,990 ha"), (65477.04, "65,500 km²")])
def test_an_area_reads_in_m2_ha_or_km2(km2, text):
    from hydra.geo import shapes
    assert shapes.area_text(km2) == text


# ---- Move on a place that is not the entry's own Feature (G2) ----

@pytest.fixture
def pointed(tmp_path):
    return make(tmp_path, [P("ph", "RealEstate", name="Point House", latitude="51.875", longitude="-1.38"),
                           P("gp", "RealEstate", name="Glympton Park", country="gb"),
                           P("f1", "Feature", name="Glympton Park outline", geometry=json.dumps(SQUARE), upstream="osm:way/111"),
                           P("s1", "GeoLink", entity="gp", location="f1", role="boundary")], name="pointed")


def test_moving_a_source_point_gives_the_entry_its_own_point_and_keeps_the_old_in_history(pointed):
    root = pointed
    m = query.load(root)
    ph = next(b for b, r in m.rows.items() if m.title(b) == "Point House" and r["schema"] == "RealEstate")
    assert (m.rows[ph].get("primary") or [{}])[0].get("location") == ph
    data = {"entity": ph, "kind": "point", "geometry": POINT, "aspect": "location", "move": True, "from": ph}
    pre = draw.write(root, data)
    assert pre["written"] == 0 and pre["primary"] and any("gets its own point here" in x for x in pre["lines"])
    assert "fea-" not in json.dumps(records(root))
    done = draw.write(root, {**data, "confirm": True}, "test")
    m = query.load(root)
    prim = m.rows[ph]["primary"]
    assert len(prim) == 1 and prim[0]["location"] != ph and m.own[prim[0]["location"]] == POINT


def test_moving_refuses_a_geolink_that_is_not_the_entrys_and_a_new_entry(pointed):
    root = pointed
    m = query.load(root)
    ph = next(b for b, r in m.rows.items() if m.title(b) == "Point House" and r["schema"] == "RealEstate")
    with pytest.raises(GeoError, match="not this entry's"):
        draw.write(root, {"entity": ph, "kind": "point", "geometry": POINT, "move": True, "replace": "sit-nope"})
    with pytest.raises(GeoError, match="existing entry"):
        draw.write(root, {"new": {"name": "X"}, "kind": "point", "geometry": POINT, "move": True})


def test_the_atlas_says_what_move_does_with_each_place(pointed):
    from hydra.wiki.views import geomap
    m = query.load(pointed)
    assert geomap._movable(POINT, {"via": "register", "shape": "point"}, False) == "pt"
    assert geomap._movable(SQUARE, {"via": "register", "shape": "area"}, False) is None
    assert geomap._movable(SQUARE, {"via": "geometry"}, True) == "own"
    assert geomap._movable(SQUARE, {"via": "geometry"}, False) == "copy"
    assert geomap._movable(POINT, {"via": "coordinates", "precision": "approximate"}, True) == "pt"
    assert m
