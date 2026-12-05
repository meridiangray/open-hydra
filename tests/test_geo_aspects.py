"""The feature card's places (D5): `aspects()` (what fills each aspect of an entry, the candidates for the empty ones, the
register's places one level down for the picker) and the wiki's /geo routes that write one aspect at a time. A tiny
register is built here (two countries, two regions); nothing is downloaded and no name leaves the machine."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from hydra.geo import aspects, bind, countries, conf as gconf, located, query, register, registerdata
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import geomap
from hydra.wiki.pages import geopost

from test_geo import P, make
from test_register import RAW, box


def region(name, code, wd, geom, at):
    return {"type": "Feature", "geometry": geom,
            "properties": {"name": name, "name_en": name, "iso_3166_2": code, "wikidataid": wd, "type_en": "Province",
                           "longitude": at[0], "latitude": at[1]}}


ADMIN1 = json.dumps({"type": "FeatureCollection", "features": [
    region("Northmark", "WL-01", "Q11", box(0, 5, 10, 10), [5, 7.5]),
    region("Southmark", "WL-02", "Q12", box(0, 0, 10, 5), [5, 2.5])]}).encode()


@pytest.fixture
def reg(tmp_path, monkeypatch):
    home = tmp_path / "register"
    home.mkdir()
    (home / "adm0.json.gz").write_bytes(registerdata.pack_adm0(RAW))
    (home / "admin1.json.gz").write_bytes(registerdata.pack_admin1(ADMIN1))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(home))
    monkeypatch.setattr(register, "_STORE", None)
    adm0 = {e["p"]["key"].split(":", 1)[1].lower(): [e["p"]["name"], *e["p"]["at"]]
            for e in register.store().layer("adm0").entries if e["p"]["key"].startswith("iso3166:")}
    monkeypatch.setattr(countries, "countries", lambda: adm0)      # the stand-in's countries, as hydra's own table would give them
    monkeypatch.setattr(geomap, "countries", lambda: adm0)
    return home


@pytest.fixture
def post(tmp_path, reg):
    root = make(tmp_path, [
        P("amb", "Position", name="Ambassador to Eastland", country="wl"),
        P("gov", "Position", name="Governor of Northmark", country="wl"),
        P("who", "Person", name="Some Person"),
    ], name="posts")
    register.store().keep(root, ["iso3166:WL"])               # what binding a Place to it would have kept
    return root


def by_role(out):
    return {a["role"]: a for a in out["aspects"]}


# ---- aspects() -------------------------------------------------------------------------------------------------

def test_a_post_shows_home_posting_seat_and_jurisdiction_and_what_fills_each(post):
    out = aspects.aspects(post, "Ambassador to Eastland")
    a = by_role(out)
    assert list(a) == ["home", "posting", "seat", "jurisdiction"]
    assert a["home"]["state"] == "derived" and a["home"]["fills"][0]["title"] == "Westland"      # from `country`, as context
    assert a["posting"]["state"] == "empty" and a["posting"]["candidates"][0]["key"] == "iso3166:EL"
    assert a["posting"]["candidates"][0]["why"] == "its title"
    assert a["seat"]["state"] == "empty" and a["seat"]["candidates"] == []                         # nothing to read a seat from
    assert {x["role"] for x in out["add"]}.isdisjoint(a) and "born" in {x["role"] for x in out["add"]}
    bind.site(post, [{"entity": "Ambassador to Eastland", "role": "posting", "location": {"register": "iso3166:EL"}}],
              confirm=True)
    a = by_role(aspects.aspects(post, "Ambassador to Eastland"))
    fill = a["posting"]["fills"][0]
    assert a["posting"]["state"] == "filled" and fill["title"] == "Eastland" and fill["primary"] and fill["level"] == "adm0"
    assert fill["record"] and fill["cc"] == "el" and "candidates" not in a["posting"]


def test_a_governors_jurisdiction_is_a_region_first_and_inside_its_own_country(post):
    cands = by_role(aspects.aspects(post, "Governor of Northmark"))["jurisdiction"]["candidates"]
    assert [(c["key"], c["level"]) for c in cands] == [("iso3166:WL-01", "adm1")]
    assert by_role(aspects.aspects(post, "Governor of Northmark", candidates=False))["jurisdiction"].get("candidates") is None


def test_the_roles_a_type_shows_come_from_geo_yaml_then_the_defaults(post):
    conf = gconf.load(post)
    assert aspects.roles_for(conf, "Position") == ["home", "posting", "seat", "jurisdiction"]
    assert aspects.roles_for(conf, "Person") == ["born", "residence", "died"]
    assert aspects.roles_for(conf, "Vessel")[-1] == "location"                       # no entry: its primary roles, then location
    assert aspects.roles_for({"roles": {}, "aspects": {"Person": ["born"]}}, "Person") == ["born"]
    assert aspects.icon(conf, "posting") == "globe" and aspects.icon(conf, "nonesuch") == "map-pin"


def test_the_card_form_is_compact_and_marks_the_derived_home(post):
    m = query.load(post)
    body = m.resolve("Ambassador to Eastland", "entity")
    bind.site(post, [{"entity": body, "role": "posting", "location": {"register": "iso3166:EL"}}], confirm=True)
    m = query.load(post)
    slots = aspects.slots(m, m.rows[body], gconf.load(post))
    by = {s["r"]: s["fill"] for s in slots}
    assert by["home"][0]["d"] == 1 and by["home"][0]["cc"] == "wl" and not by["home"][0].get("rec")
    assert by["posting"][0]["lt"] == "Eastland" and by["posting"][0]["p"] == 1 and by["posting"][0]["rec"]
    assert by["seat"] == [] and by["jurisdiction"] == []


# ---- the picker's list --------------------------------------------------------------------------------------------

def test_within_lists_countries_then_one_level_down_and_filters_by_name(reg):
    world = aspects.within(None)
    names = [p["name"] for p in world["places"]]
    assert names == sorted(names) and {"Eastland", "Westland"} <= set(names) and world["key"] == ""
    assert all(p["level"] == "adm0" for p in world["places"])
    assert [p["name"] for p in aspects.within(None, "eastl")["places"]] == ["Eastland"]
    wl = aspects.within("iso3166:WL")
    assert wl["level"] == "adm0" and wl["child"] == "adm1" and wl["box"] == [0, 0, 10, 10]
    assert [(p["name"], p["level"]) for p in wl["places"]] == [("Northmark", "adm1"), ("Southmark", "adm1")]
    assert wl["places"][0]["box"] == [0, 5, 10, 10]
    assert [p["name"] for p in aspects.within("iso3166:WL", "south")["places"]] == ["Southmark"]
    nm = aspects.within("iso3166:WL-01")
    assert [c["key"] for c in nm["up"]] == ["iso3166:WL"] and nm["level"] == "adm1"


def test_within_a_key_the_register_lacks_is_an_error(reg):
    with pytest.raises(query.GeoError):
        aspects.within("iso3166:ZZ")


# ---- the wiki's routes ------------------------------------------------------------------------------------------------

@pytest.fixture
def server(post):
    httpd, w = site.serve(post, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(method, path, data=None, header=True):
        req = urllib.request.Request(url + path, json.dumps(data).encode() if data is not None else None,
                                     {"Content-Type": "application/json", **({"X-Hydra-Review": "1"} if header else {})},
                                     method=method)
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    yield call, w
    httpd.shutdown()
    httpd.server_close()


def geolinks(root):
    return [x for x in json.loads((root / "collections" / "geo.json").read_text(encoding="utf-8")) if x["schema"] == "GeoLink"] \
        if (root / "collections" / "geo.json").is_file() else []


def test_the_get_routes_give_aspects_and_the_places_inside(server, post):
    call, _ = server
    code, out = call("GET", "/geo/aspects/Ambassador%20to%20Eastland.json")
    assert code == 200 and out["aspects"][1]["role"] == "posting" and out["aspects"][1]["candidates"]
    assert call("GET", "/geo/aspects/nobody.json")[0] == 404
    code, out = call("GET", "/geo/within?key=iso3166:WL&q=north")
    assert code == 200 and [p["name"] for p in out["places"]] == ["Northmark"]
    assert call("GET", "/geo/within?key=iso3166:ZZ")[0] == 404
    code, g = call("GET", "/geo/shape?key=iso3166:WL")
    assert code == 200 and g["type"] in ("Polygon", "MultiPolygon") and call("GET", "/geo/shape?key=nonesuch")[0] == 404


def test_a_pick_is_previewed_then_written_and_a_replacement_removes_the_old_geolink(server, post):
    call, _ = server
    ask = {"entity": "Ambassador to Eastland", "role": "posting", "register": "iso3166:EL"}
    assert call("POST", "/geo/site", ask, header=False)[0] == 403
    code, pre = call("POST", "/geo/site", ask)
    assert code == 200 and pre["lines"][0] == "Posting: Eastland = main place"
    assert not geolinks(post)                                                   # a preview writes nothing
    code, done = call("POST", "/geo/site", {**ask, "confirm": True})
    assert code == 200 and done["written"] == 2 and done["primary"][0]["role"] == "posting" and len(geolinks(post)) == 1
    old = by_role(aspects.aspects(post, "Ambassador to Eastland"))["posting"]["fills"][0]["record"]
    code, pre = call("POST", "/geo/site", {"entity": "Ambassador to Eastland", "role": "posting",
                                            "register": "iso3166:WL", "replace": old})
    assert code == 200 and "Replaces Eastland" in pre["lines"]
    assert call("POST", "/geo/site", {"entity": "Ambassador to Eastland", "role": "posting", "register": "iso3166:WL",
                                      "replace": old, "confirm": True})[0] == 200
    now = by_role(aspects.aspects(post, "Ambassador to Eastland"))["posting"]["fills"]
    assert [f["title"] for f in now] == ["Westland"] and len(geolinks(post)) == 1


def test_a_point_is_a_new_point_never_a_box_and_bad_asks_are_refused(server, post):
    call, _ = server
    code, pre = call("POST", "/geo/site", {"entity": "Governor of Northmark", "role": "seat", "point": [5.0, 7.5]})
    assert code == 200 and pre["lines"][0] == "Seat: a point at 7.5000, 5.0000"
    assert call("POST", "/geo/site", {"entity": "Governor of Northmark", "role": "seat", "point": [5.0, 7.5],
                                      "confirm": True})[0] == 200
    feats = [x for x in json.loads((post / "collections" / "geo.json").read_text(encoding="utf-8")) if x["schema"] == "Feature"]
    assert len(feats) == 1 and json.loads(feats[0]["properties"]["geometry"][0])["type"] == "Point"
    assert feats[0]["properties"]["precision"] == ["approximate"]
    for bad in ({"entity": "Nobody", "role": "seat", "register": "iso3166:WL"},
                {"entity": "Governor of Northmark", "role": "seat"},
                {"entity": "Governor of Northmark", "role": "seat", "point": [500, 7]},
                {"entity": "Governor of Northmark", "role": "", "register": "iso3166:WL"},
                {"entity": "Governor of Northmark", "role": "seat", "register": "iso3166:ZZ"},
                {"entity": "Governor of Northmark", "role": "seat", "register": "iso3166:WL", "replace": "nope"}):
        assert call("POST", "/geo/site", bad)[0] == 400, bad


def test_starring_a_chip_is_set_primary_and_auto_puts_the_order_back(server, post):
    call, _ = server
    for role, key in (("posting", "iso3166:EL"), ("jurisdiction", "iso3166:WL-01")):
        assert call("POST", "/geo/site", {"entity": "Governor of Northmark", "role": role, "register": key, "confirm": True})[0] == 200
    a = by_role(aspects.aspects(post, "Governor of Northmark"))
    assert a["posting"]["fills"][0]["primary"] and not a["jurisdiction"]["fills"][0]["primary"]    # posting comes first by geo.yaml
    jur = a["jurisdiction"]["fills"][0]["location"]
    assert call("POST", "/geo/primary", {"entity": "Governor of Northmark", "locations": [jur]}, header=False)[0] == 403
    code, pre = call("POST", "/geo/primary", {"entity": "Governor of Northmark", "locations": [jur]})
    assert code == 200 and pre["to"][0]["location"] == jur and not located.chosen(post)
    assert call("POST", "/geo/primary", {"entity": "Governor of Northmark", "locations": [jur], "confirm": True})[0] == 200
    a = by_role(aspects.aspects(post, "Governor of Northmark"))
    assert a["jurisdiction"]["fills"][0]["primary"] and not a["posting"]["fills"][0]["primary"]
    assert call("POST", "/geo/primary", {"entity": "Governor of Northmark", "locations": "auto", "confirm": True})[0] == 200
    assert by_role(aspects.aspects(post, "Governor of Northmark"))["posting"]["fills"][0]["primary"]
    assert call("POST", "/geo/primary", {"entity": "Governor of Northmark", "locations": 5})[0] == 400


def test_the_atlas_carries_each_entrys_aspects_and_the_editor_switch(server, post):
    _, w = server
    from hydra.wiki.views import geomap
    m = geomap.model(w, Links(static=False))
    assert m["edit"] is True and m["aspects"]["Position"] == ["home", "posting", "seat", "jurisdiction"]
    assert m["roleIcons"]["posting"] == "globe" and m["levels"]["adm1"] == "Region"
    amb = next(x for x in m["entities"].values() if x["t"] == "Ambassador to Eastland")
    assert [a["r"] for a in amb["asp"]] == ["home", "posting", "seat", "jurisdiction"]
    assert amb["asp"][0]["fill"][0]["d"] == 1
    assert geomap.model(w, Links(static=True))["edit"] is False


def test_geopost_refuses_before_it_reaches_the_writers(post):
    with pytest.raises(geopost.Refused):
        geopost.site(post, {"entity": "Governor of Northmark", "role": "seat", "point": "5,7"})
    with pytest.raises(geopost.Refused):
        geopost.primary(post, {"entity": "", "locations": "auto"})
