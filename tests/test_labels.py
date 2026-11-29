"""Labelling (design D9): the `kind:value` grammar, the preview, each section's write path, the source rule, publish_one,
and the page's routes. Writes go to a throwaway archive built here; nothing leaves the machine."""
import http.client
import json
import threading

import pytest

from hydra.api import mint
from hydra.enrich import labels
from hydra.archive import layout
from hydra.cli import init as hinit
from hydra.geo import aspects
from hydra.universe import build as ubuild, review, table
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.labels import labelling
from hydra_mcp import core

P = lambda s, **p: {"schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
TEXT = "Vale Holdings is chaired by Ann Lee. Atlas Group owns Vale Holdings. Governor of Northmark and Governor of Southmark serve Westland."


@pytest.fixture
def arch(built):
    return core.open_archive(str(built("labels", _make, "lab")))


def _make(root):
    hinit.create(root, name="lab", prefix="lab", universe=True)
    root = core.open_archive(str(root))
    src = core.ingest(root, [P("Company", name="Vale Holdings", country="gb"), P("Company", name="Atlas Group"),
                             P("Person", name="Ann Lee"), P("Position", name="Governor of Northmark", country="wl"),
                             P("Position", name="Governor of Southmark", country="wl"),
                             P("PublicBody", name="Ministry of Works")],
                      {"text": TEXT, "title": "A note"}, "base")
    assert src["saved"], src

    ubuild.build(root)
    return root


def src(root):
    return next(s["id"] for s in labels.sources_of(root, list(labels._pages(root).values())) if s["title"] == "A note")


def body(root, title):
    return next(b for b, p in labels._pages(root).items() if p["title"] == title)


def titles(plan_):
    return {e["title"]: [(r["token"], r["ok"]) for r in e["rows"]] for e in plan_["entries"]}


# ---- the grammar -----------------------------------------------------------------------------------------------

def test_parse_reads_kind_modifier_value_and_quotes():
    got = labels.parse('place:US-NY place:seat@40.7,-73.9 org:Member@"H-c0-abc" arch:no@company drop:rec@mem-1')
    assert [(t["kind"], t["mod"], t["value"]) for t in got] == [
        ("place", "", "US-NY"), ("place", "seat", "40.7,-73.9"), ("org", "Member", "H-c0-abc"), ("tag", "no", "company"),
        ("drop", "rec", "mem-1")]
    assert [labels.render(t) for t in got][:2] == ["place:US-NY", "place:seat@40.7,-73.9"]
    q = labels.parse('org:"Ministry of Works"')
    assert q[0]["value"] == "Ministry of Works" and labels.render(q[0]) == 'org:"Ministry of Works"'


@pytest.mark.parametrize("text, said", [("nope:x", "unknown kind"), ("place", "not a token"), ("place:", "not a token"),
                                        ("place:US-NY stray", "not a token"), ("tag:@x", "modifier goes before")])
def test_bad_tokens_are_refused_by_name(text, said):
    with pytest.raises(labels.LabelError, match=said):
        labels.parse(text)


# ---- tag: a judgement, no source ---------------------------------------------------------------------------

def test_a_tag_previews_then_decides_and_publishes_the_h_first(arch, monkeypatch):
    b = body(arch, "Ministry of Works")
    got = labels.plan(arch, ["Ministry of Works"], "tag:government-body")
    assert got["ok"] and not got["needs_source"] and got["entries"][0]["rows"][0]["line"].startswith("Government body: is one")
    calls = []
    real = review.publish_one
    monkeypatch.setattr(review, "publish_one", lambda root, b_, by="": calls.append(b_) or real(root, b_, by=by))
    out = labels.apply(arch, ["Ministry of Works"], "tag:government-body")
    assert out["written"] and b in calls
    assert (table.load(arch).get(b) or {}).get("state") == "p"
    from hydra.shape import archetypes
    assert archetypes.decisions(arch)[b] == {"government-body": "yes"}
    labels.apply(arch, [b], "tag:no@government-body")
    assert archetypes.decisions(arch)[b] == {"government-body": "no"}
    with pytest.raises(labels.LabelError, match="no tag"):
        labels.apply(arch, [b], "tag:nonesuch")


# ---- facts need a kept source the entry's own records cite -----------------------------------------------------

def test_a_fact_asks_for_a_source_and_refuses_one_the_entry_does_not_cite(arch):
    got = labels.plan(arch, ["Atlas Group"], "country:gb")
    assert got["needs_source"] and not got["ok"] and got["entries"][0]["rows"][0]["error"].startswith("needs a kept source")
    assert [s["id"] for s in got["sources"]] == [src(arch)]
    with pytest.raises(labels.LabelError, match="no source 'no-such-source'"):      # refused at the preview, not half-way through a write
        labels.plan(arch, ["Atlas Group"], "country:gb", "no-such-source")
    with pytest.raises(labels.LabelError, match="nothing written"):
        labels.apply(arch, ["Atlas Group"], "country:gb")
    assert labels.plan(arch, ["Vale Holdings"], "country:nationality@gb", src(arch))["entries"][0]["rows"][0]["error"] == "no record of this entry has a nationality"


def test_a_membership_is_a_record_with_the_source_and_checks(arch):
    ann, vale = body(arch, "Ann Lee"), body(arch, "Vale Holdings")
    got = labels.plan(arch, [ann], f"org:Chair@{vale}", src(arch))
    assert got["ok"] and got["entries"][0]["rows"][0]["line"] == "Chair of Vale Holdings"
    out = labels.apply(arch, [ann], f"org:Chair@{vale}", src(arch))
    assert out["written"] == [f"org:Chair@{vale}: 1 membership(s)"]
    mine = sorted((arch / layout.COLLECTIONS_DIR).glob(f"{labels.COLLECTION}-*.json"))
    recs = json.loads(mine[0].read_text(encoding="utf-8"))
    assert recs[0]["schema"] == "Membership" and recs[0]["properties"]["role"] == ["Chair"]
    import time
    time.sleep(1.1)                                           # a second apply is a collection of its own
    again = labels.apply(arch, [body(arch, "Atlas Group")], f"org:Owner@{vale}", src(arch))
    assert again["written"] and len(list((arch / layout.COLLECTIONS_DIR).glob(f"{labels.COLLECTION}-*.json"))) == 2


def test_a_parent_sets_the_parent_property_on_the_entrys_record(arch):
    vale, atlas = body(arch, "Vale Holdings"), body(arch, "Atlas Group")
    out = labels.apply(arch, [vale], f"org:{atlas}", src(arch))
    assert "1 record(s) amended" in out["written"][0]
    recs = json.loads((arch / layout.COLLECTIONS_DIR / "base.json").read_text(encoding="utf-8"))
    rec = next(r for r in recs if r["properties"].get("name") == ["Vale Holdings"])
    assert rec["properties"]["parent"] and src(arch) in rec["properties"]["sources"]
    person = labels.plan(arch, ["Governor of Northmark"], f"org:{atlas}", src(arch))
    assert not person["ok"] and "no parent" in person["entries"][0]["rows"][0]["error"]


def test_a_country_is_added_to_the_record_with_its_source(arch):
    out = labels.apply(arch, [body(arch, "Ann Lee")], "country:nationality@us", src(arch))
    assert "amended" in out["written"][0]
    recs = json.loads((arch / layout.COLLECTIONS_DIR / "base.json").read_text(encoding="utf-8"))
    ann = next(r for r in recs if r["properties"].get("name") == ["Ann Lee"])
    assert ann["properties"]["nationality"] == ["us"]
    assert not labels.plan(arch, ["Ann Lee"], "country:nationality@us", src(arch))["ok"]       # already says it
    assert not labels.plan(arch, ["Ann Lee"], "country:xyz", src(arch))["ok"]


# ---- post: the rank ladder ----------------------------------------------------------------------------------------

def test_a_post_joins_a_rung_or_sits_above_or_below_one(arch):
    labels.apply(arch, ["Governor of Northmark"], "post:Governor")
    ladder, _ = labels._ladder(arch)
    assert ladder["Governor"]["titles"] == ["Governor of Northmark"]
    out = labels.plan(arch, ["Governor of Southmark"], "post:below@Governor")
    assert out["ok"] and out["entries"][0]["rows"][0]["line"] == "Sits below Governor as a new rung, Governor of Southmark"
    labels.apply(arch, ["Governor of Southmark"], "post:below@Governor")
    ladder, _ = labels._ladder(arch)
    assert ladder["Governor of Southmark"]["below"] == ["Governor"]
    assert not labels.plan(arch, ["Governor of Southmark"], "post:above@Nowhere")["ok"]
    assert not labels.plan(arch, ["Governor of Northmark"], "post:above@Governor")["ok"]          # already that rung


# ---- place: through D5's `site`, a point or a register key ------------------------------------------------------------

def test_a_point_is_linked_for_each_entry_under_the_fitting_aspect(arch):
    got = labels.plan(arch, ["Governor of Northmark", "Vale Holdings"], "place:seat@51.5,-0.12")
    assert got["ok"] and all("a point at 51.5000, -0.1200" in e["rows"][0]["line"] for e in got["entries"])
    labels.apply(arch, ["Governor of Northmark", "Vale Holdings"], "place:seat@51.5,-0.12")
    a = {x["role"]: x for x in aspects.aspects(arch, "Vale Holdings")["aspects"]}
    assert a["seat"]["state"] == "filled"
    assert not labels.plan(arch, ["Vale Holdings"], "place:seat@95,0")["ok"]
    assert not labels.plan(arch, ["Vale Holdings"], "place:nowhere@51.5,-0.12")["ok"]


# ---- the whole plan or nothing ------------------------------------------------------------------------------------

def test_one_bad_row_writes_nothing(arch):
    from hydra.shape import archetypes
    with pytest.raises(labels.LabelError, match="nothing written"):
        labels.apply(arch, ["Ann Lee", "Vale Holdings"], "tag:government-body drop:rec@nonesuch")
    assert not archetypes.decisions(arch)


def test_an_entry_is_named_by_h_body_or_title_and_must_be_one(arch):
    assert labels.plan(arch, [body(arch, "Ann Lee")], "tag:government-body")["entries"][0]["title"] == "Ann Lee"
    with pytest.raises(labels.LabelError, match="no entry"):
        labels.plan(arch, ["Nobody"], "tag:government-body")
    with pytest.raises(labels.LabelError, match="at least one"):
        labels.plan(arch, [], "tag:government-body")


# ---- the page and its routes --------------------------------------------------------------------------------------------

def test_the_page_carries_the_filter_the_list_and_every_section(arch):
    w = site.Wiki(arch)
    w.writable = True
    html = labelling.render(w, Links(static=False))
    assert "class=vside" in html and "data-right-rail" in html and "id=lb-list" not in html and "id=lb-tabs" in html and "id=lb-cmd" not in html and "id=vside-data" in html
    data = json.loads(html.split("id=lb-data>")[1].split("</script>")[0])
    assert set(data["kinds"]) == {"place", "org", "post", "tag", "drop", "own", "evt", "kin"} and len(data["bodies"]) >= 5
    assert any(a["id"] == "government-body" for a in data["tags"]) and "id=lb-card" in html and "lb-secs" in html
    assert "<a href='/labelling'" in w.render_home(Links(static=False)) and "/labelling" not in w.render_home(Links(static=True))


class Live:
    def __init__(self, root, writable=True):
        self.httpd, self.wiki = site.serve(root, 0, writable=writable)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def post(self, route, data, ok=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("POST", route, json.dumps(data), {"Content-Type": "application/json", **({"X-Hydra-Review": "1"} if ok else {})})
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_the_routes_preview_then_apply_under_the_same_checks_as_the_other_writes(arch):
    s = Live(arch)
    try:
        ask = {"entries": ["Ministry of Works"], "tokens": "tag:government-body"}
        assert s.post("/labelling/preview", ask, ok=False)[0] == 403
        code, out = s.post("/labelling/preview", ask)
        assert code == 200 and out["ok"] and out["entries"][0]["rows"][0]["ok"]
        from hydra.shape import archetypes
        assert not archetypes.decisions(arch)                                # a preview writes nothing
        assert s.post("/labelling/apply", {**ask, "tokens": "tag:nonesuch"})[0] == 400
        code, out = s.post("/labelling/apply", ask)
        assert code == 200 and out["written"] and archetypes.decisions(arch)
        assert s.post("/labelling/preview", {"entries": "x", "tokens": "a:b"})[0] == 400
    finally:
        s.stop()
    r = Live(arch, writable=False)
    try:
        assert r.post("/labelling/apply", ask)[0] == 403
    finally:
        r.stop()


def test_vocabulary_lists_what_autocomplete_offers(arch):
    v = labels.vocabulary(arch)
    assert "government-body" in {a["id"] for a in v["tags"]} and {"seat", "country"} <= {r["id"] for r in v["roles"]} and "badges" not in v


def test_a_record_match_pins_a_hint_rule_to_one_entry_not_its_namesakes():
    from hydra.shape import rules
    when = rules.match_to_when({"record": ["a1", "a2"]})
    assert rules.hint_match(when, {}, "Company", record="a2")
    assert not rules.hint_match(when, {"name": ["Same Name"]}, "Company", record="b1")
    assert rules.match_to_when({"record": "a1"}) == {"all": [{"record_is": ["a1"]}]}


def test_a_post_is_only_for_a_position_never_a_company(arch):
    got = labels.plan(arch, ["Vale Holdings", "Governor of Northmark"], "post:Governor")
    rows = {e["title"]: e["rows"][0] for e in got["entries"]}
    assert not got["ok"] and rows["Vale Holdings"]["error"] == "only a position takes a post" and rows["Governor of Northmark"]["ok"]
    with pytest.raises(labels.LabelError, match="nothing written"):
        labels.apply(arch, ["Vale Holdings"], "post:Governor")
    assert "Vale Holdings" not in (arch / layout.POSITIONS).read_text(encoding="utf-8") if (arch / layout.POSITIONS).is_file() else True


# ---- D20: tag alias, standard codes, removal, post held, country as a place -----------------------------------------

def test_arch_is_the_old_word_for_tag():
    t = labels.parse("arch:government-body")[0]
    assert t["kind"] == "tag" and labels.render(t) == "tag:government-body"


def test_the_code_table_is_the_inverse_of_the_wikidata_map_plus_the_link_codes():
    from hydra.schema import wdprops
    t = wdprops.table()
    assert t["birthDate"] == "P569" and t["nationality"] == "P27" and t["parent"] == "P749"
    assert t["Membership.organization"] == "P463" and t["GeoLink.seat"] == "P159" and wdprops.code("nonsense") is None


def test_a_membership_and_a_parent_carry_their_standard_code(arch):
    sid = src(arch)
    got = labels.plan(arch, ["Ann Lee"], "org:Member@" + body(arch, "Vale Holdings"), sid)
    assert got["ok"] and got["entries"][0]["rows"][0]["wd"] == "P463"
    labels.apply(arch, ["Ann Lee"], "org:Member@" + body(arch, "Vale Holdings"), sid)
    rec = next(r for _f, r in labels._records(arch).values() if r["schema"] == "Membership")
    assert rec["_meta"]["wd"] == {"organization": "P463"}
    labels.apply(arch, ["Vale Holdings"], "org:" + body(arch, "Atlas Group"), sid)
    mine = next(r for _f, r in labels._records(arch).values() if (r.get("properties") or {}).get("name") == ["Vale Holdings"])
    assert mine["_meta"]["wd"]["parent"] == "P749"


def test_a_country_is_a_place_with_the_aspect_country_and_carries_its_code(arch):
    sid = src(arch)
    got = labels.plan(arch, ["Vale Holdings"], "place:country@iso3166:US", sid)
    assert got["ok"] and got["needs_source"] and got["entries"][0]["rows"][0]["wd"] == "P17"
    labels.apply(arch, ["Vale Holdings"], "place:country@iso3166:US", sid)
    mine = next(r for _f, r in labels._records(arch).values() if (r.get("properties") or {}).get("name") == ["Vale Holdings"])
    assert "us" in mine["properties"]["country"] and mine["_meta"]["wd"]["country"] == "P17"
    assert not labels.plan(arch, ["Vale Holdings"], "place:country@geonames:1", sid)["ok"]


def test_a_removal_previews_then_drops_a_relationship_and_a_value(arch):
    sid = src(arch)
    labels.apply(arch, ["Ann Lee"], "org:Member@" + body(arch, "Vale Holdings"), sid)
    ann = body(arch, "Ann Lee")
    link = labels.card_data(arch, ann)["links"][0]
    assert link["schema"] == "Membership"
    assert labels.plan(arch, [ann], f"drop:rec@{link['id']}")["ok"]
    assert not labels.plan(arch, [ann], "drop:rec@nonesuch")["ok"]
    labels.apply(arch, [ann], f"drop:rec@{link['id']}")
    assert not labels.card_data(arch, ann)["links"]
    vale = body(arch, "Vale Holdings")
    labels.apply(arch, [vale], "drop:country@gb")
    assert "country" not in next(r for _f, r in labels._records(arch).values() if (r.get("properties") or {}).get("name") == ["Vale Holdings"])["properties"]


def test_a_person_holds_a_position_with_dates(arch):
    sid = src(arch)
    gov = body(arch, "Governor of Northmark")
    got = labels.plan(arch, ["Ann Lee"], f"post:2017..2020@{gov}", sid)
    assert got["ok"] and got["entries"][0]["rows"][0]["line"] == "Holds Governor of Northmark, 2017 to 2020"
    labels.apply(arch, ["Ann Lee"], f"post:2017..2020@{gov}", sid)
    occ = next(r for _f, r in labels._records(arch).values() if r["schema"] == "Occupancy")
    assert occ["properties"]["startDate"] == ["2017"] and occ["_meta"]["wd"] == {"post": "P39"}
    assert not labels.plan(arch, ["Vale Holdings"], f"post:hold@{gov}", sid)["ok"]          # only a person holds a post


def test_a_place_from_the_register_is_listed_with_its_chain_and_searchable(arch):
    w = site.Wiki(arch)
    assert isinstance(labelling.places(w, "Saudi"), list)
    assert labelling.places(w, "x") == []


def test_parse_dedupes_places():
    toks = labels.parse("place:born@iso3166:SA place:born@iso3166:SA-02 place:residence@geonames:1 place:residence@geonames:1 place:residence@geonames:2")
    assert [(t["mod"], t["value"]) for t in toks] == [("born", "iso3166:SA-02"), ("residence", "geonames:1"), ("residence", "geonames:2")]


# ---- L6-tabs: the tabs' own tokens -------------------------------------------------------------------------------

def test_a_quoted_modifier_reads_back_as_a_modifier():
    t = labels.parse('org:"link=works;role=Board member;from=2016"@H-c0-abc')
    assert (t[0]["mod"], t[0]["value"]) == ("link=works;role=Board member;from=2016", "H-c0-abc")
    assert labels.render(t[0]) == 'org:"link=works;role=Board member;from=2016"@H-c0-abc'
    assert labels.parse(labels.render(t[0]))[0]["mod"] == t[0]["mod"]


def test_an_org_link_has_a_type_a_role_and_years(arch):
    ann, vale, atlas = body(arch, "Ann Lee"), body(arch, "Vale Holdings"), body(arch, "Atlas Group")
    sid = src(arch)
    got = labels.plan(arch, [ann], f'org:"link=member;role=Chair of Vale;from=2015;to=2019"@{vale}', sid)
    assert got["ok"] and got["entries"][0]["rows"][0]["line"] == "Member of Vale Holdings (Chair of Vale), 2015 to 2019"
    owns = labels.plan(arch, [vale], f'org:"link=owns;from=2016"@{atlas}', sid)["entries"][0]["rows"][0]
    assert owns["ok"] and owns["line"] == "Owns Atlas Group, 2016"
    labels.apply(arch, [ann], f'org:"link=works;role=Advisor;from=2016"@{vale}', sid)
    emp = next(r for _f, r in labels._records(arch).values() if r["schema"] == "Employment")
    assert emp["properties"]["role"] == ["Advisor"] and emp["properties"]["startDate"] == ["2016"]
    assert "Advisor" in labels.vocabulary(arch)["link_roles"]["works"]
    assert not labels.plan(arch, [vale], f'org:"link=works"@{atlas}', sid)["ok"]            # a company is not an employee
    assert "link=" in labels.plan(arch, [ann], f'org:"link=nonesuch"@{vale}', sid)["errors"][0]
    assert "year" in labels.plan(arch, [ann], f'org:"link=member;from=soon"@{vale}', sid)["errors"][0]


def test_a_tag_line_does_not_carry_its_fit(arch):
    line = labels.plan(arch, ["Ministry of Works"], "tag:government-body")["entries"][0]["rows"][0]["line"]
    assert "fits" not in line and "%" not in line


def test_the_card_lists_affiliations_posts_held_and_fitting_tags(arch):
    sid = src(arch)
    ann, vale, gov = body(arch, "Ann Lee"), body(arch, "Vale Holdings"), body(arch, "Governor of Northmark")
    labels.apply(arch, [ann], f'org:"link=member;role=Chair"@{vale}', sid)
    import time
    time.sleep(1.1)                                           # a second apply is a collection of its own
    labels.apply(arch, [ann], f"post:2017..2020@{gov}", sid)
    w = site.Wiki(arch)
    w.writable = True
    c = labelling.card(w, Links(static=False), ann)
    assert [(a["link"], a["name"], a["role"]) for a in c["affil"]] == [("member", "Vale Holdings", "Chair")] and c["affil"][0]["token"].startswith("drop:rec@")
    assert [(h["name"], h["start"], h["end"]) for h in c["holds"]] == [("Governor of Northmark", "2017", "2020")]
    m = labelling.model(w)
    assert "member" in m["links"]["Person"] and "works" in m["links"]["Person"] and "works" not in m["links"]["Company"]
    assert all({"id", "score", "why"} <= set(f) for f in c["fits"]) and [f["score"] for f in c["fits"]] == sorted((f["score"] for f in c["fits"]), reverse=True)
    assert {a["id"] for a in m["draw"]["archetypes"]} >= {"airfield"} and [p["kind"] for p in m["draw"]["plain"]] == ["point", "line", "area"]


def test_a_drawn_shape_is_previewed_then_written_for_the_entry(arch):
    ann = body(arch, "Ann Lee")
    area = {"type": "Polygon", "coordinates": [[[0, 51], [0.1, 51], [0.1, 51.1], [0, 51.1], [0, 51]]]}
    shapes = {"d1": {"geometry": area, "kind": "area", "name": "Ann estate", "aspect": "residence"},
              "d2": {"geometry": {"type": "Point", "coordinates": [-0.13, 51.5]}, "kind": "point"}}
    got = labelling.preview(arch, {"entries": [ann], "tokens": "draw:d1 draw:d2", "shapes": shapes})
    rows = got["entries"][0]["rows"]
    assert got["ok"] and rows[0]["line"].startswith("Residence: an area at") and "Ann estate" in rows[0]["line"] and rows[1]["line"].startswith("Location: a point at")
    assert labelling._linked(site.Wiki(arch), ann) == []                                      # a preview writes nothing
    bad = labelling.preview(arch, {"entries": [ann], "tokens": "draw:d9", "shapes": shapes})
    assert not bad["ok"] and "draw it again" in bad["errors"][0]
    out = labelling.apply(arch, {"entries": [ann], "tokens": "draw:d1", "shapes": shapes})
    assert out["written"] == ["draw:d1: 1 drawn place(s)"]
    assert [s["name"] for s in labelling._linked(site.Wiki(arch), ann)] == ["Ann estate"]


def test_slots_of_the_page_are_not_confused_by_quoted_modifiers():
    toks = labels.parse('org:"link=owns;from=2016"@H-a org:"link=owns;from=2018"@H-a org:"link=works"@H-a')
    assert len(toks) == 3                                    # the page replaces a slot itself; the parser keeps what it is given


# ---- L7: any kept source, Holdings, Events, Family ---------------------------------------------------------------

@pytest.fixture
def arch2(arch):
    out = core.ingest(arch, [P("Person", name="Bo Ray"), P("Person", name="Cy Ray"), P("Event", name="Vale takeover", date="2021-10-07")],
                      {"text": "Bo Ray and Cy Ray are kin. The Vale takeover happened.", "title": "Other note"}, "more")
    assert out["saved"], out
    ubuild.build(arch)
    return arch


def other(root):
    return next(s["id"] for s in labels.sources_of(root, list(labels._pages(root).values())) if s["title"] == "Other note")


def test_any_kept_source_serves_and_the_entrys_own_come_first(arch2):
    ann, vale = body(arch2, "Ann Lee"), body(arch2, "Vale Holdings")
    got = labels.plan(arch2, [ann], f"org:Chair@{vale}", src(arch2))
    assert [s["title"] for s in got["sources"]][0] == "A note" and {s["title"] for s in got["sources"]} == {"A note", "Other note"}
    assert got["sources"][0]["cited_by"] and not got["sources"][1]["cited_by"]
    assert labels.plan(arch2, [ann], f"org:Chair@{vale}", other(arch2))["ok"]               # a source no record of Ann's cites


def test_holdings_write_an_ownership_with_share_dates_and_a_deal(arch2):
    atlas, vale, deal = body(arch2, "Atlas Group"), body(arch2, "Vale Holdings"), body(arch2, "Vale takeover")
    tok = f'own:"share=85;from=2021-10-07;via={deal};type=beneficial"@{vale}'
    got = labels.plan(arch2, [atlas], tok, other(arch2))
    row = got["entries"][0]["rows"][0]
    assert got["ok"] and row["wd"] == "P127" and "85%" in row["line"] and "through Vale takeover" in row["line"]
    labels.apply(arch2, [atlas], tok, other(arch2))
    rec = next(r for _i, (_f, r) in labels._records(arch2).items() if r["schema"] == "Ownership")
    pr = rec["properties"]
    assert pr["percentage"] == ["85"] and pr["startDate"] == ["2021-10-07"] and pr["ownershipType"] == ["beneficial"] and pr["transaction"]
    assert rec["_meta"]["wd"]["owner"] == "P127"
    again = labels.plan(arch2, [atlas], tok, other(arch2))["entries"][0]["rows"][0]
    assert not again["ok"] and "already recorded" in again["error"]
    more = labels.plan(arch2, [body(arch2, "Ann Lee")], f'own:"share=40"@{vale}', other(arch2))["entries"][0]["rows"][0]
    assert more["ok"] and "would be held" in more["warn"]                                    # a warning, not a refusal
    assert "percentage" in labels.plan(arch2, [atlas], f'own:"share=140"@{vale}', other(arch2))["errors"][0]


def test_an_event_takes_the_entry_as_involved_or_a_new_event_is_made(arch2):
    ann, deal = body(arch2, "Ann Lee"), body(arch2, "Vale takeover")
    got = labels.plan(arch2, [ann], f"evt:{deal}", other(arch2))["entries"][0]["rows"][0]
    assert got["ok"] and got["wd"] == "P710"
    labels.apply(arch2, [ann], f"evt:{deal}", other(arch2))
    assert not labels.plan(arch2, [ann], f"evt:{deal}", other(arch2))["ok"]                 # already in it
    assert any(r["schema"] == "Event" and r["properties"].get("involved") for _i, (_f, r) in labels._records(arch2).items())
    org = labels.plan(arch2, [body(arch2, "Atlas Group")], f'evt:"role=organizer"@{deal}', other(arch2))["entries"][0]["rows"][0]
    assert org["ok"] and org["wd"] == "P664"
    assert "an event keeps" in labels.plan(arch2, [ann], f'evt:"role=umpire"@{deal}', other(arch2))["errors"][0]
    new = labels.plan(arch2, [ann], 'evt:"name=Annual meeting;date=2022-05;amount=5000;currency=usd"@new', other(arch2))
    assert new["ok"] and "Annual meeting" in new["entries"][0]["rows"][0]["line"]
    labels.apply(arch2, [ann], 'evt:"name=Annual meeting;date=2022-05"@new', other(arch2))
    assert "Annual meeting" in {p["title"] for p in labels._pages(arch2).values()}
    made = next(r["id"] for _i, (_f, r) in labels._records(arch2).items() if r["schema"] == "Event" and "Annual" in r["properties"]["name"][0])
    assert made.startswith("evt-") and mint.is_minted(made)                                  # minted, not the name's slug
    out = labels.apply(arch2, [ann], f"drop:evt@{made}")
    assert out["written"]


def test_family_words_come_from_the_kinship_rules_and_a_second_tie_needs_other_dates(arch2):
    bo, cy = body(arch2, "Bo Ray"), body(arch2, "Cy Ray")
    got = labels.plan(arch2, [bo], f"kin:mother@{cy}", other(arch2))["entries"][0]["rows"][0]
    assert got["ok"] and got["wd"] == "P25" and got["line"] == "Mother: Cy Ray"
    labels.apply(arch2, [bo], f"kin:mother@{cy}", other(arch2))
    rec = next(r for _i, (_f, r) in labels._records(arch2).items() if r["schema"] == "Family")
    assert rec["properties"]["relationship"] == ["mother"] and rec["_meta"]["wd"]["relative"] == "P25"
    assert not labels.plan(arch2, [bo], f"kin:mother@{cy}", other(arch2))["ok"]
    assert labels.plan(arch2, [bo], f'kin:"mother;from=2000"@{cy}', other(arch2))["ok"]       # other dates: a second record
    assert labels.plan(arch2, [bo], f"kin:grandfather@{cy}", other(arch2))["ok"]
    assert "kinship rules" in labels.plan(arch2, [bo], f"kin:cousin@{cy}", other(arch2))["errors"][0]
    assert not labels.plan(arch2, [body(arch2, "Atlas Group")], f"kin:father@{cy}", other(arch2))["ok"]
    card = labels.card_data(arch2, cy)
    assert card["links"][0]["schema"] == "Family"
    assert labels.family_map(arch2)[cy]["child"][0]["b"] == bo


def test_a_fact_may_rest_on_sourceless_or_assumed_kept_with_the_step_never_cited(arch):
    """V3 (owner 2026-11-19): "Sourceless" and "Assumed" sit beside the kept sources. Not shown, never cited, but the
    history step says it and new records go to a collection named for it."""
    from hydra.archive.history import store as history
    ann, vale = body(arch, "Ann Lee"), body(arch, "Vale Holdings")
    assert labels.plan(arch, [ann], f"org:Chair@{vale}", "~assumed")["ok"]
    out = labels.apply(arch, [ann], f"org:Chair@{vale}", "~assumed")
    assert out["written"]
    mine = sorted((arch / layout.COLLECTIONS_DIR).glob(f"{labels.COLLECTION}-assumed-*.json"))
    recs = json.loads(mine[0].read_text(encoding="utf-8"))
    assert recs[0]["schema"] == "Membership" and not recs[0]["properties"].get("sources")
    if out.get("snapshot"):
        assert "[assumed]" in history.log(arch, limit=1)[0]["message"]
    labels.apply(arch, [ann], "country:nationality@us", "~sourceless")                 # an amend: nothing cited
    base = json.loads((arch / layout.COLLECTIONS_DIR / "base.json").read_text(encoding="utf-8"))
    rec = next(r for r in base if r["properties"].get("name") == ["Ann Lee"])
    assert rec["properties"]["nationality"] == ["us"] and "~sourceless" not in (rec["properties"].get("sources") or [])


def _asset(name):
    from pathlib import Path
    return (Path(labelling.__file__).resolve().parents[1] / "assets" / name).read_text(encoding="utf-8")


def test_esc_leaves_every_labels_area_ready_for_the_next_entry():
    """B80: what Esc (or an answer arriving after it) used to leave behind. The browser run is hydra-docs/docs/session/b80/labels-esc-check.json."""
    js, geo, new = _asset("labelling.js"), _asset("labgeo.js"), _asset("labnew.js")
    assert "try { c.redraw && c.redraw(); } catch" in js                      # one failing card never leaves the ones after it empty
    assert "CARDJ = NOCARD; CARD++;" in js                                    # an entry's card still on its way is dropped once it is put down
    assert "N[sel]?.t || (mine && mine.name) || sel" in js and "N[b]?.h || b" in js   # a post held in a body the page does not list still draws
    assert "LOADING = null; ++SEQ;" in geo                          # nothing in hand: the Geography ask is forgotten, the next asks afresh
    assert "if (LOADING === b) LOADING = null;" in geo                        # an old answer does not clear a newer ask
    assert "ev.key === 'Escape' && menu" in geo                               # "+ Field" closes before the entry is put down, wherever the focus is
    assert "t.blur(); return;" in js                                          # Esc in a field only leaves the field
    assert "!S.pop" in new                                                    # the New entity menu closes on Esc
