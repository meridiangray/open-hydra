"""The Labels Organization tab (LV5-O): the body-side holder token, a directorship's role code, and /labelling/org data."""
import pytest

from hydra.enrich import labels
from hydra.cli import init as hinit
from hydra.universe import build as ubuild
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.labels import laborg
from hydra_mcp import core

P = lambda s, **p: {"schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
TEXT = "Vale Holdings is chaired by Ann Lee. Bo Ray is its chief executive. Atlas Group owns Vale Holdings."


@pytest.fixture
def arch(built):
    return core.open_archive(str(built("laborg", _make, "org")))


def _make(root):
    hinit.create(root, name="org", prefix="org", universe=True)
    root = core.open_archive(str(root))
    out = core.ingest(root, [P("Company", name="Vale Holdings"), P("Company", name="Atlas Group"), P("Person", name="Ann Lee"),
                             P("Person", name="Bo Ray"), P("Position", name="Chairman of Vale Holdings", organization="Vale Holdings"),
                             P("Position", name="Governor of Northmark", country="wl")],
                      {"text": TEXT, "title": "A note"}, "base")
    assert out["saved"], out
    ubuild.build(root)
    return root


def body(root, title):
    return next(b for b, p in labels._pages(root).items() if p["title"] == title)


def src(root):
    return next(s["id"] for s in labels.sources_of(root, list(labels._pages(root).values())) if s["title"] == "A note")


def occupancies(root):
    return [r for _f, r in labels._records(root).values() if r["schema"] == "Occupancy"]


def web(arch):
    w = site.Wiki(arch)
    w.writable = True
    return w, Links(static=False)


def test_the_holder_form_is_valid_on_the_organization_or_the_position(arch):
    vale, chair, ann = body(arch, "Vale Holdings"), body(arch, "Chairman of Vale Holdings"), body(arch, "Ann Lee")
    tok = f'post:"holder={ann};from=2017;to=2020"@{chair}'
    for entry in (vale, chair):
        row = labels.plan(arch, [entry], tok, src(arch))["entries"][0]["rows"][0]
        assert row["ok"] and row["line"] == "Ann Lee holds Chairman of Vale Holdings, 2017 to 2020" and row["wd"] == "P39", row
    assert labels.is_fact(labels.parse(tok)[0])
    bad = labels.plan(arch, [body(arch, "Atlas Group")], tok, src(arch))["entries"][0]["rows"][0]
    assert not bad["ok"] and "neither" in bad["error"]
    assert not labels.plan(arch, [vale], tok)["ok"]                                            # a fact needs a kept source
    assert not labels.plan(arch, [vale], f'post:"holder={body(arch, "Atlas Group")}"@{chair}', src(arch))["ok"]   # only a person
    assert not labels.plan(arch, [vale], f'post:"holder={ann};colour=red"@{chair}', src(arch))["ok"]


def test_the_holder_form_writes_an_occupancy_and_it_can_be_removed_from_the_body(arch):
    vale, chair, ann = body(arch, "Vale Holdings"), body(arch, "Chairman of Vale Holdings"), body(arch, "Ann Lee")
    labels.apply(arch, [vale], f'post:"holder={ann};from=2017"@{chair}', src(arch))
    (occ,) = occupancies(arch)
    assert occ["properties"]["startDate"] == ["2017"] and occ["_meta"]["wd"] == {"post": "P39"}
    assert not labels.plan(arch, [vale], f'post:"holder={ann}"@{chair}', src(arch))["ok"]      # the same term again needs dates
    rid = next(rid for rid, (_f, r) in labels._records(arch).items() if r["schema"] == "Occupancy")
    row = labels.plan(arch, [vale], f"drop:rec@{rid}")["entries"][0]["rows"][0]
    assert row["ok"], row
    labels.apply(arch, [vale], f"drop:rec@{rid}")
    assert not occupancies(arch)


def test_the_old_hold_forms_still_work(arch):
    ann, gov = body(arch, "Ann Lee"), body(arch, "Governor of Northmark")
    row = labels.plan(arch, [ann], f"post:2017..2020@{gov}", src(arch))["entries"][0]["rows"][0]
    assert row["ok"] and row["line"] == "Holds Governor of Northmark, 2017 to 2020"
    assert labels.plan(arch, [ann], f"post:hold@{gov}", src(arch))["ok"]


def test_a_directorship_role_with_a_wikidata_code_is_stamped(arch):
    ann, vale = body(arch, "Ann Lee"), body(arch, "Vale Holdings")
    row = labels.plan(arch, [ann], f'org:"link=director;role=chairperson;from=2015"@{vale}', src(arch))["entries"][0]["rows"][0]
    assert row["ok"] and row["wd"] == "P488", row
    labels.apply(arch, [ann], f'org:"link=director;role=Chief Executive Officer"@{vale}', src(arch))
    rec = next(r for _f, r in labels._records(arch).values() if r["schema"] == "Directorship")
    assert rec["_meta"]["wd"]["role"] == "P169" and rec["properties"]["role"] == ["Chief Executive Officer"]
    plain = labels.plan(arch, [ann], f'org:"link=director;role=Founder"@{vale}', src(arch))["entries"][0]["rows"][0]
    assert plain["ok"] and plain.get("wd") != "P488"


def test_data_for_a_person_lists_its_links_with_remove_tokens(arch):
    ann, vale, chair, gov = (body(arch, t) for t in ("Ann Lee", "Vale Holdings", "Chairman of Vale Holdings", "Governor of Northmark"))
    labels.apply(arch, [body(arch, "Bo Ray")], f'org:"link=works;role=Analyst;from=2016"@{vale}', src(arch))
    import time
    time.sleep(1.1)
    labels.apply(arch, [vale], f'post:"holder={ann};from=2017;to=2019"@{chair}', src(arch))
    w, L = web(arch)
    got = laborg.data(w, L, ann)
    assert got["mode"] == "person" and set(got["verbs"]) >= {"holds", "works", "member", "director"}
    (row,) = got["links"]
    assert row["link"] == "holds" and row["org"]["b"] == vale and row["pos"]["b"] == chair and (row["start"], row["end"]) == ("2017", "2019")
    assert row["token"].startswith("drop:rec@") and vale in got["linked"]
    bo = laborg.data(w, L, body(arch, "Bo Ray"))["links"]
    assert [(r["link"], r["org"]["name"], r["role"], r["start"]) for r in bo] == [("works", "Vale Holdings", "Analyst", "2016")]


def test_data_for_a_body_lists_positions_with_holders_and_the_other_links(arch):
    ann, bo, vale, chair = (body(arch, t) for t in ("Ann Lee", "Bo Ray", "Vale Holdings", "Chairman of Vale Holdings"))
    labels.apply(arch, [vale], f'post:"holder={ann};from=2017"@{chair}', src(arch))
    import time
    time.sleep(1.1)
    labels.apply(arch, [bo], f'org:"link=works;role=Analyst"@{vale}', src(arch))
    w, L = web(arch)
    got = laborg.data(w, L, vale)
    assert got["mode"] == "org" and "holds" in got["verbs"] and "works" in got["verbs"]
    (pos,) = got["positions"]
    assert pos["b"] == chair and [(h["b"], h["start"], h["end"]) for h in pos["holders"]] == [(ann, "2017", "")]
    assert pos["holders"][0]["token"].startswith("drop:rec@")
    assert [(r["link"], r["other"]["b"], r["role"]) for r in got["incoming"]] == [("works", bo, "Analyst")]
    assert {ann, bo} <= set(got["linked"]) and got["roles"]["works"] == ["Analyst"]
    assert laborg.data(w, L, chair)["at"]["b"] == vale
    with pytest.raises(labels.LabelError):
        laborg.data(w, L, "nonesuch")


def test_the_body_side_link_names_the_person_on_the_organization(arch):
    ann, bo, vale, atlas = (body(arch, t) for t in ("Ann Lee", "Bo Ray", "Vale Holdings", "Atlas Group"))
    tok = f'org:"link=director;who={ann};role=board member;from=2015"@{vale}'
    row = labels.plan(arch, [vale], tok, src(arch))["entries"][0]["rows"][0]
    assert row["ok"] and row["wd"] == "P3320" and row["line"].startswith("Ann Lee: Director of Vale Holdings"), row
    assert not labels.plan(arch, [atlas], tok, src(arch))["entries"][0]["rows"][0]["ok"]       # only on the organization's own entry
    labels.apply(arch, [vale], tok, src(arch))
    rec = next(r for _f, r in labels._records(arch).values() if r["schema"] == "Directorship")
    assert rec["properties"]["role"] == ["board member"] and rec["_meta"]["wd"]["role"] == "P3320"
    w, L = web(arch)
    assert [(r["link"], r["other"]["b"]) for r in laborg.data(w, L, vale)["incoming"]] == [("director", ann)]


def test_an_organization_can_be_the_one_that_belongs(arch):
    vale, atlas = body(arch, "Vale Holdings"), body(arch, "Atlas Group")
    w, L = web(arch)
    got = laborg.data(w, L, vale)
    assert got["mode"] == "org" and {"member", "part"} <= set(got["out_verbs"]) and "works" not in got["out_verbs"]
    tok = f'org:"link=member;role=Founder;from=2010"@{atlas}'
    row = labels.plan(arch, [vale], tok, src(arch))["entries"][0]["rows"][0]
    assert row["ok"] and row["wd"] == "P463", row
    labels.apply(arch, [vale], tok, src(arch))
    assert [(r["link"], r["org"]["b"], r["role"]) for r in laborg.data(w, L, vale)["links"]] == [("member", atlas, "Founder")]
    assert labels.plan(arch, [vale], f"org:{atlas}", src(arch))["entries"][0]["rows"][0]["wd"] == "P749"


def test_each_link_type_of_the_organization_form_stages_a_valid_token(arch):
    """The form's tokens (laborg.js tokenFor): Member of, Works for, Represents, Part of, Owns from the entry's side and the other's."""
    ann, bo, vale, atlas, chair = (body(arch, t) for t in ("Ann Lee", "Bo Ray", "Vale Holdings", "Atlas Group", "Chairman of Vale Holdings"))

    def row(entry, tok):
        return labels.plan(arch, [entry], tok, src(arch))["entries"][0]["rows"][0]

    assert row(ann, f'org:"link=member;role=Trustee;from=2010"@{vale}')["line"] == "Member of Vale Holdings (Trustee), 2010"
    got = row(ann, f'org:"link=works;role=Analyst;from=2016;to=2019"@{vale}')
    assert got["ok"] and got["line"] == "Employed by Vale Holdings (Analyst), 2016 to 2019" and got["wd"] == "P108"
    assert row(ann, f'org:"link=represents"@{vale}')["ok"]
    assert row(vale, f"org:{atlas}")["wd"] == "P749"                                           # Part of
    owns = row(atlas, f'own:"share=85;from=2021"@{vale}')                                     # the entry owns the other
    assert owns["ok"] and "85" in owns["line"], owns
    by = row(vale, f'own:"dir=by;share=85;from=2021"@{atlas}')                                 # the entry is owned by the other
    assert by["ok"], by
    assert not row(vale, 'own:"share=140"@' + atlas)["ok"]                                     # a share is 0 to 100
    assert row(ann, f"post:2017..@{chair}")["ok"]                                              # a picked position writes an Occupancy
    labels.apply(arch, [atlas], f'own:"share=85;from=2021"@{vale}', src(arch))
    rec = next(r for _f, r in labels._records(arch).values() if r["schema"] == "Ownership")
    assert rec["properties"]["percentage"] == ["85"] and rec["properties"]["startDate"] == ["2021"] and set(rec["properties"]) >= {"owner", "asset"}


def test_the_data_says_which_link_types_two_types_allow(arch):
    w, L = web(arch)
    ann_d, vale_d = laborg.data(w, L, body(arch, "Ann Lee")), laborg.data(w, L, body(arch, "Vale Holdings"))
    assert "owns" in ann_d["verbs"] and "Company" in ann_d["with"]["works"] and "Person" not in ann_d["with"]["works"]
    assert "Company" in ann_d["with"]["owns"] and "Person" in vale_d["who"]["owns"] and "owns" in vale_d["verbs"]
    assert "owns" in vale_d["out_verbs"] and vale_d["out_verbs"][-1] == "part"
    pos = laborg.data(w, L, body(arch, "Chairman of Vale Holdings"))
    assert pos["verbs"] == ["holds"] and pos["who"]["holds"] == ["Person"]


# ---- PL1: where a post is held, years in place, the default entry ------------------------------------------------

def test_a_posts_place_is_a_judgement_written_on_the_position(arch):
    vale, chair, ann = body(arch, "Vale Holdings"), body(arch, "Chairman of Vale Holdings"), body(arch, "Ann Lee")
    tok = f'place:"on={chair};role=posting"@iso3166:IT'
    assert not labels.is_fact(labels.parse(tok)[0])                                              # no kept source needed
    for entry in (chair, vale, ann):                                                             # the position, its body or a person
        row = labels.plan(arch, [entry], tok)["entries"][0]["rows"][0]
        assert row["ok"] and row["line"].startswith("Chairman of Vale Holdings: Posting: ") and "Italy" in row["line"], row
    bad = labels.plan(arch, [body(arch, "Atlas Group")], tok)["entries"][0]["rows"][0]
    assert not bad["ok"] and "not Chairman of Vale Holdings" in bad["error"]
    assert not labels.plan(arch, [ann], f'place:"on={vale};role=posting"@iso3166:IT')["ok"]    # a company is no position
    assert not labels.plan(arch, [ann], f'place:"on={chair};role=seat"@iso3166:IT')["ok"]      # only a post aspect
    two = labels.parse(f'{tok} place:"on={chair};role=posting"@iso3166:SA')
    assert [t["value"] for t in two] == ["iso3166:SA"]                                           # one place per position


def test_the_place_lands_as_a_geolink_on_the_position_and_the_data_names_it(arch):
    chair, ann = body(arch, "Chairman of Vale Holdings"), body(arch, "Ann Lee")
    labels.apply(arch, [ann], f'place:"on={chair};role=posting"@iso3166:IT')
    from hydra.geo.query import load_kept
    row = load_kept(arch).rows[chair]
    assert [(s["role"], s.get("title")) for s in row["geolinks"] if s.get("via") == "geolink"] == [("posting", "Italy")]
    w, L = web(arch)
    got = laborg.data(w, L, body(arch, "Vale Holdings"))
    assert next(p for p in got["positions"] if p["b"] == chair)["place"] == "Italy"
    from hydra.wiki.labels import labelling
    assert labelling.post_place(w, chair) == "Italy" and labelling.post_place(w, body(arch, "Vale Holdings")) == ""


def test_the_tabs_edit_years_in_place_and_open_on_an_entry():
    from pathlib import Path
    assets = Path(labels.__file__).parents[1] / "wiki" / "assets"
    lab, org, geo = ((assets / f).read_text(encoding="utf-8") for f in ("labelling.js", "laborg.js", "labgeo.js"))
    assert "function yearsCell" in lab and "key === 'Escape'" in lab                                             # years in place (Organization)
    assert "class: 'lt-prail'" in lab and "ra.value = mine ? mine.start" in lab and "placePick(window.LB).open(rPick" in lab   # B165: Post's rail edits years and place
    assert "LB.yearsCell(a0, z0, restage)" in org and "placePick(LB)" in org                                      # Organization
    assert "LBTabs.placePick" in geo and "/geo/find" in geo
    assert "if (!FOCUS) {" in lab and ".vs-hitlist .frow" in lab                                                 # the default entry
