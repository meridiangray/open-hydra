"""geo/fit.py: which place a name means, by what the document says around it (plans/geo-context.md §3, §6).
Pure: candidates are dicts, no register, no network."""
from hydra.geo import fit
from hydra.geo.fit import Signals


def cand(name, parts, cc, lat, lon, imp=0.0, **more):
    return {"name": name, "parts": [name, *parts], "cc": cc, "region": parts[-2] if len(parts) > 1 else None,
            "lat": lat, "lon": lon, "importance": imp, "key": f"osm:{cc}/{lat}", **more}


GY = cand("Georgetown", ["Demerara-Mahaica", "Guyana"], "gy", 6.80, -58.15, 0.575)
GY_AGAIN = cand("Georgetown", ["Demerara-Mahaica", "Guyana"], "gy", 6.80, -58.15, 0.575, key="osm:relation/18902918")
KY = cand("Georgetown", ["Scott County", "Kentucky", "United States"], "us", 38.21, -84.56, 0.534)
DC = cand("Georgetown", ["Washington", "District of Columbia", "United States"], "us", 38.91, -77.07, 0.30)


def test_georgetown_with_a_us_context_resolves_to_dc():
    sig = Signals(guessed="us", text="a bar in Georgetown, in the Washington area", doc={"n": 41, "cc": {"us": 41}, "adm1": {}})
    got = fit.rank([GY, KY, DC], sig)
    assert got["pick"]["region"] == "District of Columbia" and not got["ask"]
    assert got["ranked"][0]["fit"] - got["ranked"][1]["fit"] >= fit.MIN_LEAD and got["pick"]["fit"] >= fit.MIN_FIT
    assert any("Washington" in w for w in got["pick"]["why"])


def test_georgetown_with_a_guyana_context_resolves_to_guyana():
    sig = Signals(text="the Demerara river steamer left Georgetown", doc={"n": 6, "cc": {"gy": 6}, "adm1": {}})
    got = fit.rank([GY, KY, DC], sig)
    assert got["pick"]["cc"] == "gy" and not got["ask"]


def test_ambiguous_with_no_context_is_no_link_and_a_question():
    got = fit.rank([GY, KY, DC], Signals())
    assert got["pick"] is None and got["ask"] and len(got["ranked"]) == 3


def test_population_never_decides_across_countries():
    got = fit.rank([GY, KY], Signals())                 # .575 against .534: the bigger one does not win
    assert got["pick"] is None and got["ask"]
    assert got["ranked"][0]["fit"] == got["ranked"][1]["fit"] == 0


def test_one_place_twice_is_one_candidate():
    got = fit.rank([GY, GY_AGAIN, KY], Signals())       # the 11-22 hits: Guyana's city and its boundary, then Kentucky
    assert len(got["ranked"]) == 2 and got["pick"] is None and got["ask"]
    assert len(fit.merge_near([GY, GY_AGAIN, KY])) == 2


def test_same_country_namesakes_break_by_region():
    fl = cand("Titusville", ["Brevard County", "Florida", "United States"], "us", 28.61, -80.81, 0.49)
    pa = cand("Titusville", ["Crawford County", "Pennsylvania", "United States"], "us", 41.63, -79.67, 0.44)
    doc = {"n": 20, "cc": {"us": 18}, "adm1": {"us/pennsylvania": 10}}
    got = fit.rank([fl, pa], Signals(guessed="us", text="the oil regions of Pennsylvania", doc=doc))
    assert got["pick"]["region"] == "Pennsylvania"
    bare = fit.rank([fl, pa], Signals(guessed="us", doc=doc))      # no region word on the page: the margin is too small
    assert bare["pick"] is None and bare["ask"]


def test_a_stated_country_filters():
    got = fit.rank([GY, KY, DC], Signals(country="gy"))
    assert [c["cc"] for c in got["ranked"]] == ["gy"] and got["pick"]["cc"] == "gy"


def test_a_lone_place_needs_support_for_its_country():
    assert fit.rank([KY], Signals())["ask"]
    assert fit.rank([KY], Signals(guessed="us"))["pick"]["region"] == "Kentucky"
    assert fit.rank([KY], Signals(), lone_ok=lambda c: c["importance"] > 0.5)["pick"]


def test_home_and_publisher_are_weak_hints_only():
    got = fit.rank([GY, KY], Signals(home="us"))
    assert got["pick"] is None                                  # +0.5 is under the 2.0 a pick needs
    assert got["ranked"][0]["cc"] == "us"


def test_a_hyphenated_region_is_named_by_one_of_its_halves():
    pts, why = fit.score(GY, Signals(text="up the demerara river"))
    assert pts == fit.REGION_WORD and why
