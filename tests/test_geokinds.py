"""The GeoLink kinds (geo-functions.md §6, L6c): `kinds:` of rules/geo.yaml read through the lookup chain with their archetypes,
`geo_aspects` listing them, a GeoLink saved with a kind and role checked against them (dates, a kept source, a quote it
states word for word), and the Tools tab's card routes (/geo/at, /geo/cites, /geo/inside, POST /geo/site). A tiny register
is built here; nothing is downloaded."""
import atexit
import json
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from hydra.archive import layout
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.geo import aspects, bind, conf as gconf, register, registerdata
from hydra.geo.query import GeoError
from hydra.sources import citations
from hydra.universe import backdrop
from hydra.wiki import site

from test_geo_aspects import ADMIN1
from test_register import RAW

TEXT = "The Standard Oil Company was a refiner at Cleveland, Ohio. Its yard stood by the lake shore at Cleveland."
DOC = {"id": "rep", "schema": "Document", "properties": {"title": ["Report on the refiner"], "bodyText": [TEXT]}}
P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
QUOTE = "The Standard Oil Company was a refiner at Cleveland, Ohio."
POINT = [5.0, 7.5]


@pytest.fixture(scope="module", autouse=True)
def reg(tmp_path_factory):
    home = tmp_path_factory.mktemp("register")
    (home / "adm0.json.gz").write_bytes(registerdata.pack_adm0(RAW))
    (home / "admin1.json.gz").write_bytes(registerdata.pack_admin1(ADMIN1))
    mp = pytest.MonkeyPatch()
    mp.setenv("HYDRA_REGISTER_DIR", str(home))
    mp.setattr(register, "_STORE", None)
    yield home
    mp.undo()


_BUILT: dict = {}


@pytest.fixture
def root(tmp_path):
    if "a" not in _BUILT:
        holder = tempfile.mkdtemp(prefix="geo-kinds-")
        atexit.register(shutil.rmtree, holder, True)
        src = Path(holder) / "kinds"
        hinit.create(src, name="kinds", prefix="k")
        (src / layout.SOURCE_ENTRIES).mkdir(parents=True, exist_ok=True)
        (src / layout.SOURCE_ENTRIES / "docs.json").write_text(json.dumps([DOC]), encoding="utf-8")
        recs = [P("std", "Company", name="Standard Oil Company", sources=["rep"]), P("sh", "Vessel", name="Al Salamah", sources=["rep"]),
                P("mo", "Place", name="Cleveland", latitude="7.5", longitude="5.0", placeType="town")]
        (src / "collections" / "geo.json").write_text(json.dumps(recs), encoding="utf-8")
        assert cli(["build", str(src)]) == 0
        assert cli(["universe", str(src), "build"]) == 0
        _BUILT["a"] = src
    out = tmp_path / "kinds"
    shutil.copytree(_BUILT["a"], out)
    return out


def geolinks(root):
    f = root / "collections" / "geo.json"
    return [x for x in json.loads(f.read_text(encoding="utf-8")) if x["schema"] == "GeoLink"]


def item(**kw):
    return {"entity": "Standard Oil Company", "kind": "office", "role": "seat", "location": {"point": POINT, "precision": "approximate", "radius": 100},
            "sources": ["rep"], "notes": [QUOTE], **kw}


# ---- the vocabulary -------------------------------------------------------------------------------------------------

def test_the_shipped_kinds_name_known_roles_forms_and_archetypes(root):
    c = gconf.load(root)
    assert c["issues"] == [] and len(c["kinds"]) == 22
    for k, d in c["kinds"].items():
        assert d["roles"] and set(d["roles"]) <= set(c["roles"]) and d["form"] in gconf.FORMS and d["group"] in gconf.GROUPS, k
    assert c["kinds"]["estate"]["archetype"]["geometry"] == "polygon" and c["kinds"]["estate"]["archetype"]["osm"] == {"historic": "palace"}
    assert c["kinds"]["airport"]["arch"] == "airfield" and c["kinds"]["port"]["arch"] == "port" and c["kinds"]["embassy"]["arch"] == "embassy"


def test_vessel_and_plane_are_points_tied_to_what_happened_and_need_a_date(root):
    k = gconf.load(root)["kinds"]
    assert k["plane"]["roles"] == ["takeoff", "landing", "stopover", "aboard"]
    assert k["vessel"]["roles"] == ["departure", "portcall", "arrival", "anchorage", "aboard"]
    assert k["plane"]["shapes"] == k["vessel"]["shapes"] == ["point"] and k["plane"]["require"] == k["vessel"]["require"] == ["dates"]
    assert not {"venue", "base", "facility", "border", "field"} & set(k)                           # not accepted by the owner
    assert {"estate", "port", "route", "embassy", "address"} <= set(k)


def test_the_backdrop_chain_gives_a_kind_to_the_first_file_that_holds_it(root):
    (root / layout.GEO).unlink()                                                                   # an archive made with the template carries its own copy
    (root / backdrop.BACKDROP).mkdir(parents=True, exist_ok=True)
    (root / backdrop.BACKDROP / "geo.yaml").write_text("kinds:\n  office: {label: Bureau, group: fixed, form: point, roles: [seat], shapes: [point]}\n"
                                                      "  kiosk: {label: Kiosk, group: fixed, form: point, roles: [location], shapes: [point]}\n", encoding="utf-8")
    k = gconf.load(root)["kinds"]
    assert k["office"]["label"] == "Bureau" and k["kiosk"]["label"] == "Kiosk" and k["home"]["label"] == "Home"      # shipped ones still there
    (root / layout.GEO).write_text("roles:\n  seat: {label: Seat, shapes: [point]}\nkinds:\n  office: {label: Mine, group: fixed, form: point, roles: [seat], shapes: [point]}\n", encoding="utf-8")
    assert gconf.load(root)["kinds"]["office"]["label"] == "Mine"                                  # the archive's own wins


def test_a_bad_kind_is_reported_and_check_kind_says_why(root):
    (root / layout.GEO).write_text("roles:\n  seat: {label: Seat}\nkinds:\n  odd: {label: Odd, group: nowhere, form: blob, roles: [ghost], arch: nothing}\n", encoding="utf-8")
    issues = gconf.load(root)["issues"]
    assert any("group" in i for i in issues) and any("form" in i for i in issues) and any("ghost" in i for i in issues) and any("archetype" in i for i in issues)
    c = gconf.load(root)
    assert gconf.check_kind(c, "plane", "landing", "point") == ""
    assert "Take-off" in gconf.check_kind(c, "plane", "born", "point") or "no kind" in gconf.check_kind(c, "plane", "born", "point")


def test_geo_aspects_lists_the_kinds(root):
    out = aspects.aspects(root, "Standard Oil Company")
    by = {k["kind"]: k for k in out["kinds"]}
    assert by["plane"]["roles"][0] == "takeoff" and by["plane"]["needs"] == ["dates"] and by["estate"]["archetype"] == "palace"


# ---- a GeoLink saved with a kind -------------------------------------------------------------------------------------

def test_a_kind_saves_with_its_source_and_quote_and_is_kept_on_the_geolink(root):
    plan = bind.plan_site(root, [item()])
    assert not plan["errors"] and plan["geolinks"][0]["kind"] == "office"
    out = bind.site(root, [item()], confirm=True)
    assert out["written"] == 2
    link = geolinks(root)[0]["properties"]
    assert link["kind"] == ["office"] and link["role"] == ["seat"] and link["notes"] == [QUOTE]
    got = citations.load(root)
    assert any(d["quote"] == QUOTE for d in got.values())                                          # the quote travels as a citation


def test_the_role_the_shape_the_source_and_the_quote_are_checked_against_the_kind(root):
    def refused(it):
        return bind.plan_site(root, [it])["errors"][0]["error"]
    assert "takes Seat" in refused(item(role="born"))
    assert "takes point" in refused(item(location={"geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}, "precision": "approximate"}))
    assert "needs a kept source" in refused({k: v for k, v in item().items() if k not in ("sources", "notes")})
    assert "quote from the source is needed" in refused({k: v for k, v in item().items() if k != "notes"})
    assert "no kind" in refused(item(kind="venue"))
    assert "needs a date" in refused(item(kind="plane", role="landing"))
    assert "not a valid date" in refused(item(kind="plane", role="landing", startDate="yesterday"))
    ok = bind.plan_site(root, [item(kind="plane", role="landing", startDate="1872-06-14", endDate="1872-06-14")])
    assert not ok["errors"]


def test_a_drawn_place_needs_no_source(root):
    drawn = {"entity": "Standard Oil Company", "kind": "estate", "role": "footprint",
             "location": {"geometry": {"type": "Polygon", "coordinates": [[[4, 7], [6, 7], [6, 8], [4, 7]]]}, "precision": "drawn"}}
    assert not bind.plan_site(root, [drawn])["errors"]
    assert bind.site(root, [drawn], confirm=True)["written"] == 2


# ---- the card's routes ------------------------------------------------------------------------------------------------

@pytest.fixture
def server(root):
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(method, path, data=None):
        req = urllib.request.Request(url + path, json.dumps(data).encode() if data is not None else None,
                                     {"Content-Type": "application/json", "X-Hydra-Review": "1"}, method=method)
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    yield call, w
    httpd.shutdown()
    httpd.server_close()


def test_the_card_asks_what_holds_a_point_and_which_sources_state_a_place(server, root):
    call, w = server
    code, out = call("GET", "/geo/at?point=5,7.5")
    assert code == 200 and [c["level"] for c in out["chain"]][:2] == ["adm0", "adm1"] and out["chain"][1]["name"] == "Northmark"
    assert call("GET", "/geo/at?point=nonsense")[0] == 404
    body = w.pages and next(b for b, p in w.pages.items() if p["title"] == "Standard Oil Company")
    code, out = call("GET", f"/geo/cites/{body}.json?q=Cleveland")
    assert code == 200 and out["sources"][0]["id"].endswith("rep") and out["sources"][0]["q"][0] == QUOTE
    assert call("GET", f"/geo/cites/{body}.json")[1]["sources"][0]["q"] == []                      # no place named: no sentences offered
    assert call("GET", "/geo/cites/nobody.json")[0] == 404


def test_the_card_saves_through_post_site_and_the_ring_lists_what_it_holds(server, root):
    call, _ = server
    ask = {"entity": "Standard Oil Company", "kind": "office", "role": "seat", "point": POINT, "precision": "approximate", "radius": 100,
           "source": "rep", "quote": QUOTE}
    code, out = call("POST", "/geo/site", {**ask, "quote": "Invented words."})
    assert code == 400 and "word for word" in out["error"]
    code, pre = call("POST", "/geo/site", ask)
    assert code == 200 and pre["lines"][0] == "Office · Seat: a point at 7.5000, 5.0000 = main place" and not geolinks(root)
    code, done = call("POST", "/geo/site", {**ask, "confirm": True})
    assert code == 200 and done["written"] == 2 and done["entity"] and geolinks(root)[0]["properties"]["kind"] == ["office"]
    code, out = call("GET", "/geo/inside?near=5.0,7.5&km=2")
    assert code == 200 and [r["t"] for r in out["rows"]] == ["Standard Oil Company", "Cleveland"][:len(out["rows"])] or {"Standard Oil Company"} <= {r["t"] for r in out["rows"]}
    box = {"type": "Polygon", "coordinates": [[[4, 7], [6, 7], [6, 8], [4, 8], [4, 7]]]}
    code, out = call("GET", "/geo/inside?within=" + urllib.request.quote(json.dumps(box)))
    assert code == 200 and "Standard Oil Company" in {r["t"] for r in out["rows"]}
    assert call("GET", "/geo/inside")[0] == 404
    code, out = call("GET", "/geo/entries?q=salamah&s=Vessel")
    assert [h["t"] for h in out] == ["Al Salamah"] and call("GET", "/geo/entries?q=salamah&s=Airplane")[1] == []
