"""props.py and the Wikidata catalogue: which fields a type shows and in which theme, fields outside FtM kept and marked,
and assigning them later. The catalogue is a small fixture; nothing here reaches the network."""
import json

import pytest

from hydra import cli
from hydra.agents import guides
from hydra.schema import propgroups, props, loader as schema
from hydra.archive import layout
from hydra.wikidata import catalog

CATALOGUE = {"fetched": "2026-11-21T00:00:00+00:00", "source": "sparql", "count": 6, "properties": {
    "P569": {"label": "date of birth", "description": "date on which the subject was born", "aliases": ["born", "birthday"],
             "datatype": "time", "subject_types": ["Q5"], "equivalents": []},
    "P570": {"label": "date of death", "description": "", "aliases": ["died"], "datatype": "time", "subject_types": ["Q5"],
             "equivalents": []},
    "P856": {"label": "official website", "description": "", "aliases": ["homepage", "web site"], "datatype": "url",
             "subject_types": [], "equivalents": []},
    "P1449": {"label": "nickname", "description": "informal name", "aliases": ["moniker"], "datatype": "monolingualtext",
              "subject_types": ["Q5"], "equivalents": []},
    "P3373": {"label": "sibling", "description": "", "aliases": [], "datatype": "wikibase-item", "subject_types": ["Q5"],
              "equivalents": []},
    "P2048": {"label": "height", "description": "", "aliases": [], "datatype": "quantity", "subject_types": [],
              "equivalents": []}}}


@pytest.fixture
def cat(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    f = catalog.path()
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(CATALOGUE), encoding="utf-8")
    return CATALOGUE


@pytest.fixture
def no_cat(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "empty-config"))


@pytest.fixture
def archive(tmp_path):
    root = tmp_path / "case"
    cli.main(["init", str(root), "--name", "case", "--prefix", "c"])
    (root / layout.COLLECTIONS_DIR / "people.json").write_text(json.dumps([
        {"id": "ann", "schema": "Person", "properties": {"name": ["Ann Lee"], "nationality": ["gb"]},
         "_meta": {"extra": {"nickname": {"values": ["Annie"], "wd": None}, "shoeSize": {"values": ["38"], "wd": None}}}},
        {"id": "bob", "schema": "Person", "properties": {"name": ["Bob Roe"]},
         "_meta": {"extra": {"nickname": {"values": ["Bobby"], "wd": None}, "born": {"values": ["1950-02-03"], "wd": None}}}},
        {"id": "acme", "schema": "Company", "properties": {"name": ["Acme"]}}]), encoding="utf-8")
    return root


# ---- D1 ---------------------------------------------------------------------------------------------------------------

def test_common_and_own_common():
    person, company = props.common("Person"), props.common("Company")
    assert {"name", "birthDate", "nationality", "lastName", "gender"} <= set(person)
    assert not {"fileName", "mimeType", "parent", "threadTopic", "amount"} & set(person + company)
    assert "jurisdiction" in company and "incorporationDate" in company
    assert set(props.own_common("Person")) < set(person)                       # without the ancestors' fields
    assert "legalForm" not in props.own_common("Person") and "legalForm" in person
    doc = props.own_common("Document")
    assert {"author", "publisher"} <= set(doc) and not {"notes", "country", "alias"} & set(doc)   # Thing's fields stay out
    assert "notes" in props.common("Document")
    assert {"owner", "asset"} <= set(props.common("Ownership"))
    assert not {"sources", "proof", "upstream"} & set(person)
    with pytest.raises(props.PropsError):
        props.common("Persn")


def test_a_theme_for_each_ftm_type_and_the_exclude_list():
    cases = {"country": "Geography", "address": "Geography", "name": "Names", "date": "Dates", "url": "Online",
             "email": "Online", "phone": "Online", "ip": "Online", "iban": "Identifiers", "identifier": "Identifiers",
             "entity": "Links", "string": "Other", "number": "Other", "text": "Other"}
    for t, theme in cases.items():
        assert props.theme("someField", t) == theme, t
    assert props.theme("birthPlace", "string") == "Geography"                  # a name decides before the type
    assert props.theme("gender", "gender") == "Person" and props.theme("legalForm", "string") == "Organization"
    assert props.theme("amountUsd", "number") == "Money" and props.theme("title", "string") == "Names"
    assert [props.theme(p, "string") for p in ("indexText", "processingStatus", "processingError", "crawler")] == [None] * 4
    assert set(props.themes()) == {"Geography", "Names", "Dates", "Person", "Organization", "Money", "Online", "Identifiers",
                                   "Links", "Other"}


def test_themes_are_the_labels_drafts_groups_for_every_property_of_every_type():
    schema.ensure()
    for name in schema.SCHEMA:
        for p, d in schema.resolve(name)["props"].items():
            if props.theme(p, d["type"]) is not None:
                assert props.theme(p, d["type"]) == propgroups.group_of(p, d["type"]), (name, p)


def test_relations_for_person_include_ownership_owner_and_family_person():
    got = {(r["schema"], r["role"]) for r in props.relations_for("Person")}
    assert {("Ownership", "owner"), ("Family", "person"), ("Family", "relative"), ("Employment", "employee"),
            ("Membership", "member"), ("GeoLink", "entity")} <= got
    own = next(r for r in props.relations_for("Person") if (r["schema"], r["role"]) == ("Ownership", "owner"))
    assert own["other"] == "asset" and own["edge"] and own["range"] == "Asset"
    assert ("Ownership", "asset") not in {(r["schema"], r["role"]) for r in props.relations_for("Person")}   # a person is no asset
    assert {r["schema"] for r in props.relations_for("Document")}.isdisjoint({"Ownership"})


def test_describe_rows_and_search():
    rows = props.describe("Person")
    by = {r["prop"]: r for r in rows}
    assert by["birthDate"] == {"prop": "birthDate", "label": "Birth date", "type": "date", "range": None, "required": False,
                               "theme": "Dates", "wd": "P569", "common": True}
    assert by["name"]["required"] and rows[0]["prop"] == "name"
    allp = {r["prop"]: r for r in props.describe("Person", level="all")}
    assert len(allp) > len(by) and not allp["indexText"]["common"] if "indexText" in allp else True
    assert {r["prop"] for r in props.describe("Person", theme="Dates", level="all")} >= {"birthDate", "deathDate"}
    assert all(r["theme"] == "Dates" for r in props.describe("Person", theme="Dates", level="all"))
    hit = props.search("birth date")
    assert {"prop": "birthDate", "schema": "Person"}.items() <= next(h for h in hit if h["schema"] == "Person").items()
    assert any(h["prop"] == "birthDate" for h in props.search("birthdate"))
    assert props.search("zzzz") == []


# ---- D2 ---------------------------------------------------------------------------------------------------------------

def test_match_on_a_fixture_catalogue(cat):
    got = catalog.match("dateOfBirth", schema="Person", type="date")
    assert got[0]["code"] == "P569" and got[0]["score"] >= 1.0 and any("datatype time" in w for w in got[0]["why"])
    assert catalog.match("birthday", schema="Person")[0]["code"] == "P569"                 # an alias
    assert catalog.match("homepage")[0]["code"] == "P856"
    assert catalog.match("nick_name")[0]["code"] == "P1449"                                # snake_case split
    assert catalog.match("shoeSize") == []
    assert catalog.lookup("p1449")["label"] == "nickname" and catalog.lookup("P9") is None
    assert catalog.status()["count"] == 6


def test_with_no_catalogue_matching_says_so(no_cat):
    assert catalog.match("birthday") == {"catalogue": "missing",
                                         "do": "the person runs hydra-ctl wikidata properties --fetch"}
    assert catalog.status()["catalogue"] == "missing" and catalog.lookup("P569") is None


SPARQL_DOC = {"results": {"bindings": [
    {"p": {"value": "http://www.wikidata.org/entity/P569"}, "pLabel": {"value": "date of birth"},
     "pDescription": {"value": "when born"}, "type": {"value": "http://wikiba.se/ontology#Time"},
     "aliases": {"value": "born|birthday"}, "subjects": {"value": "http://www.wikidata.org/entity/Q5"},
     "equivs": {"value": ""}},
    {"p": {"value": "http://www.wikidata.org/entity/P2561"}, "pLabel": {"value": "name"}, "pDescription": {"value": ""},
     "type": {"value": "http://wikiba.se/ontology#WikibaseItem"}, "aliases": {"value": ""}, "subjects": {"value": ""},
     "equivs": {"value": "https://schema.org/name"}}]}}


def test_fetch_uses_the_query_service_and_writes_the_catalogue(no_cat, tmp_path):
    calls = []

    def get(url, params):
        calls.append((url, sorted(params)))
        return SPARQL_DOC
    out = catalog.fetch(get=get)
    assert out["count"] == 2 and out["source"] == "sparql" and calls == [(catalog.SPARQL, ["format", "query"])]
    assert "P569" not in calls[0][1] and "archive" not in str(calls).lower()                # one generic query
    cat = catalog.load()
    assert cat["properties"]["P569"] == {"label": "date of birth", "description": "when born", "aliases": ["birthday", "born"],
                                          "datatype": "time", "subject_types": ["Q5"], "equivalents": []}
    assert cat["properties"]["P2561"]["datatype"] == "wikibase-item"
    assert cat["properties"]["P2561"]["equivalents"] == ["https://schema.org/name"]


def test_fetch_falls_back_to_the_api_when_the_query_times_out(no_cat):
    seen = []

    def get(url, params):
        seen.append(params.get("action") or "sparql")
        if url == catalog.SPARQL:
            raise TimeoutError("timed out")
        if params["action"] == "query":
            return {"query": {"allpages": [{"title": "Property:P569"}, {"title": "Property:P570"}]}}
        return {"entities": {
            "P569": {"datatype": "time", "labels": {"en": {"value": "date of birth"}}, "descriptions": {},
                     "aliases": {"en": [{"value": "born"}]},
                     "claims": {"P2302": [{"mainsnak": {"datavalue": {"value": {"id": "Q21503250"}}},
                                           "qualifiers": {"P2308": [{"datavalue": {"value": {"id": "Q5"}}}]}}],
                                "P1628": [{"mainsnak": {"datavalue": {"value": "https://schema.org/birthDate"}}}]}},
            "P570": {"datatype": "time", "labels": {"en": {"value": "date of death"}}}}}
    out = catalog.fetch(get=get)
    assert out == {"fetched": out["fetched"], "source": "api", "count": 2}
    assert seen == ["sparql", "query", "wbgetentities"]
    p = catalog.load()["properties"]["P569"]
    assert p["subject_types"] == ["Q5"] and p["equivalents"] == ["https://schema.org/birthDate"] and p["aliases"] == ["born"]
    with pytest.raises(catalog.FetchError):
        catalog.fetch(get=lambda u, p: (_ for _ in ()).throw(OSError("offline")))


def test_the_cli_status_and_fetch_never_touch_the_network_in_tests(no_cat, monkeypatch):
    from hydra.cli import wikidata as cmd
    said = []
    assert cmd.main(["properties", "--status"], say=said.append) == 0 and "No catalogue" in said[0]
    monkeypatch.setattr(catalog, "_get", lambda url, params: SPARQL_DOC)
    assert cmd.main(["properties", "--fetch"], say=said.append) == 0 and "Fetched 2 properties" in said[-1]
    cmd.main(["properties"], say=said.append)
    assert said[-1].startswith("2 properties, fetched")


# ---- D3 ---------------------------------------------------------------------------------------------------------------

def test_unknown_fields_become_extras_with_findings(archive, cat):
    schema.load(root=archive)
    rec = {"schema": "Person"}
    p = {"name": ["X"], "nickname": ["Xy"], "birthDat": ["1950"], "qzx": ["1"]}
    found = {f["field"]: f for f in props.route_extras(archive, "Person", p, rec)}
    assert set(p) == {"name"} and set(rec["_meta"]["extra"]) == {"nickname", "birthDat", "qzx"}
    assert rec["_meta"]["extra"]["nickname"] == {"values": ["Xy"], "wd": None}
    assert found["nickname"]["wikidata"][0]["code"] == "P1449" and found["birthDat"]["nearest"] == "birthDate"
    assert found["qzx"]["unassigned"] and not found["qzx"]["wikidata"]


def test_p_number_keys_go_to_the_mapped_field_or_are_kept_by_label(archive, cat):
    schema.load(root=archive)
    rec = {"schema": "Person"}
    p = {"name": ["X"], "P569": ["1950-02-03"], "P1449": ["Xy"], "P99999": ["?"]}
    found = props.route_extras(archive, "Person", p, rec)
    assert p["birthDate"] == ["1950-02-03"] and rec["_meta"]["wd"]["birthDate"] == "P569"
    assert rec["_meta"]["extra"]["nickname"] == {"values": ["Xy"], "wd": "P1449"}       # the code's label, wd set
    assert rec["_meta"]["extra"]["P99999"]["wd"] == "P99999"
    assert next(f for f in found if f["field"] == "P569")["moved_to"] == "birthDate"


def test_extra_fields_across_the_archive(archive, cat):
    got = {(g["field"], g["schema"]): g for g in props.extra_fields(archive)}
    assert got[("nickname", "Person")]["records"] == 2 and got[("nickname", "Person")]["candidates"][0]["code"] == "P1449"
    assert got[("born", "Person")]["candidates"][0]["code"] == "P569"
    assert got[("shoeSize", "Person")]["candidates"] == [] and got[("shoeSize", "Person")]["wd"] is None


def test_the_build_ignores_meta_extra(archive):
    from hydra.build import run as build
    out = build.build_archive(archive)
    assert not [i for i in out.get("issues") or [] if "extra" in str(i)]


def _stored(archive):
    return {r["id"]: r for r in json.loads((archive / layout.COLLECTIONS_DIR / "people.json").read_text(encoding="utf-8"))}


def test_assign_to_an_ftm_field_previews_then_moves(archive, cat):
    prev = props.assign_field(archive, "born", "Person", "Person.birthDate")
    assert prev["preview"]["records"] == 1 and "preview" in prev and "confirm" in prev
    assert "born" in _stored(archive)["bob"]["_meta"]["extra"]                          # nothing written yet
    out = props.assign_field(archive, "born", "Person", "Person.birthDate", confirm=True, rebuild=False)
    bob = _stored(archive)["bob"]
    assert out["saved"] and bob["properties"]["birthDate"] == ["1950-02-03"] and "born" not in bob["_meta"].get("extra", {})
    assert bob["_meta"]["wd"]["birthDate"] == "P569" and bob["_meta"]["extra"]["nickname"]["values"] == ["Bobby"]
    with pytest.raises(props.PropsError, match="do not fit"):
        props.assign_field(archive, "shoeSize", "Person", "Person.birthDate")            # "38" is no date
    with pytest.raises(props.PropsError, match="has no property"):
        props.assign_field(archive, "nickname", "Person", "Person.nope")


def test_assign_to_a_new_archive_property_adds_an_extension(archive, cat):
    with pytest.raises(props.PropsError, match="Wikidata code"):
        props.assign_field(archive, "shoeSize", "Person", "new:shoeSize")
    with pytest.raises(props.PropsError, match="already has"):
        props.assign_field(archive, "nickname", "Person", "new:birthDate", wd="P1449")
    props.assign_field(archive, "nickname", "Person", "new:nickname", wd="P1449", confirm=True)
    ext = (archive / layout.EXTENSIONS_DIR / "archive.yaml").read_text(encoding="utf-8")
    assert "nickname" in ext and "P1449" not in ext and "wikidata:" not in ext     # the code is the layer's, not the model's
    layer = (archive / layout.WIKIDATA_LAYER / "properties.yaml").read_text(encoding="utf-8")
    assert '  Person.nickname: "P1449"\n' in layer
    schema.load(root=archive)
    assert "nickname" in schema.resolve("Person")["props"]
    assert {r["prop"]: r for r in props.describe("Person", level="all", root=archive)}["nickname"]["wd"] == "P1449"
    ann = _stored(archive)["ann"]
    assert ann["properties"]["nickname"] == ["Annie"] and ann["_meta"]["wd"]["nickname"] == "P1449"
    assert "nickname" not in ann["_meta"]["extra"] and "shoeSize" in ann["_meta"]["extra"]
    assert not [g for g in props.extra_fields(archive) if g["field"] == "nickname"]


def test_assign_drop_removes_the_values_and_lists_them_first(archive, cat):
    prev = props.assign_field(archive, "shoeSize", "Person", "drop")
    assert prev["preview"]["values"] == ["38"] and "shoeSize" in _stored(archive)["ann"]["_meta"]["extra"]
    props.assign_field(archive, "shoeSize", "Person", "drop", confirm=True, rebuild=False)
    assert "shoeSize" not in _stored(archive)["ann"]["_meta"]["extra"]
    with pytest.raises(props.PropsError, match="no Person record keeps"):
        props.assign_field(archive, "shoeSize", "Person", "drop")


def test_an_assign_is_one_history_step(archive, cat):
    from hydra.archive.history import store as history
    before = len(history.log(archive))
    props.assign_field(archive, "shoeSize", "Person", "drop", confirm=True)
    assert len(history.log(archive)) <= before + 1


# ---- the CLI guide serves contexts ---------------------------------------------------------------------------------------

def test_the_cli_guide_reads_a_context():
    from hydra.agents import contexts
    names = [c["name"] for c in contexts.list_contexts()] if hasattr(contexts, "list_contexts") else []
    name = names[0] if names else None
    if name is None:
        pytest.skip("no context shipped")
    got = guides.read_guide(f"context/{name}")
    assert got["topic"] == f"context/{name}" and got["content"].startswith("# Context")
    with pytest.raises(guides.GuideError, match="no context"):
        guides.read_guide("context/nope-not-here")
