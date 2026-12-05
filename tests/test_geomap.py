"""The Map: reading PMTiles, the machine's basemap store (offline, kept tiles, an installed planet), and the
wiki's /map, its routes and an entry's Map view. No network: the planet is a tiny PMTiles written here."""
import gzip
import re
import json
import struct
import threading
import urllib.error
import urllib.request

import pytest

from hydra.geo import basemap, pmtiles, register, registerdata
from hydra.wiki import site
from hydra.wiki import export
from hydra.wiki.views import geomap
from hydra.wiki.look import mapvendor

from test_geo import P, make
from test_register import box, ne


def _varint(n: int) -> bytes:
    out = b""
    while True:
        b, n = n & 0x7F, n >> 7
        out += bytes([b | 0x80 if n else b])
        if not n:
            return out


def write_pmtiles(path, tiles: dict) -> None:
    """A PMTiles v3 archive holding {(z, x, y): MVT bytes}, gzip-compressed, root directory only."""
    ents, data = [], b""
    for tid, blob in sorted((pmtiles.zxy_to_id(*k), gzip.compress(v)) for k, v in tiles.items()):
        ents.append((tid, len(data), len(blob)))
        data += blob
    d, last = _varint(len(ents)), 0
    for tid, _, _ in ents:
        d += _varint(tid - last)
        last = tid
    d += b"".join(_varint(1) for _ in ents) + b"".join(_varint(n) for _, _, n in ents)
    for i, (_, off, n) in enumerate(ents):
        d += _varint(0 if i and off == ents[i - 1][1] + ents[i - 1][2] else off + 1)
    root = gzip.compress(d)
    at = 127 + len(root)
    head = (b"PMTiles" + bytes([3]) + struct.pack("<11Q", 127, len(root), at, 0, at, 0, at, len(data), len(ents), len(ents),
                                                  len(ents))
            + bytes([1, 2, 2, 1, 0, 15]) + struct.pack("<4i", -1800000000, -850000000, 1800000000, 850000000)
            + bytes([0]) + struct.pack("<ii", 0, 0))
    assert len(head) == 127
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head + root + data)


TILES = {(0, 0, 0): b"world", (14, 8128, 5421): b"oxford", (14, 8129, 5421): b"next door"}   # over SQUARE


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "basemap"
    monkeypatch.setenv("HYDRA_BASEMAP_DIR", str(h))
    return h


# ---- PMTiles -------------------------------------------------------------------------------------

def test_tile_ids_follow_the_hilbert_curve():
    assert [pmtiles.zxy_to_id(0, 0, 0), pmtiles.zxy_to_id(1, 0, 0), pmtiles.zxy_to_id(1, 0, 1),
            pmtiles.zxy_to_id(1, 1, 1), pmtiles.zxy_to_id(1, 1, 0)] == [0, 1, 2, 3, 4]
    for t in (0, 5, 21, 12345, 1431655764):
        assert pmtiles.zxy_to_id(*pmtiles.id_to_zxy(t)) == t
    with pytest.raises(pmtiles.PMTilesError):
        pmtiles.zxy_to_id(1, 2, 0)


def test_reader_finds_tiles_and_says_what_it_reads(tmp_path):
    f = tmp_path / "t.pmtiles"
    write_pmtiles(f, TILES)
    r = pmtiles.Reader(f)
    assert r.header["tile_type"] == "mvt" and r.header["tile_compression"] == "gzip" and r.header["max_zoom"] == 15
    assert gzip.decompress(r.tile(14, 8128, 5421)) == b"oxford" and r.tile(14, 8130, 5421) is None
    assert r.tile(16, 0, 0) is None
    (tmp_path / "bad.pmtiles").write_bytes(b"x" * 200)
    with pytest.raises(pmtiles.PMTilesError):
        pmtiles.Reader(tmp_path / "bad.pmtiles")


# ---- the store -----------------------------------------------------------------------------------

def test_an_installed_planet_draws_offline(home):
    write_pmtiles(home / "planet" / "20260101.pmtiles", TILES)
    s = basemap.Store()
    s.save_conf(online=False)
    assert s.tile(14, 8128, 5421) == b"oxford" and s.tile(0, 0, 0) == b"world"
    assert s.tile(14, 8130, 5421) is None                          # no data there: an empty tile
    assert s.status()["planet"][0]["file"] == "20260101.pmtiles"
    assert s.remove_planet() == ["20260101.pmtiles"] and s.tile(14, 8128, 5421) is None


def test_kept_tiles_are_drawn_offline_and_fetched_ones_are_kept(home, monkeypatch, tmp_path):
    write_pmtiles(tmp_path / "remote.pmtiles", TILES)
    s = basemap.Store()
    s.save_conf(build={"key": "x", "version": "4.1"})
    monkeypatch.setattr(s, "remote", lambda: pmtiles.Reader(tmp_path / "remote.pmtiles"))
    assert s.tile(14, 8128, 5421) == b"oxford"                      # fetched, and kept as fetched
    assert (home / "tiles" / "14" / "8128" / "5421.mvt.gz").is_file()
    s.save_conf(online=False)
    monkeypatch.setattr(s, "remote", lambda: pytest.fail("offline: never asks"))
    assert s.tile(14, 8128, 5421) == b"oxford" and s.tile(14, 8129, 5421) is None


def test_a_region_install_keeps_every_tile_it_covers(home, monkeypatch, tmp_path):
    write_pmtiles(tmp_path / "remote.pmtiles", TILES)
    s = basemap.Store()
    s.save_conf(build={"key": "x", "version": "4.1"})
    monkeypatch.setattr(s, "remote", lambda: pmtiles.Reader(tmp_path / "remote.pmtiles"))
    out = s.install_region([[-1.4, 51.86, -1.36, 51.89]], max_zoom=14, say=lambda *_: None, world=False)
    assert out["tiles"] == len(set(basemap.tiles_for([-1.4, 51.86, -1.36, 51.89], 0, 14))) and not out["failed"]
    assert s.status()["tiles_kept"] == out["tiles"]
    s.save_conf(online=False)
    assert s.tile(14, 8128, 5421) == b"oxford"
    assert s.prune(0) == out["tiles"] and s.status()["tiles_kept"] == 0


def test_satellite_tiles_are_fetched_once_kept_and_never_asked_for_offline(home, monkeypatch):
    s = basemap.Store()
    asked = []
    monkeypatch.setattr(basemap, "_get", lambda url, timeout=30: asked.append(url) or b"JPEGDATA")
    assert s.imagery(12, 2579, 1757, fetch=False) is None and not asked          # nothing is fetched unless asked for
    assert s.imagery(12, 2579, 1757) == b"JPEGDATA" and s.imagery(12, 2579, 1757) == b"JPEGDATA"
    assert asked == [basemap.IMAGERY["url"].format(z=12, x=2579, y=1757)]         # once: the second is the kept one
    assert (home / "imagery" / "12" / "2579" / "1757.jpg").is_file()
    s.save_conf(online=False)
    assert s.imagery(13, 1, 1) is None and len(asked) == 1                         # offline: only what is kept
    assert s.imagery(basemap.IMAGERY["maxzoom"] + 1, 0, 0) is None and s.imagery(3, 8, 0) is None and len(asked) == 1


def test_assets_stay_inside_the_store(home):
    s = basemap.Store()
    s.save_conf(online=False)
    for bad in ("../basemap.json", "fonts/../../x", "tiles/0/0/0.mvt.gz", ""):
        assert s.asset(bad) is None
    f = home / "assets" / "fonts" / "Noto Sans Italic" / "0-255.pbf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"glyphs")
    assert s.asset("fonts/Noto Sans Italic/0-255.pbf") == (b"glyphs", "application/x-protobuf")
    shipped = s.asset("fonts/Noto Sans Regular/0-255.pbf")                     # the ranges hydra ships come first, kept or not
    assert shipped[0] == basemap.glyph("Noto Sans Regular", "0-255.pbf") and len(shipped[0]) > 1000
    assert basemap.glyph("Noto Sans Regular", "../0-255.pbf") == b"" and basemap.glyph("../x", "0-255.pbf") == b""


def test_tiles_for_covers_a_box():
    ts = set(basemap.tiles_for([-1.4, 51.86, -1.36, 51.89], 14, 14))
    assert (14, 8128, 5421) in ts and all(z == 14 for z, _, _ in ts)
    assert len(set(basemap.tiles_for([-180, -85, 180, 85], 0, 2))) == 1 + 4 + 16


# ---- the wiki ------------------------------------------------------------------------------------

@pytest.fixture
def outlines(tmp_path, monkeypatch):
    """A register holding two countries, and nothing packed: the map reads only these."""
    reg = tmp_path / "register"
    reg.mkdir()
    raw = json.dumps({"type": "FeatureCollection", "features": [
        ne("Saudi Arabia", "SAU", "SA", "SAU", "Q851", box(36, 16, 55, 32), [44.6, 24.2]),
        ne("United Kingdom", "GBR", "GB", "GBR", "Q145", box(-8, 50, 2, 59), [-2.1, 53.0])]}).encode()
    (reg / "adm0.json.gz").write_bytes(registerdata.pack_adm0(raw))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(reg))
    monkeypatch.setattr(registerdata, "PACKAGED", tmp_path / "nothing-packed")
    return reg


@pytest.fixture
def served(tmp_path, home, outlines):
    root = make(tmp_path, [P("gp", "RealEstate", name="Glympton Park", country="gb"),
                           P("own", "Ownership", owner="b", asset="gp", startDate="1992"),
                           P("b", "Person", name="Bandar bin Sultan", nationality="sa"),
                           P("f1", "Feature", name="Glympton Park",
                             geometry=json.dumps({"type": "Point", "coordinates": [-1.38, 51.875]})),
                           P("s1", "GeoLink", entity="gp", location="f1", role="location"),
                           P("aramco", "Company", name="Saudi Aramco", country="sa"),
                           P("pif", "PublicBody", name="Public Investment Fund", country="sa")])
    write_pmtiles(home / "planet" / "20260101.pmtiles", TILES)
    httpd, wiki = site.serve(root, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{httpd.server_address[1]}", wiki
    httpd.shutdown()
    httpd.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return r.status, r.read(), r.headers.get("Content-Type")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type")


def map_data(base):
    page = get(base + "/map")[1].decode()
    return page, json.loads(page.split("id=geomap-data>")[1].split("</script>")[0])


def test_the_map_page_and_its_routes(served):
    root, base, wiki = served
    page, data = map_data(base)
    assert "id=geomap-stage" in page and re.search(r"<script type=module src='/a/geomap\.[0-9a-f]{8}\.js'>", page)
    assert "map-report" not in page and "map-basemap" not in page              # no status lines
    gp = data["features"]["features"]
    assert len(gp) == 1 and gp[0]["geometry"]["type"] == "Point" and gp[0]["properties"]["p"] == 1
    assert get(base + "/geo/basemap/14/8128/5421.mvt")[:2] == (200, b"oxford")          # served unzipped
    assert get(base + "/geo/basemap/14/8130/5421.mvt")[0] == 204
    assert get(base + "/geo/basemap/99/0/0.mvt")[0] == 204
    js = re.search(r"src='(/a/geomap\.[0-9a-f]{8}\.js)'", page).group(1)
    assert get(base + js)[2].startswith("text/javascript") and get(base + "/geo/geomap.js")[0] == 404          # one address, content-hashed
    img = data["imagery"]                                                   # the Layers tab's Satellite: one named source
    assert img["tiles"] == "/geo/imagery/{z}/{x}/{y}.jpg" and img["maxzoom"] == basemap.IMAGERY["maxzoom"] and "CC BY 4.0" in img["attribution"]
    kept = basemap.default_home() / "imagery" / "1" / "0" / "0.jpg"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"KEPT")
    assert get(base + "/geo/imagery/1/0/0.jpg") == (200, b"KEPT", "image/jpeg")
    assert get(base + "/geo/imagery/99/0/0.jpg")[0] == 204 and get(base + "/geo/imagery/1/0/x.jpg")[0] == 404
    assert get(base + "/geo/vendor/site.py")[0] == 404 and get(base + "/geo/assets/../x")[0] == 404
    assert json.loads(get(base + "/geo/basemap.json")[1])["planet"]
    assert "href='/atlas'" in get(base + "/")[1].decode()


def test_entries_known_only_by_country_are_drawn_as_its_outline(served):
    root, base, wiki = served
    _, data = map_data(base)
    sa = data["countries"]["sa"]
    assert sa["t"] == "Saudi Arabia" and len(sa["e"]) == 2 and sa["at"] == geomap.countries()["sa"][1:]
    assert data["outlines"] == "/geo/register/adm0.json" and "Natural Earth" in data["credits"]["countries"]
    code, body, ctype = get(base + data["outlines"])
    shapes = {f["properties"]["cc"]: f["geometry"] for f in json.loads(body)["features"]}
    assert code == 200 and ctype == "application/json" and shapes["sa"] == box(36, 16, 55, 32)
    req = urllib.request.Request(base + data["outlines"], headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=20) as r:
        assert r.headers.get("Content-Encoding") == "gzip" and json.loads(gzip.decompress(r.read()))["features"]
    assert get(base + "/geo/register/adm9.json")[0] == 404 and get(base + "/geo/register/x")[0] == 404
    titles = {data["entities"][b]["t"] for b in sa["e"]}
    assert titles == {"Saudi Aramco", "Public Investment Fund"}
    assert "gb" not in data["countries"]                       # Glympton Park has a place of its own
    assert all(x["t"] != "Bandar bin Sultan" for x in data["entities"].values())   # a nationality is no place


def test_the_map_column_filters_by_collection_and_marks_national_bodies(served):
    root, base, wiki = served
    _, data = map_data(base)
    assert data["conf"] == {"hide": [], "hide_links": []}
    nat = {x["t"]: x.get("nat") for x in data["entities"].values() if x["cc"]}
    assert nat == {"Public Investment Fund": 1, "Saudi Aramco": None}
    assert "geo" in data["sets"]["collection"]
    geo = data["sets"]["collection"].index("geo")
    assert all(geo in n["c"] for n in data["nodes"].values())


def test_an_entry_page_links_to_the_map_but_holds_none(served):
    root, base, wiki = served
    gp = next(b for b, p in wiki.pages.items() if p["title"] == "Glympton Park" and p["schema"] == "RealEstate")
    page = get(f"{base}/e/{gp}")[1].decode()
    assert f"href='/atlas#{gp}'>Atlas</a>" in page
    assert "geomap" not in page and "v-map" not in page


def test_the_static_site_has_no_map(served, tmp_path):
    root, base, wiki = served
    out, _ = export.site(root, tmp_path / "static")
    assert not any("geomap" in f.read_text(encoding="utf-8") for f in out.glob("*.html"))


def test_without_the_register_a_country_is_its_label_point(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "empty"))
    monkeypatch.setattr(registerdata, "PACKAGED", tmp_path / "nothing-packed")
    assert register.store().layer("adm0") is None and geomap._outlines() is None
    assert geomap.countries()["au"][0] == "Australia" and geomap.countries()["sa"][0] == "Saudi Arabia"


def test_vendor_files_are_reported_when_missing(tmp_path):
    assert set(mapvendor.missing(tmp_path)) == set(mapvendor.FILES)
