"""propgroups.py: the types a person can make by hand, their start fields, every property grouped, Wikidata codes, links."""
import pytest

from hydra.schema import propgroups, loader as schema


@pytest.fixture(scope="module")
def ts():
    schema.load()
    return {t["name"]: t for t in propgroups.types()}


def test_the_concrete_entity_types_without_documents_notes_or_features(ts):
    assert {"Person", "Organization", "Company", "PublicBody", "Position", "RealEstate", "Address", "Vessel", "Airplane", "Event"} <= set(ts)
    assert not {"Document", "Note", "Feature", "Thing", "Membership", "Article", "Pages"} & set(ts)
    assert all(t["group"] in propgroups.TYPE_GROUPS and t["icon"] for t in ts.values() if t["name"] in propgroups.TYPE_GROUP)
    assert all(n in ts for n in propgroups.COMMON_TYPES)


def test_person_starts_with_nationality_and_birth_date(ts):
    assert ts["Person"]["start"] == ["nationality", "birthDate"]


def test_no_start_field_is_an_identifier(ts):
    assert "registrationNumber" not in ts["RealEstate"]["start"]
    for t in ts.values():
        kinds = {p[0]: p[2] for p in t["props"]}
        assert not [p for p in t["start"] if kinds[p] in ("identifier", "iban")], t["name"]
        assert "name" not in t["start"]


def test_every_non_hidden_property_is_reachable_with_a_group_and_a_code(ts):
    person = {p[0]: p for p in ts["Person"]["props"]}
    assert person["birthDate"][3] == "Dates" and person["birthDate"][4] == "P569"
    assert person["nationality"][3] == "Geography" and person["nationality"][4] == "P27"
    assert person["firstName"][3] == "Names" and person["passportNumber"][3] == "Identifiers" and person["email"][3] == "Online"
    assert person["gender"][3] == "Person" and person["title"][4] == "P511"          # the honorific, not a work title
    assert person["parent"][3] == "Links" and person["parent"][5] == "LegalEntity"
    assert {"name", "sources", "upstream"}.isdisjoint(person)
    assert {p[3] for p in ts["Person"]["props"]} <= set(propgroups.GROUPS)
    assert {p[0]: p[4] for p in ts["Vessel"]["props"]}["imoNumber"] == "P458"
    assert {p[0]: p[3] for p in ts["Company"]["props"]}["legalForm"] == "Organization"
    assert {p[0]: p[3] for p in ts["Asset"]["props"]}["amount"] == "Money"


def test_a_p_number_finds_its_property(ts):
    assert [p[0] for p in ts["Person"]["props"] if p[4] == "P569"] == ["birthDate"]
    assert {p[4] for p in ts["Person"]["props"]} >= {"P27", "P569", "P19", "P968", "P1329", "P856", "P511"}


def test_common_is_kept_to_the_type_properties_without_person_legal_form(ts):
    assert "legalForm" not in ts["Person"]["common"] and "status" not in ts["Person"]["common"]
    assert "lastName" in ts["Person"]["common"] and "legalForm" in ts["Company"]["common"]
    for t in ts.values():
        have = {p[0] for p in t["props"]}
        assert set(t["common"]) <= have and "name" not in t["common"], t["name"]


def test_relations_are_the_edges_the_type_can_be_an_end_of():
    rels = {(r[1], r[4]): r for r in propgroups.relations("Person")}
    assert rels[("Membership", "s")][:3] == ["Member of", "Membership", "Organization"] and rels[("Membership", "s")][3] == "P463"
    assert ("Ownership", "s") in rels and ("Ownership", "t") not in rels            # a Person is no Asset
    assert ("Documentation", "s") not in rels and ("GeoLink", "s") not in rels
    assert ("Family", "t") not in rels                                              # the same words from either end: said once
    org = {(r[1], r[4]) for r in propgroups.relations("Company")}
    assert ("Membership", "t") in org and ("Ownership", "t") in org
