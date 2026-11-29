"""Local Geocaching: the setting (on/off, cap, Clear) over the machine's kept map data, and the Atlas's Cached layer."""
import json
import os
import time
import urllib.request

import pytest

from hydra.geo import basemap, pmtiles

from test_geomap import TILES, get, home, map_data, outlines, served, write_pmtiles  # noqa: F401


def post(base, body, headers=None):
    req = urllib.request.Request(base + "/geo/geocaching", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Hydra-Review": "1", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def put(home, kind, z, x, y, size=10):
    f = home / kind / str(z) / str(x) / (f"{y}.mvt.gz" if kind == "tiles" else f"{y}.jpg")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x" * size)
    return f


@pytest.fixture
def store(home, monkeypatch, tmp_path):
    write_pmtiles(tmp_path / "remote.pmtiles", TILES)
    s = basemap.Store()
    s.save_conf(build={"key": "x", "version": "4.1"})
    monkeypatch.setattr(s, "remote", lambda: pmtiles.Reader(tmp_path / "remote.pmtiles"))
    return s


def test_the_setting_round_trips_through_basemap_json(home):
    s = basemap.Store()
    assert s.keeping() and s.status()["keep"] and s.status()["cache_cap"] == basemap.CACHE_CAP
    s.configure(keep=False, cap_bytes=5 * 1024 ** 2)
    again = basemap.Store()
    assert not again.keeping() and again.status()["cache_cap"] == 5 * 1024 ** 2
    assert json.loads((home / "basemap.json").read_text())["keep"] is False
    with pytest.raises(basemap.BasemapError):
        s.configure(cap_bytes=-1)


def test_off_shows_tiles_without_keeping_them_and_on_keeps(store, home):
    store.configure(keep=False)
    assert store.tile(14, 8128, 5421) == b"oxford" and store.imagery(1, 0, 0, fetch=False) is None
    assert not (home / "tiles").exists()
    store.configure(keep=True)
    assert store.tile(14, 8128, 5421) == b"oxford"
    assert (home / "tiles" / "14" / "8128" / "5421.mvt.gz").is_file()


def test_off_still_lets_a_region_install_keep(store, home):
    store.configure(keep=False)
    out = store.install_region([[-1.4, 51.86, -1.36, 51.89]], max_zoom=14, say=lambda *_: None, world=False)
    assert out["fetched"] and store.status()["tiles_kept"] == out["tiles"]


def test_prune_to_the_cap_drops_the_oldest_tiles_and_imagery_first(home):
    s = basemap.Store()
    old, mid, new = put(home, "tiles", 12, 1, 1, 100), put(home, "imagery", 12, 1, 1, 100), put(home, "tiles", 12, 2, 2, 100)
    now = time.time()
    for i, f in enumerate((old, mid, new)):
        os.utime(f, (now - 300 + i * 100, now - 300 + i * 100))
    s.configure(cap_bytes=150)                                         # the setting prunes at once
    assert not old.exists() and not mid.exists() and new.exists()
    assert s.status()["kept_bytes"] == 100


def test_clear_empties_tiles_and_imagery_and_nothing_else(home):
    s = basemap.Store()
    put(home, "tiles", 12, 1, 1)
    put(home, "imagery", 12, 1, 1)
    for keep in ("planet/20260101.pmtiles", "assets/fonts/F/0-255.pbf"):
        (home / keep).parent.mkdir(parents=True, exist_ok=True)
        (home / keep).write_bytes(b"keep")
    assert s.clear() == 2
    assert not (home / "tiles").exists() and not (home / "imagery").exists()
    assert (home / "planet" / "20260101.pmtiles").is_file() and (home / "assets" / "fonts" / "F" / "0-255.pbf").is_file()


def test_the_cached_layer_outlines_the_kept_tiles_per_band(home):
    s = basemap.Store()
    for x, y in ((2048, 1360), (2049, 1360), (2048, 1361), (2049, 1361)):      # a 2x2 block at z12
        put(home, "tiles", 12, x, y)
    put(home, "tiles", 12, 100, 100, size=0)                                   # an empty marker: no data there
    put(home, "imagery", 13, 4096, 2720)                                       # imagery counts, taken at the band's zoom
    got = s.cached()
    feats = {f["properties"]["z"]: f for f in got["features"]}
    assert set(feats) == {12}
    assert feats[12]["properties"]["n"] == 4
    rings = [f["geometry"]["coordinates"] for f in got["features"] if f["properties"]["z"] == 12][0]
    block = [r for r in rings if len(r) == 5]                                  # the 2x2 block is one square
    assert block and block[0][0] == block[0][-1]
    lons = [p[0] for p in block[0]]
    assert abs((max(lons) - min(lons)) - 2 * 360 / 4096) < 1e-3
    put(home, "tiles", 9, 10, 10)
    assert {f["properties"]["z"] for f in s.cached()["features"]} == {8, 12}
    s.clear()
    assert s.cached()["features"] == []


def test_the_settings_page_and_its_routes(served):
    root, base, wiki = served
    page = get(base + "/settings")[1].decode()
    assert "id=geocaching" in page and "Local Geocaching" in page and "<h2>Geography</h2>" in page
    assert post(base, {"keep": False}) == (200, {"keep": False, "cap_gb": 4.0, "kept": "0 MB"})
    assert basemap.store().keeping() is False
    assert post(base, {"keep": True, "cap_gb": 0.5})[1]["cap_gb"] == 0.5
    put(basemap.default_home(), "tiles", 12, 1, 1)
    assert post(base, {"clear": True})[0] == 200 and not (basemap.default_home() / "tiles").exists()
    assert post(base, {"cap_gb": -1})[0] == 400 and post(base, {"cap_gb": "big"})[0] == 400
    assert post(base, {"keep": False}, {"X-Hydra-Review": "0"})[0] == 403
    assert get(base + "/geo/cached.json")[:1] == (200,) and json.loads(get(base + "/geo/cached.json")[1])["features"] == []
    put(basemap.default_home(), "tiles", 12, 2048, 1360)
    assert len(json.loads(get(base + "/geo/cached.json")[1])["features"]) == 1
    assert map_data(base)[1]["cached"] == "/geo/cached.json"
