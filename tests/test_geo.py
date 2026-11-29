"""Geo: places, geometries and geolinks (hydra.geo) — the schema in the archive's own machinery, the build's
located output, writing geolinks and primary choices, and asking where things are."""
import atexit
import json
import math
import shutil

import pytest

from hydra.archive import layout, resources
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.geo import bind, located, query, shapes
from hydra.geo.query import GeoError
from hydra.universe import layer

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
SQUARE = {"type": "Polygon", "coordinates": [[[-1.40, 51.86], [-1.36, 51.86], [-1.36, 51.89], [-1.40, 51.89], [-1.40, 51.86]]]}


def build(root):
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0


_BUILT: dict = {}


def make(tmp_path, records, name="geo", scope=None):
    """A built archive of `records`. Each distinct archive is built once per process and copied for each test (a
    build costs ~2 s, a copy ~0.1 s); every test still gets its own copy to write in."""
    import tempfile
    from pathlib import Path
    key = json.dumps([records, name, scope], sort_keys=True, default=str)
    if key not in _BUILT:
        holder = tempfile.mkdtemp(prefix="geo-built-")
        atexit.register(shutil.rmtree, holder, True)
        src = Path(holder) / name
        hinit.create(src, name=name, prefix="g")
        (src / "collections" / "geo.json").write_text(json.dumps(records), encoding="utf-8")
        if scope is not None:
            (src / layout.SCOPE).write_text(scope, encoding="utf-8")
        build(src)
        _BUILT[key] = src
    root = tmp_path / name
    shutil.copytree(_BUILT[key], root)
    return root


def pages(root):
    return {p["title"] + "|" + p["schema"]: p for p in layer.read_parsed(root, "pages.jsonl")}


def rows(root):
    m = query.load(root)
    return {m.title(b) + "|" + r["schema"]: r for b, r in m.rows.items()}


@pytest.fixture
def estate(tmp_path):
    return make(tmp_path, [
        P("gp", "RealEstate", name="Glympton Park", country="gb"),
        P("gh", "RealEstate", name="Glympton House", parent="gp"),
        P("bandar", "Person", name="Bandar bin Sultan", wikidataId="Q123"),
        P("own", "Ownership", owner="bandar", asset="gp", startDate="1992", endDate="2021"),
        P("f1", "Feature", name="Glympton Park", geometry=json.dumps(SQUARE), upstream="osm:way/111"),
        P("f1b", "Feature", name="estate outline", upstream="osm:way/111"),
        P("f2", "Feature", name="Glympton House", latitude="51.875", longitude="-1.38"),
        P("vil", "Place", name="Glympton", placeType="village", country="gb"),
        P("uk", "Place", name="United Kingdom", placeType="country", upstream="iso3166:GB"),
        P("s1", "GeoLink", entity="gp", location="f1", role="boundary"),
        P("s2", "GeoLink", entity="gh", location="f2", role="footprint"),
        P("s3", "GeoLink", entity="gp", location="vil", role="location"),
        P("addr", "Address", full="768 Fifth Avenue", latitude="40.764", longitude="-73.974"),
        P("plaza", "RealEstate", name="Plaza Hotel", addressEntity="addr", country="us"),
        P("co", "Company", name="Plaza Holdings", addressEntity="addr"),
    ])


# ---- shapes --------------------------------------------------------------------------------------

def test_shapes_measure_on_the_sphere():
    assert shapes.distance_km([-0.1276, 51.5072], [-74.006, 40.7128]) == pytest.approx(5570, rel=0.01)  # London–NYC
    a = shapes.area_km2(SQUARE)
    assert a == pytest.approx(0.04 * 111.32 * math.cos(math.radians(51.875)) * 0.03 * 111.2, rel=0.01)
    assert shapes.centroid(SQUARE) == pytest.approx([-1.38, 51.875])
    assert shapes.contains(SQUARE, [-1.38, 51.875]) and not shapes.contains(SQUARE, [-1.30, 51.875])
    holed = {"type": "Polygon", "coordinates": [SQUARE["coordinates"][0],
                                                 [[-1.39, 51.87], [-1.37, 51.87], [-1.37, 51.88], [-1.39, 51.88], [-1.39, 51.87]]]}
    assert not shapes.contains(holed, [-1.38, 51.875]) and shapes.area_km2(holed) < a
    assert shapes.nearest_km([-1.38, 51.875], SQUARE) == 0
    assert shapes.nearest_km([-1.30, 51.875], SQUARE) == pytest.approx(0.06 * 111.32 * math.cos(math.radians(51.875)) - 0.0, rel=0.4)
    c = shapes.circle([-1.38, 51.875], 1000)
    assert shapes.area_km2(c) == pytest.approx(math.pi, rel=0.01)


def test_shapes_say_what_is_wrong():
    assert shapes.problems({"type": "Point", "coordinates": [51.5, -0.1]}) == []         # valid, if the wrong way round
    assert "lat, lon" in shapes.problems({"type": "Point", "coordinates": [21.5, 139.2]})[0] or \
        shapes.looks_swapped({"type": "Point", "coordinates": [21.5, 139.2]})
    assert "not closed" in shapes.problems({"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1]]]})[0]
    assert "crosses itself" in shapes.problems(
        {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]]})[0]
    assert "GeometryCollection" in shapes.problems({"type": "GeometryCollection", "geometries": []})[0]
    assert shapes.parse("not json")[0] is None
    assert shapes.point(0, 0) is None and shapes.point(91, 0) is None
    cw = {"type": "Polygon", "coordinates": [list(reversed(SQUARE["coordinates"][0]))]}
    assert shapes.fix(cw)["coordinates"] == SQUARE["coordinates"]                      # RFC 7946: outer ring CCW
    wiggly = {"type": "LineString", "coordinates": [[0, 0], [0.5, 0.000001], [1, 0]]}
    assert len(shapes.simplify(wiggly, 10)["coordinates"]) == 2


# ---- the schema in the archive's machinery ------------------------------------------------------

def test_features_merge_by_osm_key_never_by_name(estate):
    pg = pages(estate)
    feats = [k for k in pg if k.endswith("|Feature")]
    assert len(feats) == 2                                     # f1 + f1b are one Feature (osm:way/111); f2 another
    assert "Glympton House|RealEstate" in pg and "Glympton Park|RealEstate" in pg   # never merged with their shapes


def test_places_and_geometries_are_context_unless_named(estate, tmp_path):
    pg = pages(estate)
    assert not pg["Glympton|Place"]["scope"]["in"]
    assert not next(p for k, p in pg.items() if k.endswith("|Feature"))["scope"]["in"]
    assert pg["Glympton Park|RealEstate"]["scope"]["in"]
    listed = make(tmp_path, [P("vil", "Place", name="Glympton")], name="listed", scope="context: []\n")
    assert pages(listed)["Glympton|Place"]["scope"]["in"]


def test_a_geolink_never_places_an_entity_under_its_shape(estate):
    pg = pages(estate)
    gp = pg["Glympton Park|RealEstate"]
    feature_bodies = {p["body"] for k, p in pg.items() if k.endswith(("|Feature", "|Place"))}
    assert not set(gp.get("parents") or ()) & feature_bodies


def test_defaults_restore_geo_installs_it_in_an_older_archive(tmp_path):
    root = tmp_path / "old"
    hinit.create(root, name="old", prefix="o")
    for rel in resources.DEFAULTS["geo"]:
        (root / rel).unlink()
    assert resources.default_state(root, "geo")["state"] == "missing"
    assert cli(["defaults", "restore", str(root), "geo", "--yes"]) == 0
    assert all((root / rel).is_file() for rel in resources.DEFAULTS["geo"])


# ---- the located build --------------------------------------------------------------------------

def test_located_rows_read_geolinks_and_existing_fields(estate):
    r = rows(estate)
    gp = r["Glympton Park|RealEstate"]
    assert gp["how"] == "inferred" and [p["role"] for p in gp["primary"]] == ["boundary"]
    assert gp["centroid"] == pytest.approx([-1.38, 51.875]) and gp["countries"] == ["gb"]
    assert [x["title"] for x in gp["members"]] == ["Glympton House"]                  # RealEstate.parent rolls up
    plaza = r["Plaza Hotel|RealEstate"]
    assert plaza["primary"][0]["via"] == "address" and plaza["centroid"] == [-73.974, 40.764]
    assert r["Plaza Holdings|Company"]["primary"][0]["role"] == "seat"                # a company's address is its seat
    bandar = r["Bandar bin Sultan|Person"]
    assert not bandar["primary"] and bandar["reach"][0]["title"] == "Glympton Park"
    assert (bandar["reach"][0]["from"], bandar["reach"][0]["to"]) == ("1992", "2021")
    country = [s for s in gp["geolinks"] if s["role"] == "country"]
    assert country and country[0]["title"] == "United Kingdom" and not country[0]["primary"]   # context, never primary


def test_findings_say_what_is_wrong_or_missing(estate):
    codes = {(f["code"], f.get("title")) for f in query.load(estate).findings}
    assert ("geo.role-shape", "Glympton House") in codes                  # a footprint is an area, f2 is a point
    assert ("geo.no-geometry", "Glympton Park") in codes                  # linked to a village with no geometry


def test_a_geometry_holding_a_qid_is_an_error_and_bad_geometry_is_reported(tmp_path):
    root = make(tmp_path, [P("f", "Feature", name="statue", upstream="wikidata:Q42",
                             geometry=json.dumps({"type": "Point", "coordinates": [0.1, 51.5]})),
                           P("g", "Feature", name="broken", geometry="{not json"),
                           P("x", "RealEstate", name="X"), P("s", "GeoLink", entity="x", location="f", role="lair")])
    codes = {f["code"] for f in query.load(root).findings}
    assert {"geo.feature-key", "geo.invalid", "geo.unknown-role"} <= codes


def test_output_is_deterministic(estate):
    d = estate / layout.GEO_PARSED
    first = {f.name: f.read_bytes() for f in d.iterdir()}
    build(estate)
    assert {f.name: f.read_bytes() for f in d.iterdir()} == first


# ---- writing ------------------------------------------------------------------------------------

def test_site_previews_then_writes_and_is_idempotent(estate):
    item = {"entity": "Glympton House", "role": "footprint",
            "location": {"bbox": [-1.3815, 51.8745, -1.3785, 51.8758]}}
    pre = bind.site(estate, [item])
    assert pre["written"] == 0 and not pre["errors"] and len(pre["records"]) == 2
    assert not (estate / "collections" / "geo.json").read_text(encoding="utf-8").count("fea-")
    done = bind.site(estate, [item], confirm=True)
    assert done["written"] == 2 and done["snapshot"]
    r = rows(estate)["Glympton House|RealEstate"]
    assert {p["role"] for p in r["primary"]} == {"footprint"} and len(r["primary"]) == 2   # both footprints
    again = bind.site(estate, [item], confirm=True)
    stored = json.loads((estate / "collections" / "geo.json").read_text(encoding="utf-8"))
    assert sum(1 for x in stored if x["id"] == again["records"][0]["id"]) == 1         # replaced, not doubled


def test_site_refuses_what_it_cannot_place(estate):
    bad = bind.site(estate, [{"entity": "Glympton Park", "location": {"point": [51.875, -91]}},
                             {"entity": "Nobody", "location": {"place": "Glympton"}},
                             {"entity": "Glympton Park", "location": {"osm": "way/999"}}])
    errs = [e["error"] for e in bad["errors"]]
    assert len(errs) == 3 and "no entity 'Nobody'" in errs[1] and "fetch" in errs[2]


def test_primary_is_chosen_as_a_verdict_and_auto_puts_the_order_back(estate):
    m = query.load(estate)
    gp = m.resolve("Glympton Park", "entity")
    with pytest.raises(GeoError, match="no geometry"):
        bind.set_primary(estate, "Glympton Park", ["Glympton"])                         # the village has no shape
    feat = next(b for b, p in m.pages.items() if p["schema"] == "Feature" and p["title"] == "Glympton House")
    pre = bind.set_primary(estate, "Glympton Park", [feat])
    assert pre["next"] and gp not in located.chosen(estate)                            # a preview writes nothing
    done = bind.set_primary(estate, "Glympton Park", [feat], confirm=True)
    assert done["how_after"] == "chosen" and done["primary_after"][0]["location"] == feat and "warning" in done
    assert located.chosen(estate)[gp] == [feat]
    assert cli(["answer", str(estate), located.choice_key(gp), "auto"]) == 0           # the answer command, too
    assert gp not in located.chosen(estate)
    assert rows(estate)["Glympton Park|RealEstate"]["how"] == "inferred"


def test_edit_and_remove_a_geolink(estate):
    out = bind.edit_geolink(estate, "g:s3", {"role": "label"}, confirm=True)
    assert out["after"]["role"] == ["label"]
    gone = bind.edit_geolink(estate, "s3", {"remove": True}, confirm=True)
    assert gone["written"] and not any(s["role"] == "label" for s in rows(estate)["Glympton Park|RealEstate"]["geolinks"])


def test_transform_makes_a_new_geometry_or_replaces_one(estate):
    m = query.load(estate)
    outline = next(b for b, p in m.pages.items() if p["schema"] == "Feature" and m.own.get(b, {}).get("type") == "Polygon")
    pt = bind.transform(estate, outline, "to_point", as_="new", confirm=True)
    assert pt["after"]["points"] == 1 and pt["new_feature"]
    with pytest.raises(GeoError):
        bind.transform(estate, "Glympton Park", "to_point")        # a RealEstate is not a geometry
    house = next(b for b, p in m.pages.items() if p["schema"] == "Feature" and p["title"] == "Glympton House")
    c = bind.transform(estate, house, "circle", {"metres": 200}, confirm=True)
    assert c["after"]["points"] == 49
    assert query.load(estate).rows[house]["own"]["precision"] == "approximate"


# ---- asking -------------------------------------------------------------------------------------

def test_query_within_near_containing_and_measure(estate):
    within = query.query(estate, within={"bbox": [-1.5, 51.8, -1.3, 51.9]})
    assert {h["title"] for h in within["results"]} == {"Glympton Park", "Glympton House"}
    near = query.query(estate, near={"point": [-73.97, 40.76], "km": 5})
    assert {"Plaza Hotel", "Plaza Holdings"} <= {h["title"] for h in near["results"]}
    assert all(h["km"] < 5 for h in near["results"]) and near["results"] == sorted(near["results"], key=lambda h: h["km"])
    around = query.query(estate, near={"entity": "Glympton Park", "km": 2})
    assert "Glympton Park" not in {h["title"] for h in around["results"]}               # not its own answer
    holding = query.query(estate, containing={"point": [-1.38, 51.875]})
    assert "Glympton Park" in {h["title"] for h in holding["results"]}
    assert query.measure(estate, "Glympton Park", "Plaza Hotel")["km_centres"] == pytest.approx(5470, rel=0.01)
    assert query.measure(estate, "Glympton Park")["area_ha"] == pytest.approx(916, rel=0.01)
    with pytest.raises(GeoError, match="one of"):
        query.query(estate)


def test_locate_by_date(estate):
    assert query.locate(estate, "Bandar bin Sultan", as_of="2000")["reach"]
    assert not query.locate(estate, "Bandar bin Sultan", as_of="1980")["reach"]
    assert query.locate(estate, "wikidata:Q123")["entity"]["title"] == "Bandar bin Sultan"


def test_cli_geo(estate, capsys):
    assert cli(["geo", "list", str(estate)]) == 0
    assert "entries placed" in capsys.readouterr().out
    assert cli(["geo", "locate", str(estate), "Glympton Park"]) == 0
    assert json.loads(capsys.readouterr().out)["primary"][0]["role"] == "boundary"
    assert cli(["geo", "site", str(estate), "Plaza Hotel", "--point=-73.9743,40.7645", "--role", "footprint"]) == 0
    assert "nothing written" in capsys.readouterr().out
