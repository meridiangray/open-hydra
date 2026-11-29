"""packages/eez/build.py: the maritime-boundary layer and its manifest, on a small cached WFS answer (no network)."""
import gzip
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from hydra.geo import atlasstyle, register
from hydra.machine import packages

SRC = Path(__file__).resolve().parents[1] / "packages" / "eez" / "build.py"
spec = importlib.util.spec_from_file_location("eez_build", SRC)
eb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eb)


def feat(i, name, kind, coords):
    return {"type": "Feature", "id": f"eez_boundaries.{i}", "geometry": {"type": "MultiLineString", "coordinates": coords},
            "properties": {"line_id": i, "line_name": name, "line_type": kind, "territory1": "A", "territory2": "B"}}


@pytest.fixture
def cache(tmp_path):
    c = tmp_path / "cache"
    c.mkdir()
    dense = [[10 + k * 0.01, 20 + 0.00001 * (k % 2)] for k in range(200)]          # a long, nearly straight line
    fs = [feat(1, "A - B", "Treaty", [dense]),
          feat(2, "A - C", "Median line", [[[0, 0], [1, 1]], [[2, 2], [3, 2.5]]]),
          feat(3, "A baseline", "Straight baseline", [[[5, 5], [6, 6]]]),
          feat(4, "A land", "Connection line", [[[7, 7], [8, 8]]]),
          feat(5, "dot", "Treaty", [[[1, 1], [1, 1]]])]                              # collapses to one point: dropped
    (c / "eez_boundaries.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": fs}), encoding="utf-8")
    (c / "caps.xml").write_text("<x/>", encoding="utf-8")
    (c / "fetch.json").write_text(json.dumps({"url": eb.DATA_URL, "layer": eb.LAYER, "title": "t", "fetched": "2026-11-28", "sha256": "0", "bytes": 1}), encoding="utf-8")
    return c


def test_baselines_leave_and_lines_simplify(cache):
    lines, n = eb.read_lines(cache / "eez_boundaries.geojson")
    assert [x["name"] for x in lines] == ["A - B", "A - C"]
    assert n["features"] == 5 and n["kept"] == 2 and n["after"] < n["before"]
    assert len(lines[0]["g"]["coordinates"]) == 2                                   # the nearly straight line keeps its ends
    assert lines[1]["g"]["type"] == "MultiLineString" and lines[0]["key"] == "marineregions:boundary-1"
    assert lines[0]["placeType"] == "treaty" and lines[0]["level"] == "eez"


def test_build_writes_a_valid_package_the_register_reads(cache, tmp_path):
    pkg = eb.build(cache, tmp_path / "out", say=lambda *_: None)
    assert pkg.name == "hydra-eez-2023.10.25.hydrapkg"
    doc, _, files = packages.read_zip(pkg.read_bytes())
    assert packages.problems(doc) == []
    assert doc["name"] == "hydra/eez" and doc["title"] == "Exclusive Economic Zones" and doc["category"] == "reference-layers"
    assert doc["licence"] == ["CC-BY-4.0"] and doc["tags"] == ["map", "boundaries", "atlas"]
    assert doc["provides"]["geo"] == [{"layer": "eez", "file": "geo/eez.json.gz"}]
    assert doc["attribution"].startswith("Flanders Marine Institute (2026): MarineRegions.org. Available online at www.marineregions.org. Consulted on 2026-11-28.")
    layer = json.loads(gzip.decompress(files["geo/eez.json.gz"]))
    assert layer["licence"] == "CC BY 4.0" and layer["layer"] == "eez" and len(layer["features"]) == 2
    lay = register.Layer("eez", layer, tmp_path / "eez.json.gz", False)
    assert lay.meta["label"] == "Exclusive Economic Zone boundaries" and len(lay.entries) == 2


def test_ship_lists_the_package_in_an_index(cache, tmp_path):
    pkg = eb.build(cache, tmp_path / "out", say=lambda *_: None)
    reg = tmp_path / "reg"
    reg.mkdir()
    (reg / "index.yaml").write_text("packages:\n- name: other/one\n  version: 1.0.0\n  path: x.hydrapkg\n", encoding="utf-8")
    eb.ship(pkg, reg, say=lambda *_: None)
    eb.ship(pkg, reg, say=lambda *_: None)                                          # again: replaced, not repeated
    rows = yaml.safe_load((reg / "index.yaml").read_text(encoding="utf-8"))["packages"]
    assert [r["name"] for r in rows] == ["other/one", "hydra/eez"]
    assert rows[1]["path"] == pkg.name and rows[1]["category"] == "reference-layers" and (reg / pkg.name).is_file()


def test_atlas_styles_the_layer_as_a_line_class():
    assert "eez" in atlasstyle.ATLAS_LINES
    assert atlasstyle.for_map(None)["lines"]["eez"]["dash"]
