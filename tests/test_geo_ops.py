"""geo/ops.py: shifting a shape, moving and deleting a drawn Feature, summarising by country (no network)."""
import json

import pytest

from hydra.geo import ops, query, register, shapes
from hydra.geo.query import GeoError

from test_geo import P, SQUARE, make


@pytest.fixture(autouse=True)
def no_register(tmp_path, monkeypatch):
    home = tmp_path / "register"
    home.mkdir()
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(home))
    monkeypatch.setattr(register, "_STORE", None)


@pytest.fixture
def root(tmp_path):
    return make(tmp_path, [P("gp", "RealEstate", name="Glympton Park", country="gb"),
                           P("f1", "Feature", name="Glympton Park outline", geometry=json.dumps(SQUARE)),
                           P("s1", "GeoLink", entity="gp", location="f1", role="boundary")], name="ops")


def test_shift_moves_every_vertex_by_metres():
    g = shapes.shift(SQUARE, 0, 1000)
    assert shapes.centroid(g)[1] - shapes.centroid(SQUARE)[1] == pytest.approx(1000 / 111320, rel=0.01)
    assert shapes.centroid(g)[0] == pytest.approx(shapes.centroid(SQUARE)[0])
    east = shapes.shift({"type": "Point", "coordinates": [0, 60]}, 1000, 0)
    assert east["coordinates"][0] == pytest.approx(1000 / (111320 * 0.5), rel=0.01)


def test_move_asks_for_one_thing_and_one_shape(root):
    with pytest.raises(GeoError, match="not both"):
        ops.move(root, entity="gp", feature="f1", delta_m=[0, 1])
    with pytest.raises(GeoError, match="geometry"):
        ops.move(root, entity="gp")


def test_delete_refuses_a_feature_read_from_a_source(root):
    m = query.load(root)
    fb = next(b for b, p in m.pages.items() if p["schema"] == "Feature")
    out = ops.delete(root, fb)                                       # a drawn (geometry) Feature: previewed
    assert out["written"] == 0 and out["geolinks"][0]["title"] == "Glympton Park"
    with pytest.raises(GeoError, match="by country|country, admin1"):
        ops.summarize(root, "planet")
