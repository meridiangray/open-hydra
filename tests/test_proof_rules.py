"""Proof rules: a name is never proof that two records are one entity (health-check L5), and a quote is a full clause
read from the source it is attributed to (M8)."""
from hydra.schema import loader as schema
from hydra.api import sources as src
from hydra.identity import classify, index as index_mod, match, merge as m

from _paths import HYDRA as ROOT

TEMPLATE = ROOT / "src" / "hydra" / "template"
PARAMS = TEMPLATE / ".hydra" / "schema" / "params"


def _decide(how_owner, how_asset):
    """Two Ownership records whose owner and asset both resolve to the same records, each by `how`."""
    schema.load(root=str(TEMPLATE))
    pcs = {"Ownership": classify.classify("Ownership", PARAMS)}
    a = {"id": "o1", "schema": "Ownership", "properties": {"owner": ["Alice Quill"], "asset": ["Acme Holdings"]}}
    b = {"id": "o2", "schema": "Ownership", "properties": {"owner": ["Alice Quill"], "asset": ["Acme Holdings"]}}
    resolved = {}
    for rid in ("o1", "o2"):
        resolved[(rid, "owner")] = ("p1", how_owner, ["p1"])
        resolved[(rid, "asset")] = ("c1", how_asset, ["c1"])
    return match.decide(a, b, pcs, resolved)


def test_references_resolved_by_name_are_not_proof():
    for how in ("name-exact", "name-subset"):
        got = _decide(how, how)
        assert got is None or got[0] != "auto", how
    status, criteria, hows = _decide("name-exact", "name-exact")
    assert status == "proposed" and "entity-exact" not in hows         # asked, never joined
    assert _decide("name-subset", "name-subset") is None               # reported by resolve_reference, never matched


def test_an_end_by_id_still_proves_when_the_other_is_by_name():
    status, _c, hows = _decide("id", "name-exact")
    assert status == "auto" and hows.count("entity-exact") == 1 and "name-ref" in hows


def test_references_resolved_by_id_or_pin_are_proof():
    for hows in (("id", "id"), ("pinned", "pinned"), ("id", "pinned")):
        status, criteria, got = _decide(*hows)
        assert status == "auto" and "entity-exact" in got, hows


def test_a_word_subset_name_never_clashes_either():
    schema.load(root=str(TEMPLATE))
    pcs = classify.classify("Occupancy", PARAMS)
    a = {"id": "a", "schema": "Occupancy", "properties": {"holder": ["x"]}}
    b = {"id": "b", "schema": "Occupancy", "properties": {"holder": ["y"]}}
    res = {("a", "holder"): ("p1", "name-subset", ["p1"]), ("b", "holder"): ("p2", "name-subset", ["p2"])}
    conflict, hows, _ = match.compare_detail(a, b, pcs, res)
    assert not conflict and not hows


def test_resolve_reference_still_reports_a_word_subset_name():
    schema.load(root=str(TEMPLATE))
    org = {"id": "org1", "schema": "PublicBody", "properties": {"name": ["Port Authority"]}}
    pc = classify.classify("PublicBody", PARAMS)
    idx = {"PublicBody": index_mod.build_index([org], "PublicBody", pc)}
    got, how, _c = m.resolve_reference("Authority", "LegalEntity", sorted(schema.SCHEMA), idx)
    assert (got, how) == ("org1", "name-subset")


# ---- M8 ----------------------------------------------------------------------------------------------------------

TEXT = "Began temporary duty with Anti-Terrorist Alert Center. He was a Navy analyst at the time."


def test_a_short_quote_is_warned_not_refused():
    # verbatim judges the words only (place names use it too); shortness is a warning until the owner picks a rule
    assert src.verbatim("Navy analyst", [TEXT])
    assert src.short_quote("Began temporary duty with Anti-Terrorist")                 # 5 words, half a sentence
    assert src.short_quote("Navy analyst")
    assert src.short_quote("Began temporary duty with Anti-Terrorist Alert") is None   # 6 words
    assert src.short_quote("He was a Navy analyst at the time.") is None
    assert src.short_quote("Alert Center.") is None                                   # ends in a full stop


def test_the_quote_messages_say_the_rule():
    assert "at least 6 words" in src.short_quote("Navy analyst")
    assert "word for word" in src.quote_problem("Began the long march to the sea today", [TEXT])
    assert src.quote_problem("Navy analyst", [TEXT]) is None
    assert src.quote_problem("He was a Navy analyst at the time.", [TEXT]) is None


def test_a_quote_is_matched_only_against_the_texts_given():
    other = "The committee met on Tuesday to hear the full report."
    assert src.verbatim("The committee met on Tuesday to hear", [other])
    assert not src.verbatim("The committee met on Tuesday to hear", [TEXT])
