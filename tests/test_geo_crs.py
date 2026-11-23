"""New geo data in another projection is converted to lon/lat on the way in (hydra/geo/crs.py)."""
import gzip
import json
import math

import pytest

from hydra.geo import crs, register, shapes

A = crs.A


def named(epsg):
    return {"type": "name", "properties": {"name": f"urn:ogc:def:crs:EPSG::{epsg}"}}


def merc(lon, lat):
    return [A * math.radians(lon), A * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))]


def test_web_mercator_point_is_converted():
    g, bad = shapes.parse({"type": "Point", "coordinates": merc(43.0, 36.86), "crs": named(3857)})
    assert bad == "" and g["coordinates"] == pytest.approx([43.0, 36.86], abs=1e-6)


def test_utm_on_the_central_meridian_lands_on_it():
    # zone 38N's central meridian is 45 E; the equator is northing 0
    g, note = crs.to_lonlat({"type": "Point", "coordinates": [500000, 0], "crs": named(32638)})
    assert g["coordinates"] == pytest.approx([45.0, 0.0], abs=1e-7) and "UTM zone 38N" in note
    g, _ = crs.to_lonlat({"type": "Point", "coordinates": [500000, 10000000], "crs": named(32738)})
    assert g["coordinates"] == pytest.approx([45.0, 0.0], abs=1e-7)


def test_a_feature_collection_is_converted_feature_by_feature():
    ring = [merc(42, 36), merc(43, 36), merc(43, 37), merc(42, 36)]
    fc = {"type": "FeatureCollection", "crs": named(900913),
          "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}]}
    out, note = crs.to_lonlat(fc)
    assert "crs" not in out and note
    assert out["features"][0]["geometry"]["coordinates"][0][1] == pytest.approx([43, 36], abs=1e-6)


def test_lon_lat_and_crs84_pass_through_and_lose_the_member():
    for name in ("urn:ogc:def:crs:OGC:1.3:CRS84", "EPSG:4326"):
        g, bad = shapes.parse({"type": "Point", "coordinates": [43, 36], "crs": {"type": "name", "properties": {"name": name}}})
        assert bad == "" and g == {"type": "Point", "coordinates": [43, 36]}


def test_a_projection_hydra_cannot_convert_is_refused_by_name():
    g, bad = shapes.parse({"type": "Point", "coordinates": [650000, 6860000], "crs": named(2154)})
    assert g is None and "EPSG 2154" in bad


def test_undeclared_metres_are_refused_with_the_likely_cause():
    g, bad = shapes.parse({"type": "Point", "coordinates": [410000, 4000000]})
    assert g is None and "metres in a projection" in bad


def test_a_layer_file_in_web_mercator_loads_in_lon_lat(tmp_path):
    doc = {"type": "FeatureCollection", "crs": named(3857), "layer": "x", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": merc(44.0, 36.2)},
         "properties": {"key": "t:1", "name": "Erbil", "level": "city"}}]}
    f = tmp_path / "x.json.gz"
    f.write_bytes(gzip.compress(json.dumps(doc).encode()))
    lay = register.Layer("x", doc, f, False)
    assert lay.entries[0]["g"]["coordinates"] == pytest.approx([44.0, 36.2], abs=1e-6)
    assert "crs" not in lay.meta
