"""checks.values: dates, amounts, names and basis words against their quote and the archive; read only."""
from _checks_archive import P, make, make_stale, tree

from hydra.checks import values


def _rules(r):
    out = {}
    for f in r["findings"]:
        out.setdefault(f["rule"], []).append(f)
    return out


def _emp(i, quote, **kw):
    return P(i, "Employment", notes=quote, employee="p", employer="o", **kw)


def test_date_more_precise_than_its_quote(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs"), P("o", "Company", name="Acme Ltd"),
            _emp("e1", "In March 1986 Joe Bloggs joined Acme Ltd.", startDate="1986-03-19"),
            _emp("e2", "On 19 March 1986 Joe Bloggs joined Acme Ltd.", startDate="1986-03-19"),
            _emp("e3", "Joe Bloggs joined Acme Ltd in 1986.", startDate="1986-03"),
            _emp("e4", "Joe Bloggs joined Acme Ltd in 1985.", startDate="1986")]
    hit = _rules(values.value_check(make(tmp_path, recs)))["date-in-quote"]
    assert sorted(f["records"][0] for f in hit) == ["e1", "e3", "e4"]
    assert all(f["severity"] == "error" for f in hit)


def test_date_in_quote_is_public_and_the_old_name_still_works():
    assert values.date_in_quote("In 1986 he joined.", "1986", False) is None
    assert "not in the quote" in values.date_in_quote("In 1985 he joined.", "1986", False)
    assert values._date_in_quote is values.date_in_quote


def test_ocr_variant_names(tmp_path):
    recs = [P("a", "Person", name="Harnilton Brown", notes="Harnilton Brown spoke."),
            P("b", "Person", name="Hamilton Brown", notes="Hamilton Brown spoke."),
            P("c", "Organization", name="Navy ~ederal Credit Union", notes="Navy ~ederal Credit Union lent it."),
            P("d", "Organization", name="Navy Federal Credit Union", notes="Navy Federal Credit Union lent it.")]
    got = _rules(values.value_check(make(tmp_path, recs)))
    assert len(got["ocr-variant"]) == 2
    assert [f["records"][0] for f in got["name-junk"]] == ["c"]
    assert {r for f in got["ocr-variant"] for r in f["records"]} >= {"a", "b", "c", "d"}


def test_basis_word_only_where_the_quote_reports(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs"), P("o", "Company", name="Acme Ltd"),
            _emp("e1", "Joe Bloggs worked for Acme Ltd.", meta={"basis": {"employer": "reported"}}),
            _emp("e2", "According to the file, Joe Bloggs worked for Acme Ltd.", meta={"basis": {"employer": "reported"}}),
            _emp("e3", "Acquaintances claim Joe Bloggs worked for Acme Ltd.", meta={"basis": {"employer": "claimed"}})]
    got = _rules(values.value_check(make(tmp_path, recs)))["basis-word"]
    assert [f["records"] for f in got] == [["e1"]]


def test_amount_currency_and_name_in_quote(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs"), P("o", "Company", name="Acme Ltd"),
            P("m1", "Payment", notes="Acme Ltd paid Joe Bloggs $1.5 million.", payer="o", beneficiary="p", amount="1500000", currency="USD"),
            P("m2", "Payment", notes="Acme Ltd paid Joe Bloggs 50,000 dollars.", payer="o", beneficiary="p", amount="60000", currency="XXL"),
            P("n1", "Person", name="Zed Quux", notes="Joe Bloggs spoke.")]
    got = _rules(values.value_check(make(tmp_path, recs)))
    assert [f["records"] for f in got["amount-in-quote"]] == [["m2"]]
    assert [f["records"] for f in got["currency-code"]] == [["m2"]]
    assert [f["records"] for f in got["name-in-quote"]] == [["n1"]]


def test_cross_record_dates(tmp_path):
    recs = [P("q", "Person", name="Ann Early", birthDate="1960", deathDate="1980", notes="Ann Early, 1960 to 1980."),
            P("o", "Company", name="Acme Ltd"),
            P("e1", "Employment", notes="Ann Early joined Acme Ltd in 1950.", employee="q", employer="o", startDate="1950"),
            P("e2", "Employment", notes="Ann Early left Acme Ltd in 1975, joining in 1976.", employee="q", employer="o",
              startDate="1976", endDate="1975"),
            P("e3", "Employment", notes="Ann Early worked for Acme Ltd in 1990.", employee="q", employer="o", startDate="1990")]
    got = _rules(values.value_check(make(tmp_path, recs)))
    assert [f["records"] for f in got["before-birth"]] == [["e1"]]
    assert [f["records"] for f in got["after-death"]] == [["e3"]]
    assert [f["records"] for f in got["date-order"]] == [["e2"]]


def test_two_birth_dates_on_one_entity(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs", birthDate=["1960", "1970"], notes="Joe Bloggs was born in 1960 or 1970.")]
    got = _rules(values.value_check(make(tmp_path, recs)))
    assert len(got["birth-conflict"]) == 1


def test_stale_pages_report_stale_and_write_nothing(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs", birthDate="1960-02-03", notes="Born in 1960.")]
    root = make(tmp_path, recs)
    make_stale(root)
    before = tree(root)
    r = values.value_check(root)
    assert r["stale"] and any(f["rule"] == "date-in-quote" for f in r["findings"])
    assert tree(root) == before


def test_said_told_stated_are_reporting_phrases(tmp_path):
    words = ["Joe Bloggs said he worked for Acme Ltd.", "Joe Bloggs told police he worked for Acme Ltd.",
             "Joe Bloggs stated that he worked for Acme Ltd.", "Joe Bloggs recalled working for Acme Ltd."]
    recs = [P("p", "Person", name="Joe Bloggs"), P("o", "Company", name="Acme Ltd")]
    recs += [_emp(f"e{i}", q, meta={"basis": {"employer": "reported"}}) for i, q in enumerate(words)]
    assert "basis-word" not in _rules(values.value_check(make(tmp_path, recs)))


def test_numbered_series_are_not_near_spellings(tmp_path):
    recs = [P("a", "PublicBody", name="NISC-33", notes="NISC-33 analysed ships."),
            P("b", "PublicBody", name="NISC-34", notes="NISC-34 analysed ships."),
            P("c", "Organization", name="Hamilton Bros", notes="Hamilton Bros sold it."),
            P("d", "Organization", name="Hamiltun Bros", notes="Hamiltun Bros sold it.")]
    got = _rules(values.value_check(make(tmp_path, recs)))["near-spelling"]
    assert {r for f in got for r in f["records"]} == {"c", "d"}


def test_contained_name_is_for_bodies_not_places(tmp_path):
    recs = [P("a", "Place", name="Georgetown", notes="Georgetown is near."), P("b", "Place", name="Georgetown University Hospital", notes="Georgetown University Hospital."),
            P("c", "Organization", name="Stanford", notes="Stanford."), P("d", "Organization", name="Stanford University", notes="Stanford University.")]
    got = _rules(values.value_check(make(tmp_path, recs)))["contained-name"]
    assert {r for f in got for r in f["records"]} == {"c", "d"}


def test_described_is_not_a_reporting_phrase_but_a_glued_appears_is(tmp_path):
    recs = [P("p", "Person", name="Joe Bloggs"), P("o", "Company", name="Acme Ltd"),
            _emp("e1", "Joe Bloggs described his job at Acme Ltd.", meta={"basis": {"employer": "reported"}}),
            _emp("e2", "The operationappears to have lasted until Acme Ltd closed.", meta={"basis": {"employer": "inferred"}}),
            _emp("e3", "Acme Ltd disappears from the files.", meta={"basis": {"employer": "inferred"}})]
    got = _rules(values.value_check(make(tmp_path, recs)))["basis-word"]
    assert sorted(f["records"][0] for f in got) == ["e1", "e3"]


def test_contained_name_skips_a_unit_number_or_a_role(tmp_path):
    recs = [P("a", "PublicBody", name="Naval Intelligence", notes="Naval Intelligence."),
            P("b", "PublicBody", name="Naval Intelligence Command", notes="Naval Intelligence Command."),
            P("c", "PublicBody", name="Naval Intelligence Support Center (NISC-33)", notes="Naval Intelligence Support Center (NISC-33)."),
            P("d", "PublicBody", name="Naval Investigative Service", notes="Naval Investigative Service."),
            P("e", "PublicBody", name="Naval Investigative Service (NIS)", notes="Naval Investigative Service (NIS)."),
            P("f", "PublicBody", name="Naval Intelligence Command (NIC)", notes="Naval Intelligence Command (NIC).")]
    got = _rules(values.value_check(make(tmp_path, recs)))["contained-name"]
    assert {r for f in got for r in f["records"]} == {"b", "d", "e", "f"}     # the two Commands are one body with an abbreviation added; a, c are not paired


def test_the_front_of_a_possessive_is_a_tie_hint_with_its_sentence(tmp_path):
    q = "He sought a job with the State Department's Bureau of Intelligence and Research."
    recs = [P("a", "PublicBody", name="State Department", notes="The State Department."),
            P("b", "PublicBody", name="State Department's Bureau of Intelligence and Research", notes=q)]
    got = _rules(values.value_check(make(tmp_path, recs)))
    assert "contained-name" not in got
    assert len(got["tie-hint"]) == 1 and got["tie-hint"][0]["quote"] == q


def test_quote_header_fires_on_a_splice_only(tmp_path):
    recs = [P("a", "Person", name="Joe Bloggs", notes="Joe Bloggs lied about the naval 8 After his arrest he was seen."),
            P("b", "Person", name="Ann Early", notes="Ann Early left in 1980. 4 Joe Bloggs came later."),
            P("c", "Person", name="Cy Late", notes="Cy Late was born on 7 August 1954 and MORI DocID 12345 followed."),
            P("d", "Person", name="Di Mid", notes="Di Mid arrived in 1950 and left 3 July 1960.")]
    got = _rules(values.value_check(make(tmp_path, recs)))["quote-header"]
    assert sorted(f["records"][0] for f in got) == ["a", "b"]
