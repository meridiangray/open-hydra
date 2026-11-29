"""hydra.api.records (plans/imports.md I2b): `check_records` and `amend_records` as registry operations on a scratch
archive (a preview writes nothing; confirm writes one history step), hydra-mcp's names as re-exports of the moved
functions, a relationship's notes checked against the sources it is saved or cited with (gap a), and a basis state
removed with `null` (gap b)."""
import json

import pytest

from hydra.schema import loader as schema
from hydra.archive import layout
from hydra.archive.history import store as history
from hydra.api import ApiError, Ctx, hooks, recordcheck, records, registry
from hydra.cli import init as hinit

TEXT = "Ann Lee married Bo Grant in 1990. Ann Lee was born in 1952."


def steps(root):
    return [s["id"] for s in history.log(root, limit=500)]


def tree(root) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def collection(root, name="people") -> list[dict]:
    return json.loads((root / layout.COLLECTIONS_DIR / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    schema.load(root=root)
    out = records.ingest(root, [
        {"id": "ann", "schema": "Person", "properties": {"name": ["Ann Lee"], "birthDate": ["1952"]},
         "basis": {"birthDate": "recalled"}},
        {"id": "bo", "schema": "Person", "properties": {"name": ["Bo Grant"]}},
        {"id": "fam1", "schema": "Family", "properties": {"person": ["ann"], "relative": ["bo"],
                                                          "relationship": ["spouse"],
                                                          "notes": ["Ann Lee married Bo Grant in 1990."]}},
    ], {"text": TEXT, "title": "Lee notes"}, "people", rebuild=False)
    assert out["saved"], out
    history.snapshot(root, "start", force=True)
    return root


def ctx_for(root, **kw):
    return Ctx(root, actor="agent:test-client", run="mcp#t1", **kw)


# ---- the operations -------------------------------------------------------------------------------------------------

def test_both_operations_are_registered_for_every_front_end():
    check, amend = registry.get("check_records"), registry.get("amend_records")
    assert not check.writes and check.toolset == "core" and check.cli == "records check"
    assert amend.writes and amend.toolset == "core" and amend.route == ("POST", "/records/amend")
    assert "confirm" in amend.input.model_fields and "confirm" not in check.input.model_fields


def test_check_records_reads_only_and_validates_its_arguments(arch):
    before, top = tree(arch), steps(arch)
    out = registry.get("check_records")(ctx_for(arch), {
        "records": [{"schema": "Person", "properties": {"name": ["Cy Moss"], "notes": ["Ann Lee was born in 1952."]}}],
        "source": {"text": TEXT}})
    assert out["ok"] is True and out["errors"] == [] and out["records"][0]["id"].startswith("per-")
    bad = registry.get("check_records")(ctx_for(arch), {
        "records": [{"schema": "Person", "properties": {"name": ["Cy Moss"], "notes": ["Cy Moss was born in 1950."]}}],
        "source": {"text": TEXT}})
    assert bad["ok"] is False and "word for word" in bad["errors"][0]
    with pytest.raises(ApiError) as e:
        registry.get("check_records")(ctx_for(arch), {"records": [], "link_by": "nickname"})
    assert e.value.code == "invalid" and "link_by" in e.value.message
    assert tree(arch) == before and steps(arch) == top


def test_amend_preview_writes_nothing(arch):
    before, top = tree(arch), steps(arch)
    out = registry.get("amend_records")(ctx_for(arch), {
        "collection": "people", "records": [{"id": "bo", "schema": "Person", "properties": {"name": ["Bo Grant"],
                                                                                           "nationality": ["us"]}}]})
    assert out["preview"] is True and out["message"] == "amend people: 1 changed, 0 added, 0 removed"
    assert out["would"]["diff"] == {"bo": {"nationality": {"now": None, "new": ["us"]}}} and out["lines"] == ["change bo"]
    assert tree(arch) == before and steps(arch) == top


def test_amend_confirm_writes_one_step(arch):
    top = steps(arch)
    out = registry.get("amend_records")(ctx_for(arch, confirm=True), {
        "collection": "people", "records": [{"id": "bo", "schema": "Person", "properties": {"name": ["Bo Grant"],
                                                                                           "nationality": ["us"]}}]})
    assert out["applied"] is True and out["changed"] == ["collections/people.json"]
    assert out["result"] == {"collection": "people", "changed": ["bo"], "added": [], "removed": [], "warnings": []}
    now = steps(arch)
    assert len(now) == len(top) + 1 and out["step"] == now[0]
    assert history.log(arch, limit=1)[0]["message"] == "amend people: 1 changed, 0 added, 0 removed (run mcp#t1)"
    bo = next(r for r in collection(arch) if r["id"] == "bo")
    assert bo["properties"]["nationality"] == ["us"] and bo["properties"]["sources"]        # its source stays cited


def test_amend_with_errors_is_refused_and_writes_nothing(arch):
    before, top = tree(arch), steps(arch)
    for confirm in (False, True):
        with pytest.raises(ApiError) as e:
            registry.get("amend_records")(ctx_for(arch, confirm=confirm), {
                "collection": "people", "records": [{"id": "bo", "schema": "Person",
                                                     "properties": {"name": ["Bo Grant"], "birthDate": ["soon"]}}]})
        assert e.value.code == "invalid" and "bo.birthDate: 'soon' is not a date" in e.value.payload["errors"][0]
    with pytest.raises(ApiError) as e:
        registry.get("amend_records")(ctx_for(arch), {"collection": "nobody", "records": []})
    assert e.value.code == "not_found"
    assert tree(arch) == before and steps(arch) == top


def test_the_log_hook_hears_an_applied_amend(arch):
    heard = []
    hooks.on("log", "test", lambda root, message: heard.append(message))
    try:
        registry.get("amend_records")(ctx_for(arch, confirm=True), {"collection": "people", "remove": ["fam1"]})
    finally:
        hooks.off("log", "test")
    assert heard == ["amend people: 0 changed, 0 added, 1 removed"]


def test_hydra_mcp_names_are_the_moved_functions():
    pytest.importorskip("hydra_mcp")
    from hydra.api import errors, files, mint, sources
    from hydra_mcp import agent, core, files as mfiles, mint as mmint, sources as msources
    assert core.check_records is records.check_records and core.ingest is records.ingest
    assert core.storable is recordcheck.storable and core.IngestError is errors.IngestError
    assert agent.amend_records is records.amend_records
    assert msources.verbatim is sources.verbatim and msources.fetch is sources.fetch
    assert msources.text_of is sources.text_of and msources.page_labels_of is sources.page_labels_of
    assert mfiles is files and mmint is mint


# ---- gap a: a relationship's notes are checked against the sources it is saved or cited with ----------------------

def _fam(note):
    return {"id": "fam1", "schema": "Family", "properties": {"person": ["ann"], "relative": ["bo"],
                                                             "relationship": ["spouse"], "notes": [note]}}


def test_a_saved_relationship_is_checked_against_its_collections_source(arch):
    stored = [r for r in collection(arch) if r["id"] == "fam1"]
    assert "sources" not in stored[0]["properties"]                         # FtM gives a Family no `sources`
    ok = records.check_records(arch, stored, "people")
    assert ok["ok"] and not [w for w in ok["warnings"] if "no source text" in w]
    bad = records.amend_records(arch, "people", [_fam("Ann Lee married Bo Grant in Paris.")], confirm=False)
    assert bad["saved"] is False and "fam1.notes" in bad["errors"][0] and "word for word" in bad["errors"][0]


def test_a_relationship_is_checked_against_its_citation_rows(arch):
    sid = json.loads((arch / layout.SOURCE_ENTRIES / "people.json").read_text(encoding="utf-8"))[0]["id"]
    ties = arch / layout.COLLECTIONS_DIR / "ties.json"
    ties.write_text(json.dumps([{**_fam("Ann Lee married Bo Grant in 1990."), "id": "fam2"}]), encoding="utf-8")
    rec = json.loads(ties.read_text(encoding="utf-8"))
    before = records.check_records(arch, rec, "ties")
    assert [w for w in before["warnings"] if w.startswith("fam2.notes: no source text")]   # nothing to check against
    (arch / layout.SOURCES_DIR).mkdir(parents=True, exist_ok=True)
    (arch / layout.SOURCES_DIR / "citations.jsonl").write_text(
        json.dumps({"record": "c:fam2", "source": sid, "quote": "Ann Lee married Bo Grant in 1990."}) + "\n",
        encoding="utf-8")
    after = records.check_records(arch, rec, "ties")
    assert after["ok"] and not [w for w in after["warnings"] if "no source text" in w]
    wrong = records.check_records(arch, [{**rec[0], "properties": {**rec[0]["properties"],
                                                                     "notes": ["They divorced in 1999."]}}], "ties")
    assert not wrong["ok"] and "fam2.notes" in wrong["errors"][0]


def test_a_relationship_in_a_new_batch_is_checked_against_the_batch_source(arch):
    out = records.check_records(arch, [{**_fam("Ann Lee married Bo Grant in 1990."), "id": "fam3"}],
                                source={"text": TEXT})
    assert out["ok"] and not [w for w in out["warnings"] if "no source text" in w]


# ---- gap b: a basis state removed with null --------------------------------------------------------------------------

def _ann(**extra):
    return {"id": "ann", "schema": "Person", "properties": {"name": ["Ann Lee"], "birthDate": ["1952"]}, **extra}


def test_a_value_given_again_keeps_its_basis_and_null_removes_it(arch):
    assert next(r for r in collection(arch) if r["id"] == "ann")["_meta"]["basis"] == {"birthDate": "recalled"}
    op = registry.get("amend_records")
    op(ctx_for(arch, confirm=True), {"collection": "people", "records": [_ann()]})
    assert next(r for r in collection(arch) if r["id"] == "ann")["_meta"]["basis"] == {"birthDate": "recalled"}
    pre = records.amend_records(arch, "people", [_ann(basis={"birthDate": None})], confirm=False)
    assert pre.get("preview") is True and "errors" not in pre             # null is no state, so no basis error
    assert next(r for r in collection(arch) if r["id"] == "ann")["_meta"]["basis"] == {"birthDate": "recalled"}
    op(ctx_for(arch, confirm=True), {"collection": "people", "records": [_ann(basis={"birthDate": None})]})
    assert "_meta" not in next(r for r in collection(arch) if r["id"] == "ann")


def test_an_amend_that_changes_a_value_carries_its_approx_marker_and_null_removes_it(arch):
    def ann():
        return next(r for r in collection(arch) if r["id"] == "ann")
    new = {"id": "ann", "schema": "Person", "properties": {"name": ["Ann Lee"], "birthDate": ["1950"]}}
    out = records.amend_records(arch, "people", [{**new, "_meta": {"approx": {"birthDate": "circa"}}}])
    assert out["saved"], out
    assert ann()["properties"]["birthDate"] == ["1950"] and ann()["_meta"]["approx"] == {"birthDate": "circa"}
    out = records.amend_records(arch, "people", [new])                          # given again, no marker: it stays
    assert out["saved"] and ann()["_meta"]["approx"] == {"birthDate": "circa"}
    out = records.amend_records(arch, "people", [{**new, "properties": {**new["properties"], "birthDate": ["1951"]}}])
    assert out["saved"] and "approx" not in (ann().get("_meta") or {})        # a changed value without one loses it
    out = records.amend_records(arch, "people", [{**new, "_meta": {"approx": {"birthDate": "circa"}}}])
    out = records.amend_records(arch, "people", [{**new, "_meta": {"approx": {"birthDate": None}}}])
    assert out["saved"] and "approx" not in (ann().get("_meta") or {})        # null removes it


def test_null_basis_on_a_new_record_is_no_error():
    recs = recordcheck.normalize([{"schema": "Person", "properties": {"name": ["Cy"]}, "basis": {"birthDate": None}}])
    assert "_meta" not in recs[0]
    kept = recordcheck.normalize([{"schema": "Person", "properties": {"name": ["Cy"], "birthDate": ["1950"]},
                               "_meta": {"basis": {"birthDate": "reported", "name": None}}}])
    assert kept[0]["_meta"]["basis"] == {"birthDate": "reported"}


def test_an_amend_keeps_the_fields_outside_ftm_unless_it_changes_them(arch):
    out = records.amend_records(arch, "people", [{"id": "bo", "schema": "Person", "properties": {
        "name": ["Bo Grant"], "favouriteColour": ["blue"]}}])
    assert out["saved"], out
    bo = next(r for r in collection(arch) if r["id"] == "bo")
    assert bo["_meta"]["extra"]["favouriteColour"]["values"] == ["blue"]
    out = records.amend_records(arch, "people", [{"id": "bo", "schema": "Person", "properties": {"name": ["Bo W. Grant"]}}])
    assert out["saved"], out
    bo = next(r for r in collection(arch) if r["id"] == "bo")
    assert bo["properties"]["name"] == ["Bo W. Grant"]
    assert bo["_meta"]["extra"]["favouriteColour"]["values"] == ["blue"]       # the amend did not mention it: it stays
    out = records.amend_records(arch, "people", [{"id": "bo", "schema": "Person", "properties": {"name": ["Bo W. Grant"]},
                                                  "_meta": {"extra": {"favouriteColour": None}}}])
    assert out["saved"], out
    assert "_meta" not in next(r for r in collection(arch) if r["id"] == "bo")  # null removes it


def test_a_quote_that_never_names_the_record_warns_but_never_blocks(arch):
    """quote-names-it: a record's notes must contain its name or an alias (normalised); ties and unnamed records are exempt."""
    src = {"text": "The Atlantic and Great Western was a railroad. The railroad agent did not attempt to deny it.",
           "title": "Rails"}
    named = {"id": "r1", "schema": "Company", "properties": {"name": ["Atlantic and Great Western"],
                                                              "notes": ["The railroad agent did not attempt to deny it."]}}
    rep = records.check_records(arch, [named], "people", source=src)
    hits = [w for w in rep["warnings"] if recordcheck.QUOTE_NAMES_IT in w]
    assert rep["ok"] and len(hits) == 1 and hits[0].startswith("r1.notes [quote-names-it]")
    ok = {**named, "id": "r2", "properties": {"name": ["Atlantic and Great Western"],
                                              "notes": ["The Atlantic and Great Western was a railroad."]}}
    alias = {**named, "id": "r3", "properties": {"name": ["A&GW"], "alias": ["Atlantic and Great Western"],
                                                 "notes": ["The Atlantic and Great Western was a railroad."]}}
    tie = {"id": "t1", "schema": "Membership", "properties": {"member": ["ann"], "organization": ["bo"],
                                                              "notes": ["The Atlantic and Great Western was a railroad."]}}
    rep = records.check_records(arch, [ok, alias, tie], "people", source=src)
    assert not [w for w in rep["warnings"] if recordcheck.QUOTE_NAMES_IT in w]
