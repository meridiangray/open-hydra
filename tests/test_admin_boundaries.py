"""packages/admin-boundaries/build.py: the shard and manifest writers, on a small cached listing and files (no network)."""
import gzip
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from hydra.machine import packages

SRC = Path(__file__).resolve().parents[1] / "packages" / "admin-boundaries" / "build.py"
spec = importlib.util.spec_from_file_location("admin_build", SRC)
ab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab)


def sq(x, y, s=1.0):
    return {"type": "Polygon", "coordinates": [[[x, y], [x + s, y], [x + s, y + s], [x, y + s], [x, y]]]}


def feat(name, i, iso, g, lv):
    return {"type": "Feature", "properties": {"shapeName": name, "shapeID": i, "shapeISO": iso, "shapeGroup": "XYZ", "shapeType": lv}, "geometry": g}


def row(level, iso="XYZ", lic="Open Data Commons Open Database License 1.0", build="Nov 06, 2026", units=2):
    return {"boundaryISO": iso, "boundaryName": "Xyz", "boundaryType": f"ADM{level}", "boundaryLicense": lic, "buildDate": build,
            "boundaryID": f"{iso}-ADM{level}-1", "admUnitCount": str(units), "meanVertices": "5", "boundaryYear": "2020",
            "licenseDetail": "", "licenseSource": "", "boundarySource": "A ministry", "boundarySourceURL": "http://x",
            "simplifiedGeometryGeoJSON": f"http://x/{iso}{level}s", "gjDownloadURL": f"http://x/{iso}{level}"}


@pytest.fixture
def cache(tmp_path):
    c = tmp_path / "cache"
    (c / "files").mkdir(parents=True)
    rows = [row(1), row(2, lic="Public Domain", build="Nov 02, 2026", units=3), row(1, "ABC", lic="Some New Licence")]
    (c / "listing.json").write_text(json.dumps(rows), encoding="utf-8")
    fc = lambda fs: json.dumps({"type": "FeatureCollection", "features": fs})
    (c / "files" / "XYZ-ADM1.geojson").write_text(fc([feat("West", "A1", "XY-W", sq(0, 0, 2), "ADM1"), feat("East", "A2", "XY-E", sq(2, 0, 2), "ADM1")]), encoding="utf-8")
    (c / "files" / "XYZ-ADM2.geojson").write_text(fc([feat("a", "B1", "", sq(0.2, 0.2, 0.5), "ADM2"), feat("b", "B2", "", sq(2.2, 0.2, 0.5), "ADM2"),
                                                       feat("pt", "B3", "", {"type": "Point", "coordinates": [1, 1]}, "ADM2")]), encoding="utf-8")
    return c


def test_select_and_version(cache):
    rows = ab.listing(cache)
    sel = ab.select(rows, (1, 2), ["xyz"])
    assert set(sel[1]) == {"XYZ"} and set(sel[2]) == {"XYZ"}
    assert ab.version_of(rows) == "2026.11.6"
    assert ab.licence_name(rows[0]) == "ODbL-1.0" and ab.licence_name(rows[2]) == "Some New Licence"


def test_shard_keys_and_parents(cache):
    rows = ab.listing(cache)
    regions = ab.read_units(cache / "files" / "XYZ-ADM1.geojson")
    districts = ab.read_units(cache / "files" / "XYZ-ADM2.geojson")
    assert len(districts) == 2                                         # the point is left out
    doc = ab.shard("XYZ", "XY", 2, districts, ab.parent_list(regions))
    assert doc["iso3"] == "XYZ" and [f["lv"] for f in doc["features"]] == ["adm2", "adm2"]
    by = {f["name"]: f for f in doc["features"]}
    assert by["a"]["key"] == "geoboundaries:B1" and by["a"]["within"] == ["iso3166:XY", "iso3166:XY-W"]
    assert by["b"]["within"] == ["iso3166:XY", "iso3166:XY-E"]
    assert by["a"]["placeType"] == "district" and ab.shard("XYZ", "XY", 3, districts)["features"][0]["placeType"] == "admin3"
    assert ab.shard("XYZ", "", 2, districts)["features"][0]["within"] == []


def test_duplicate_iso_code_is_not_a_key():
    u = [{"id": "1", "name": "a", "iso": "XY-A", "g": sq(0, 0)}, {"id": "2", "name": "b", "iso": "XY-A", "g": sq(2, 0)}]
    assert ab.unit_keys(u) == [["geoboundaries:1"], ["geoboundaries:2"]]


def test_level_files_are_the_registers_shards(cache, tmp_path):
    units = ab.read_units(cache / "files" / "XYZ-ADM1.geojson")
    names = ab.write_level(tmp_path / "p", 1, [ab.shard("XYZ", "XY", 1, units)], "2026.11.6")
    assert names == ["XYZ"]
    d = tmp_path / "p" / "geo" / "boundaries-adm1"
    shard = json.loads(gzip.decompress((d / "XYZ.json.gz").read_bytes()))
    index = json.loads(gzip.decompress((d / "index.json.gz").read_bytes()))
    assert set(shard) == {"iso3", "iso2", "features"} and index["version"] == "2026.11.6"
    assert index["units"][0][:4] == ["iso3166:XY-E", ["iso3166:XY-E", "geoboundaries:A2"], "XYZ", "adm1"] and index["units"][0][6] == [2, 0, 4, 2]


def test_build_offline_writes_packages_and_full(cache, tmp_path):
    out = tmp_path / "pkgs"
    built = ab.build([1, 2], ["XYZ"], cache, out, fetch=False, say=lambda *_: None)
    assert [p.name for p in built] == ["hydra-admin-1-2026.11.6.hydrapkg", "hydra-admin-2-2026.11.2.hydrapkg", "hydra-admin-full-2026.11.6.hydrapkg"]
    for p in built:
        doc, _, files = packages.read_zip(p.read_bytes())
        packages.check(doc)
    d1, _, f1 = packages.read_zip(built[0].read_bytes())
    d2, _, f2 = packages.read_zip(built[1].read_bytes())
    full, _, ff = packages.read_zip(built[2].read_bytes())
    assert d1["licence"] == ["ODbL-1.0"] and d2["licence"] == ["Public Domain"]
    assert d1["provides"]["geo"] == [{"layer": "boundaries-adm1", "file": "geo/boundaries-adm1/index.json.gz"}]
    assert "Share-alike" not in d2["description"] and "ODbL-1.0" in d1["description"]
    assert full["depends"] == ["hydra/admin-1", "hydra/admin-2"] and ff == {} and full["licence"] == ["ODbL-1.0", "Public Domain"]
    lic = yaml.safe_load(f1["geo/boundaries-adm1/licences.yaml"])
    assert lic[0]["iso3"] == "XYZ" and lic[0]["licence"] == "ODbL-1.0" and lic[0]["units"] == 2


def test_missing_file_offline_is_skipped(cache, tmp_path):
    assert ab.build([3], ["XYZ"], cache, tmp_path / "o", fetch=False, say=lambda *_: None) == []


def test_dry_run_estimates(cache):
    out = ab.dry_run(ab.listing(cache), (1, 2), ["XYZ"], cache, say=lambda *_: None)
    assert out[1]["countries"] == 1 and out[1]["units"] == 2 and out[1]["licences"] == {"ODbL-1.0": 1}
    assert out[1]["download"] == int(2 * 5 * 43) and out[1]["measured"] == 0
