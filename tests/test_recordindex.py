"""hydra.archive.recordindex: one row per record kept by the writes that change records, found-by-id reads through it,
a note found in its source is not looked for again, and an amend checks only the records it changes."""
import json
from pathlib import Path

import pytest

from hydra.api import recordcheck, records
from hydra.archive import collections_io, layout, recordindex
from hydra.cli import index as cli_index
from hydra.cli import init as hinit
from hydra.schema import loader as schema

TEXT = "Ann Lee married Bo Grant in 1990. Ann Lee was born in 1952. Cy Dole sold the farm in 1999."


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    schema.load(root=root)
    out = records.ingest(root, [
        {"id": "ann", "schema": "Person", "properties": {"name": ["Ann Lee"], "notes": ["Ann Lee was born in 1952."]}},
        {"id": "bo", "schema": "Person", "properties": {"name": ["Bo Grant"]}},
        {"id": "cy", "schema": "Person", "properties": {"name": ["Cy Dole"], "notes": ["Cy Dole sold the farm in 1999."]}},
    ], {"text": TEXT, "title": "Lee notes"}, "people", rebuild=False)
    assert out["saved"], out
    return root


def test_a_save_keeps_a_row_per_record_and_locates_the_notes(arch):
    ix = recordindex.index(arch)
    assert (arch / layout.RECORDS_JSONL).is_file() and (arch / layout.RECORDS_META).is_file()
    assert [r["bare"] for r in ix.records("people")] == ["ann", "bo", "cy"]
    assert ix.record("c:ann")["id"] == "c:ann" and ix.record("ann")["name"] == "Ann Lee"
    assert ix.home("c:bo") == "people" and ix.home("nobody") is None
    [note] = ix.where("ann")
    assert note["quote"] == "Ann Lee was born in 1952." and note["source"] and note["start"] == TEXT.index("Ann Lee was born")
    assert ix.counts()["people"]["count"] == 3 and ix.counts()["people"]["schemas"] == {"Person": 3}
    assert ix.page("people", 1, 1)[0] == 3 and [r["bare"] for r in ix.page("people", 1, 1)[1]] == ["bo"]
    assert "Lee notes" in ix.source_titles().values()


def test_a_write_keeps_the_index_in_the_same_call(arch):
    f = collections_io.path(arch, "people")
    recs, lines = collections_io.read(f)
    collections_io.write(f, recs[:2], lines)
    assert [r["bare"] for r in recordindex.index(arch).records("people")] == ["ann", "bo"]
    collections_io.upsert(arch, "people", [{"id": "dee", "schema": "Person", "properties": {"name": ["Dee Fox"]}}])
    assert recordindex.index(arch).name("dee") == "Dee Fox"
    collections_io.remove(arch, "people", ["ann"])
    assert recordindex.index(arch).home("ann") is None
    assert [n for n, _ in collections_io.find(arch, "c:dee")] == ["people"] and collections_io.find(arch, "ann") == []


def test_a_read_looks_at_the_meta_file_only(arch, monkeypatch):
    recordindex.index(arch)
    stats = []
    real = recordindex._stamp
    monkeypatch.setattr(recordindex, "_stamp", lambda f: stats.append(Path(f).name) or real(f))
    monkeypatch.setattr(recordindex, "files", lambda root: pytest.fail("a reader listed the collection files"))
    for _ in range(3):
        recordindex.index(arch)
    assert stats == ["records.meta.json"] * 3


def test_an_archive_with_no_index_says_how_to_make_one(arch):
    (arch / layout.RECORDS_META).unlink()
    with pytest.raises(ValueError, match="hydra index records"):
        recordindex.index(arch)


def test_ids_skip_the_collection_being_replaced(arch):
    ix = recordindex.index(arch)
    assert set(ix.ids()) >= {"ann", "bo", "cy"} and "ann" not in ix.ids(skip="people")


def test_backfill_writes_the_index_of_an_archive_that_has_none(arch, capsys):
    for rel in (layout.RECORDS_JSONL, layout.RECORDS_META):
        (arch / rel).unlink()
    assert cli_index.main(["records", str(arch)]) == 0
    assert "records indexed" in capsys.readouterr().out
    assert recordindex.index(arch).home("cy") == "people"


def test_a_located_note_is_not_looked_for_again(arch, monkeypatch):
    calls = []
    real = recordcheck.verbatim
    monkeypatch.setattr(recordcheck, "verbatim", lambda n, texts: calls.append(n) or real(n, texts))
    out = records.check_records(arch, [{"id": "ann", "schema": "Person",
                                        "properties": {"name": ["Ann Lee"], "notes": ["Ann Lee was born in 1952."],
                                                       "sources": [recordindex.index(arch).record("ann")["sources"][0]]}}],
                                "people")
    assert out["ok"] and calls == []
    out = records.check_records(arch, [{"id": "ann", "schema": "Person",
                                        "properties": {"name": ["Ann Lee"], "notes": ["Ann Lee was born in 1953."],
                                                       "sources": [recordindex.index(arch).record("ann")["sources"][0]]}}],
                                "people")
    assert not out["ok"] and calls == ["Ann Lee was born in 1953."]


def test_an_amend_checks_only_the_records_it_changes(arch):
    f = collections_io.path(arch, "people")
    recs, lines = collections_io.read(f)
    recs[2]["properties"]["notes"] = ["Cy Dole never sold the farm."]            # a bad note on a record the amend leaves alone
    collections_io.write(f, recs, lines)
    ann = json.loads(json.dumps(recs[0]))
    ann["properties"]["alias"] = ["A. Lee"]
    out = records.amend_records(arch, "people", records=[ann], confirm=False)
    assert out["preview"] and out["changed"] == ["ann"] and not out.get("errors")
    done = records.amend_records(arch, "people", records=[ann], confirm=True, rebuild=False)
    assert done["saved"] and recordindex.index(arch).name("ann") == "Ann Lee"
    bad = json.loads(json.dumps(recs[2]))
    assert records.amend_records(arch, "people", records=[bad], confirm=False)["errors"]


def test_a_confirm_is_written_from_its_preview(arch, monkeypatch):
    f = collections_io.path(arch, "people")
    ann = json.loads(f.read_text(encoding="utf-8"))[0]
    ann["properties"]["alias"] = ["A. Lee"]
    records.amend_records(arch, "people", records=[ann], confirm=False)
    monkeypatch.setattr(records, "check_records", lambda *a, **k: pytest.fail("checked again"))
    assert records.amend_records(arch, "people", records=[ann], confirm=True, rebuild=False)["saved"]


def test_a_row_keeps_the_ends_aliases_and_properties_a_reader_needs(arch):
    collections_io.upsert(arch, "people", [
        {"id": "ann2", "schema": "Person", "properties": {"name": ["Ann"], "alias": ["Annie", " "], "birthDate": ["1952"]}},
        {"id": "tie", "schema": "Family", "properties": {"person": ["ann"], "relative": ["bo"], "role": ["wife"], "notes": ["Ann Lee was born in 1952."]}}])
    ix = recordindex.index(arch)
    assert ix.record("ann2")["alias"] == ["Annie"] and ix.record("ann2")["props"]["birthDate"] == ["1952"]
    tie = ix.record("tie")
    assert tie["ends"] == ["ann", "bo"] and tie["name"] == "" and ix.names()["tie"] == "Ann Lee → Bo Grant" and ix.names()["c:tie"] == "Ann Lee → Bo Grant"
    assert "notes" not in tie["props"] and "sources" not in tie["props"] and tie["props"]["role"] == ["wife"]
    assert ix.properties(tie)["notes"] == ["Ann Lee was born in 1952."] and ix.by_name("Family", "ann lee → bo grant") == [tie]


def test_an_index_of_an_older_row_format_is_refused_until_it_is_made_again(arch, capsys):
    meta = json.loads((arch / layout.RECORDS_META).read_text(encoding="utf-8"))
    for m in meta.values():
        m.pop("v", None)
    (arch / layout.RECORDS_META).write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="hydra index records"):
        recordindex.index(arch)
    assert cli_index.main(["records", str(arch)]) == 0
    assert recordindex.index(arch).record("ann")["props"]["name"] == ["Ann Lee"]


def test_the_rebuild_flag_makes_every_row_again(arch, capsys):
    assert cli_index.main(["records", str(arch), "--rebuild"]) == 0
    assert "records indexed" in capsys.readouterr().out


def test_a_cut_index_is_rebuilt_whole_by_the_next_write(arch):
    collections_io.upsert(arch, "other", [{"id": "zed", "schema": "Person", "properties": {"name": ["Zed Ames"]}}])
    jf = arch / layout.RECORDS_JSONL
    jf.write_text(jf.read_text(encoding="utf-8")[:-30], encoding="utf-8")                # a crash cut the rows
    collections_io.upsert(arch, "other", [{"id": "yan", "schema": "Person", "properties": {"name": ["Yan Roe"]}}])
    ix = recordindex.index(arch)
    assert [r["bare"] for r in ix.records("people")] == ["ann", "bo", "cy"]               # not emptied
    assert [r["bare"] for r in ix.records("other")] == ["zed", "yan"]


def test_a_collection_file_that_does_not_parse_raises_naming_it(arch):
    f = collections_io.path(arch, "people")
    f.write_text("[{\"id\": \"ann\"", encoding="utf-8")
    with pytest.raises(ValueError, match="people.json"):
        recordindex.update(arch, "people")
