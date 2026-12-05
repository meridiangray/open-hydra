"""The archive's upstream store (hydra/archive/upstream.py): what outside places and items said, kept beside the records."""
from hydra.archive import layout, upstream
from hydra.geo import register


def test_put_entry_and_keys_round_trip(tmp_path):
    assert upstream.entry(tmp_path, "iso3166:sa") is None
    assert upstream.put(tmp_path, "iso3166:sa", {"name": "Saudi Arabia"}) is True
    assert upstream.put(tmp_path, "iso3166:SA", {"name": "Saudi Arabia"}) is False       # same key, same data: no write
    assert upstream.entry(tmp_path, "iso3166:SA") == {"name": "Saudi Arabia"}
    upstream.put(tmp_path, "osm:way/12", {"name": "x"})
    assert upstream.keys(tmp_path) == ["iso3166:SA", "osm:way/12"]
    assert upstream.entries(tmp_path, ["iso3166:SA", "geonames:1"]) == {"iso3166:SA": {"name": "Saudi Arabia"}}
    assert (tmp_path / layout.UPSTREAM_DIR / "iso3166" / "SA.json").is_file()


def test_the_register_keeps_a_place_its_chain_and_shape(tmp_path):
    reg = register.store()
    got = reg.keep(tmp_path, ["iso3166:SA"])
    assert got == ["iso3166:SA"]
    e = upstream.entry(tmp_path, "iso3166:SA")
    assert e["name"] == "Saudi Arabia" and e["level"] == "adm0" and e["shape"]["type"] in ("Polygon", "MultiPolygon")
    assert e["chain"] and e["chain"][0]["key"] == "iso3166:SA"
