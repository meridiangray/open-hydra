"""checks.rules: records against the archive's rule files (kinship, schema ranges, vocabularies); read only."""
from _checks_archive import P, make, make_stale, tree

from hydra.checks import rules


def _by_rule(r):
    out = {}
    for f in r["findings"]:
        out.setdefault(f["rule"], []).append(f)
    return out


def _people():
    return [P("marco", "Person", name="Marco Reyes", gender="male", birthDate="1960"),
            P("ana", "Person", name="Ana Reyes", gender="female", birthDate="1990")]


def test_reversed_family_tie_by_the_quote(tmp_path):
    recs = _people() + [P("f1", "Family", notes="Marco Reyes is the father of Ana Reyes.", person="marco", relative="ana",
                          relationship="father")]
    r = rules.rule_check(make(tmp_path, recs))
    hit = _by_rule(r)["kinship.yaml: direction"]
    assert hit[0]["severity"] == "error" and hit[0]["records"] == ["f1"] and hit[0]["check"] == "rules"
    assert hit[0]["entity"].startswith("H-") and "Swap" in hit[0]["fix"]


def test_reversed_family_tie_by_birth_dates(tmp_path):
    recs = _people() + [P("f1", "Family", notes="Ana and Marco are family.", person="marco", relative="ana",
                          relationship="father")]
    r = rules.rule_check(make(tmp_path, recs))
    assert "kinship.yaml: generation" in _by_rule(r)


def test_a_correct_family_tie_passes(tmp_path):
    recs = _people() + [P("f1", "Family", notes="Marco Reyes is the father of Ana Reyes.", person="ana", relative="marco",
                          relationship="father")]
    assert rules.rule_check(make(tmp_path, recs))["findings"] == []


def test_possessive_reading_and_gender(tmp_path):
    recs = _people() + [P("f1", "Family", notes="Ana Reyes's mother is Marco Reyes.", person="ana", relative="marco",
                          relationship="mother")]
    got = _by_rule(rules.rule_check(make(tmp_path, recs)))
    assert "kinship.yaml: gender" in got and "kinship.yaml: direction" not in got


def test_representation_with_places_as_parties_fails(tmp_path):
    recs = [P("pl1", "Place", name="Soviet Union"), P("pl2", "Place", name="Arab States"),
            P("r1", "Representation", notes="The Soviet Union acted for the Arab States.", agent="pl1", client="pl2",
              capacity="officer")]
    r = rules.rule_check(make(tmp_path, recs))
    ranges = _by_rule(r)["schema range"]
    assert {f["what"].split(" takes")[0] for f in ranges} == {"Representation.agent", "Representation.client"}
    assert all(f["severity"] == "error" and f["records"] == ["r1"] for f in ranges)


def test_capacity_word_and_transaction(tmp_path):
    recs = [P("o1", "Company", name="Acme Ltd"), P("p1", "Person", name="Joe Bloggs"),
            P("r1", "Representation", notes="Joe Bloggs signed for Acme Ltd.", agent="p1", client="o1", capacity="wizard")]
    got = _by_rule(rules.rule_check(make(tmp_path, recs)))
    assert "vocabularies.yaml: value" in got and "capacity.yaml: transaction" in got
    assert "capacity.yaml: capacity" not in got


def test_records_limit_what_is_checked(tmp_path):
    recs = [P("pl1", "Place", name="Soviet Union"), P("pl2", "Place", name="Arab States"),
            P("r1", "Representation", agent="pl1", client="pl2", capacity="officer"),
            P("r2", "Representation", agent="pl1", client="pl2", capacity="officer")]
    root = make(tmp_path, recs)
    assert {f["records"][0] for f in rules.rule_check(root, ["r2"])["findings"]} == {"r2"}
    assert rules.rule_check(root, ["chk:r1"])["counted"]["records"] == 1


def test_stale_pages_report_stale_and_write_nothing(tmp_path):
    recs = [P("pl1", "Place", name="Soviet Union"), P("pl2", "Place", name="Arab States"),
            P("r1", "Representation", agent="pl1", client="pl2", capacity="officer")]
    root = make(tmp_path, recs)
    make_stale(root)
    before = tree(root)
    r = rules.rule_check(root)
    assert r["stale"] and any(f["rule"] == "schema range" for f in r["findings"])     # still computed, filed by record id
    assert tree(root) == before


def test_child_named_first_with_his_father(tmp_path):
    kid = P("jon", "Person", name="Jonathan Pollard", birthDate="1954")
    dad = P("mor", "Person", name="Morris Pollard", weakAlias="Morris", birthDate="1920")
    q = "Born to Morris and Mildred Pollard, Jonathan Pollard grew up in South Bend, where his father is a virologist."
    bad = P("f1", "Family", notes=q, person="mor", relative="jon", relationship="father")
    good = P("f2", "Family", notes=q, person="jon", relative="mor", relationship="father")
    got = _by_rule(rules.rule_check(make(tmp_path / "a", [kid, dad, bad])))
    assert [f["records"] for f in got["kinship.yaml: child-first"]] == [["f1"]] and "kinship.yaml: direction" not in got
    assert rules.rule_check(make(tmp_path / "b", [kid, dad, good]))["findings"] == []


def test_a_claim_recorded_as_employment(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs"), P("o", "PublicBody", name="CIA"), P("o2", "Company", name="Acme Ltd"),
            P("e1", "Employment", notes="Joe Bloggs told bizarre stories about his adventures as a CIA agent.", employee="p", employer="o"),
            P("e2", "Employment", notes="Joe Bloggs falsely claimed to have worked for Acme Ltd.", employee="p", employer="o2"),
            P("e3", "Employment", notes="Joe Bloggs worked for Acme Ltd. He later claimed fame.", employee="p", employer="o2")]
    got = _by_rule(rules.rule_check(make(tmp_path, recs)))["claim: employment"]
    assert sorted(f["records"][0] for f in got) == ["e1", "e2"] and "CIA" in got[0]["quote"] + got[1]["quote"]


def test_a_position_named_like_a_person(tmp_path):
    recs = [P("p", "Person", name="Rafael Eitan"), P("pos1", "Position", name="Rafael Eitan", notes="Rafael Eitan led it."),
            P("pos2", "Position", name="Commanding Officer, NISC", notes="Commanding Officer, NISC.")]
    got = _by_rule(rules.rule_check(make(tmp_path, recs)))["positions.yaml: person"]
    assert [f["records"] for f in got] == [["pos1", "p"]]
