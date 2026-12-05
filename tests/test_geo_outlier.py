"""The build's outlier check (plans/geo-context.md §4, §6): a place set against the other places of its source.
A tiny register is built here (Westland and Eastland, each with a region called Georgetown); nothing is downloaded."""
import atexit
import json
import shutil
import tempfile
from pathlib import Path

import pytest

from hydra.archive import layout
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.geo import countries, bind, fit, query, register, registerdata
from hydra.review import verdicts as vd
from hydra.universe import build as ubuild

from test_geo_aspects import region
from test_register import RAW, box

ADMIN1 = json.dumps({"type": "FeatureCollection", "features": [
    region("Georgetown", "WL-02", "Q12", box(0, 0, 10, 5), [5, 2.5]),
    region("Northmark", "WL-01", "Q11", box(0, 5, 10, 10), [5, 7.5]),
    region("Georgetown", "EL-01", "Q21", box(10, 0, 20, 10), [15, 5])]}).encode()

DOC = {"id": "rep", "schema": "Document", "properties": {"title": ["Report on the two lands"]}}
DOC2 = {"id": "rep2", "schema": "Document", "properties": {"title": ["Another report"]}}
P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
WEST = [("alpha", 1, 1), ("bravo", 2, 3), ("charlie", 4, 2), ("delta", 6, 4), ("echo", 8, 1)]


@pytest.fixture(scope="module", autouse=True)
def reg(tmp_path_factory):
    home = tmp_path_factory.mktemp("register")
    (home / "adm0.json.gz").write_bytes(registerdata.pack_adm0(RAW))
    (home / "admin1.json.gz").write_bytes(registerdata.pack_admin1(ADMIN1))
    mp = pytest.MonkeyPatch()
    mp.setenv("HYDRA_REGISTER_DIR", str(home))
    mp.setattr(register, "_STORE", None)
    adm0 = {e["p"]["key"].split(":", 1)[1].lower(): [e["p"]["name"], *e["p"]["at"]]
            for e in register.store().layer("adm0").entries if e["p"]["key"].startswith("iso3166:")}
    mp.setattr(countries, "countries", lambda: adm0)          # the stand-in's countries, as hydra's own table would give them
    yield home
    mp.undo()


_BUILT: dict = {}


def archive(tmp_path, east=True, notes=None, west_docs=("rep",), extra=()):
    """A built archive: five Westland places citing `west_docs`, an Eastland Georgetown (by register key) citing `rep`,
    and three events held there."""
    key = json.dumps([east, notes, west_docs, extra], default=str)
    if key not in _BUILT:
        holder = tempfile.mkdtemp(prefix="geo-fit-")
        atexit.register(shutil.rmtree, holder, True)
        src = Path(holder) / "fit"
        hinit.create(src, name="fit", prefix="f")
        (src / layout.SOURCE_ENTRIES).mkdir(parents=True, exist_ok=True)
        (src / layout.SOURCE_ENTRIES / "docs.json").write_text(json.dumps([DOC, DOC2]), encoding="utf-8")
        recs = [P(n, "Place", name=n.title(), latitude=str(la), longitude=str(lo), placeType="town", sources=list(west_docs))
                for n, la, lo in WEST]
        if east:
            recs += [P("geo-el", "Place", name="Georgetown", upstream="iso3166:EL-01", placeType="town", sources=["rep"],
                       **({"notes": notes} if notes else {}))]
            for i in (1, 2, 3):
                recs += [P(f"ev{i}", "Event", name=f"Meeting {i}", sources=["rep"]),
                         P(f"s{i}", "GeoLink", entity=f"ev{i}", location="geo-el", role="event")]
        recs += list(extra)
        (src / "collections" / "geo.json").write_text(json.dumps(recs), encoding="utf-8")
        if east:
            register.store().keep(src, ["iso3166:EL-01"])          # what binding the Place wrote beside it
        assert cli(["build", str(src)]) == 0
        assert cli(["universe", str(src), "build"]) == 0
        _BUILT[key] = src
    root = tmp_path / "fit"
    shutil.copytree(_BUILT[key], root)
    return root


def findings(root, code=None):
    return [f for f in query.load(root).findings if code is None or f["code"] == code]


def test_a_lone_foreign_place_is_flagged_with_its_namesake(tmp_path):
    root = archive(tmp_path)
    got = findings(root, fit.STRONG)
    assert len(got) == 1 and got[0]["level"] == "warning" and got[0]["title"] == "Georgetown"
    assert "the only Eastland place" in got[0]["message"] and "Georgetown · Westland" in got[0]["message"]
    assert [a["key"] for a in got[0]["alternatives"]] == ["iso3166:WL-02"]
    prof = json.loads((root / layout.GEO_PARSED / "profiles.json").read_text(encoding="utf-8"))
    assert any(p["cc"].get("wl") == 5 for k, p in prof.items() if k != fit.ARCHIVE)


def test_events_located_through_the_place_do_not_vouch_for_it(tmp_path):
    root = archive(tmp_path)                               # three events sit at the Eastland Georgetown
    row = next(r for r in query.load(root).rows.values() if r["title"] == "Meeting 1")
    assert row["primary"] and len(findings(root, fit.STRONG)) == 1


def test_a_stated_country_is_not_flagged(tmp_path):
    root = archive(tmp_path, notes="The meeting was held in Georgetown, Eastland.")
    assert findings(root, fit.STRONG) == [] and findings(root, fit.SOFT) == []


def test_a_kept_answer_silences_it(tmp_path):
    root = archive(tmp_path)
    body = findings(root, fit.STRONG)[0]["body"]
    bind.keep(root, body)
    assert findings(root, fit.STRONG) == [] and body in fit.kept(root)


def test_a_thin_document_is_judged_by_the_archive(tmp_path):
    root = archive(tmp_path, west_docs=("rep2",))           # `rep` holds only Georgetown: the archive's five decide
    got = findings(root, fit.STRONG)
    assert len(got) == 1 and got[0]["doc"] == fit.ARCHIVE
    quiet = archive(tmp_path / "q", extra=[P("only", "Place", name="Only", latitude="3", longitude="3")], west_docs=("rep2",))
    assert findings(quiet, fit.STRONG)                      # the same, with another place in the archive


class Ctx:
    """The questions the check asks of the build, answered from a table."""
    def __init__(self, namesakes=None):
        self.n = namesakes or {}

    def kept(self, b): return False
    def stated(self, b, cc, region): return False
    def region_text(self, b, region): return False
    def country_name(self, cc): return cc.upper()
    def namesakes(self, name, cc): return self.n.get((name, cc), [])


def place(body, name, cc, region, docs=("d",)):
    return {"body": body, "name": name, "cc": cc, "region": region, "docs": list(docs)}


def test_a_multi_country_source_stays_quiet():
    """Al Waleed's shape: places in six countries. Toronto has a namesake in Ohio, but no Ohio place backs it."""
    spread = [("Riyadh", "sa", "Riyadh"), ("Jeddah", "sa", "Makkah"), ("London", "gb", "England"), ("Paris", "fr", "Ile-de-France"),
              ("New York", "us", "New York"), ("Toronto", "ca", "Ontario"), ("Haifa", "il", "Haifa"), ("Dammam", "sa", "Eastern")]
    placed = [place(f"b{i}", n, cc, r) for i, (n, cc, r) in enumerate(spread)]
    ctx = Ctx({("Toronto", "us"): [{"key": "geonames:1", "where": "Toronto · Ohio · United States", "region": "Ohio"}]})
    assert fit.outliers(placed, fit.profiles(placed), ctx) == []


def test_soft_flag_without_a_namesake():
    placed = [place(f"u{i}", f"Town{i}", "us", "Texas") for i in range(7)] + [place("taif", "Taif", "sa", "Makkah")]
    got = fit.outliers(placed, fit.profiles(placed), Ctx())
    assert [(f["code"], f["level"], f["body"]) for f in got] == [(fit.SOFT, "info", "taif")]
    assert "100%" in got[0]["message"] or "%" in got[0]["message"]


def test_a_namesake_without_support_in_its_region_is_not_a_strong_flag():
    placed = [place(f"u{i}", f"Town{i}", "us", "Texas") for i in range(5)] + [place("g", "Georgetown", "gy", "Demerara")]
    ctx = Ctx({("Georgetown", "us"): [{"key": "geonames:2", "where": "Georgetown · Kentucky · United States", "region": "Kentucky"}]})
    assert [f["code"] for f in fit.outliers(placed, fit.profiles(placed), ctx)] == [fit.SOFT]
    placed[0]["region"] = "Kentucky"                        # a place of the source in that region: now it backs the namesake
    assert [f["code"] for f in fit.outliers(placed, fit.profiles(placed), ctx)] == [fit.STRONG]


def test_site_preview_warns(tmp_path):
    root = archive(tmp_path, east=False, extra=[P("ev9", "Event", name="Georgetown meeting", sources=["rep"])])   # five Westland places
    plan = bind.plan_site(root, [{"entity": "Georgetown meeting", "location": {"register": "iso3166:EL-01"}, "role": "event",
                                  "sources": ["rep"]}])
    assert not plan["errors"], plan["errors"]
    assert [w["code"] for w in plan["warnings"]] == [fit.STRONG]
    assert plan["geolinks"][0]["warnings"] and "Georgetown" in plan["warnings"][0]["alternatives"][0]["where"]


def test_resolve_with_context_returns_fit(tmp_path, monkeypatch):
    root = archive(tmp_path, east=False)
    two = [{"key": "iso3166:EL-01", "keys": ["iso3166:EL-01"], "name": "Georgetown", "level": "adm1", "score": 1.0,
            "within": ["iso3166:EL"], "at": [15, 5]},
           {"key": "iso3166:WL-02", "keys": ["iso3166:WL-02"], "name": "Georgetown", "level": "adm1", "score": 1.0,
            "within": ["iso3166:WL"], "at": [5, 2.5]}]
    monkeypatch.setattr(register.Store, "match", lambda self, name, scope=None, level=None: [dict(c) for c in two])
    monkeypatch.setattr(fit, "read_profiles", lambda r: {})
    none = bind.resolve(root, name="Georgetown")
    assert none["ask"] and none["pick"] is None and all("fit" in c and "where" in c for c in none["candidates"])
    got = bind.resolve(root, name="Georgetown", context={"quote": "the governor of Westland spoke", "guessed": "wl"})
    assert got["pick"] == "iso3166:WL-02" and not got["ask"]
    stated = bind.resolve(root, name="Georgetown", scope="iso3166:EL")        # a stated country filters the rest out
    assert stated["pick"] == "iso3166:EL-01"


def test_repoint_moves_every_geolink(tmp_path):
    root = archive(tmp_path)
    body = findings(root, fit.STRONG)[0]["body"]
    out = bind.repoint(root, body, "iso3166:WL-02")
    assert out["key"] == "iso3166:WL-02"
    m = query.load(root)
    ev = next(r for r in m.rows.values() if r["title"] == "Meeting 1")
    assert ev["centroid"][0] < 10                           # drawn in Westland now: its GeoLink names the Place
    assert findings(root, fit.STRONG) == []


def test_an_outlier_place_is_marked_odd(tmp_path):
    from hydra.wiki import site
    from hydra.wiki.links import Links
    from hydra.wiki.pages import geopost
    from hydra.wiki.views import geomap
    root = archive(tmp_path)
    w = site.Wiki(root)
    m = geomap.model(w, Links(static=False))
    flag = findings(root, fit.STRONG)[0]
    ev = next(b for b, x in m["entities"].items() if x["t"] == "Meeting 1")
    assert m["odd"][ev]["lv"] == "w" and m["odd"][ev]["p"] == flag["body"] and m["odd"][ev]["m"] == flag["message"]
    assert m["odd"][ev]["alt"][0]["key"] == "iso3166:WL-02"
    assert {f["properties"].get("od") for f in m["features"]["features"] if f["properties"]["e"] == ev} == {"w"}
    pre = geopost.repoint(root, {"place": flag["body"], "register": "iso3166:WL-02"})
    assert pre["ok"] and pre["key"] == "iso3166:WL-02" and findings(root, fit.STRONG)       # a preview writes nothing


def test_a_place_fit_answer_runs_the_options_action(tmp_path):
    from hydra.api import Ctx, registry
    from hydra.api import questions as qapi  # noqa: F401
    from hydra.review import questions as Q
    root = archive(tmp_path)
    q = query.questions(root)[0]
    ask = registry.get("ask_person")(Ctx(root, actor="agent:test", confirm=True), q)
    qid = ask["result"]["id"]
    assert Q.find(root, qid)["actions"][q["options"][0]]["do"] == "repoint"
    out = registry.get("answer_question")(Ctx(root, actor="person", confirm=True), {"id": qid, "choice": q["options"][0]})
    assert out["result"]["did"]["key"] == "iso3166:WL-02" and findings(root, fit.STRONG) == []


def test_the_flag_is_a_question_with_its_actions(tmp_path):
    root = archive(tmp_path)
    q = query.questions(root)
    assert len(q) == 1 and q[0]["kind"] == "place-fit"
    assert q[0]["options"][0].startswith("Georgetown · Westland") and q[0]["options"][-2:] == ["Keep Eastland", "Not stated"]
    assert q[0]["actions"][q[0]["options"][0]]["do"] == "repoint" and q[0]["actions"]["Keep Eastland"]["do"] == "keep"
    assert "Not stated" not in q[0]["actions"]
