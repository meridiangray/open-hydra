"""Record ids that are not minted (a page flow's working ids, `evt-<name>`, an `ent-` on a Person) get minted ids in the
upgrade's re-mint step (archive/upgrade.py): records, references, decisions, citations, task claims and the H-table follow,
computed Hs keep their bodies, a confirmed sameAs keeps its basis, and the old ids stay findable in `.hydra/reminted.json`."""
import json

import pytest
import yaml

from _template import copy_template  # noqa: E402
from hydra.api import mint  # noqa: E402
from hydra.archive import layout, manifest, resources, upgrade, writelock  # noqa: E402
from hydra.archive.history import branches, store as history  # noqa: E402
from hydra.build import freshness, run as build  # noqa: E402
from hydra.records import entities  # noqa: E402
from hydra.review import ids, verdicts as vd  # noqa: E402
from hydra.shape import archetypes  # noqa: E402
from hydra.universe import build as ubuild, layer, table  # noqa: E402

PEOPLE = [{"id": "person-ann-lee", "schema": "Person", "properties": {"name": ["Ann Lee"]}},
          {"id": "person-ann-lee-2", "schema": "Person", "properties": {"name": ["Ann Lee"]}},
          {"id": "per-aaaaaaaaaa", "schema": "Person", "properties": {"name": ["Bo Kay"]}},           # minted: stays
          {"id": "acme", "schema": "Company", "properties": {"name": ["Acme"]}},                      # one plain word: stays
          {"id": "ent-cccccccccc", "schema": "Person", "properties": {"name": ["Cy Vale"]}}]          # minted as another kind
TIES = [{"id": "p3-t1", "schema": "Employment", "properties": {"employee": ["person-ann-lee"], "employer": ["acme"]}},
        {"id": "evt-annual-meeting", "schema": "Event", "properties": {"name": ["Annual meeting"], "involved": ["per-aaaaaaaaaa"]}}]
OLD = {"person-ann-lee", "person-ann-lee-2", "ent-cccccccccc", "p3-t1", "evt-annual-meeting"}


def _write(root, rel, text):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def _canon(root):
    return {r["body"]: r for r in resources.read_jsonl(root / layout.UNIVERSE_PARSED / "canon.jsonl")}


@pytest.fixture
def archive(tmp_path):
    root = copy_template(tmp_path / "a")
    _write(root, "collections/people.json", json.dumps(PEOPLE, indent=1))
    _write(root, "collections/ties.json", json.dumps(TIES, indent=1))
    _write(root, layout.UNIVERSE_MANIFEST, "title: t\nuid: abcdefgh\nmembers:\n  self: {}\n")
    tag = build.build_archive(root)["prefixes"]["people"]
    row = next(r for r in resources.review_rows(root).values() if r.get("rel") == "sameAs"
               and {r["a"], r["b"]} == {f"{tag}:person-ann-lee", f"{tag}:person-ann-lee-2"})
    _write(root, layout.VERDICTS, f"# decisions\n{row['id']}: {{status: confirmed, basis: {row['basis']}}}\n"
                                  f"cap-{tag}:person-ann-lee: Ann\n")
    _write(root, f"{layout.SOURCES_DIR}/citations.jsonl",
           json.dumps({"record": f"{tag}:p3-t1", "source": "doc-x", "quote": "person-ann-lee-ish stays"}) + "\n")
    _write(root, f"{layout.TASKS_DIR}/tsk-aaaaaaaaaa.md", f"---\nid: tsk-aaaaaaaaaa\nclaims:\n- evidence:\n  - {tag}:p3-t1\n---\n")
    build.build_archive(root)
    ubuild.build(root)
    return root, tag, row


def test_the_upgrade_mints_ids_for_bespoke_ones_and_everything_naming_them_follows(archive, capsys):
    root, tag, row = archive
    assert set(upgrade.bespoke_ids(root)) == OLD
    hs = _canon(root)
    before = (root / "collections" / "people.json").read_bytes()
    assert upgrade.run(root, False) == 0
    said = capsys.readouterr().out
    assert "ids not minted: 5 record(s)" in said and "Nothing changed" in said
    assert (root / "collections" / "people.json").read_bytes() == before                  # a preview changes nothing

    assert upgrade.run(root, True) == 0
    new = upgrade.reminted(root)
    assert set(new) == OLD and all(mint.is_minted(v) for v in new.values())
    assert {o: v[:3] for o, v in new.items()} == {"person-ann-lee": "per", "person-ann-lee-2": "per", "ent-cccccccccc": "per",
                                                  "p3-t1": "emp", "evt-annual-meeting": "evt"}
    doc = json.loads((root / upgrade.REMINTED).read_text(encoding="utf-8"))
    assert doc["prefix"] == manifest.read(root).get("prefix")                            # a page-flow run's minted.json shape
    people = {r["id"]: r for r in json.loads((root / "collections" / "people.json").read_text(encoding="utf-8"))}
    assert {"per-aaaaaaaaaa", "acme"} <= set(people) and not OLD & set(people)
    emp = json.loads((root / "collections" / "ties.json").read_text(encoding="utf-8"))[0]
    assert emp["id"] == new["p3-t1"] and emp["properties"] == {"employee": [new["person-ann-lee"]], "employer": ["acme"]}
    key = ids.merge_key(f"{tag}:{new['person-ann-lee']}", f"{tag}:{new['person-ann-lee-2']}")
    said = yaml.safe_load((root / layout.VERDICTS).read_text(encoding="utf-8"))
    assert set(said) == {key, f"cap-{tag}:{new['person-ann-lee']}"} and said[key]["status"] == "confirmed"
    cite = json.loads((root / layout.SOURCES_DIR / "citations.jsonl").read_text(encoding="utf-8"))
    assert cite["record"] == f"{tag}:{new['p3-t1']}" and cite["quote"] == "person-ann-lee-ish stays"
    assert f"{tag}:{new['p3-t1']}" in (root / layout.TASKS_DIR / "tsk-aaaaaaaaaa.md").read_text(encoding="utf-8")

    build.build_archive(root)
    ubuild.build(root)
    assert resources.review_rows(root)[key]["status"] == "confirmed"                       # its basis moved with it: not stale
    after = _canon(root)
    assert set(after) == set(hs) and {b: r["title"] for b, r in after.items()} == {b: r["title"] for b, r in hs.items()}
    assert upgrade.in_format_steps(root) == []                                            # once: a second run has nothing
    assert upgrade.run(root, True) == 0 and "nothing to do" in capsys.readouterr().out


def test_an_old_id_written_again_takes_the_id_it_took_before(archive):
    root, _, _ = archive
    upgrade.run(root, True, say=lambda *_: None)
    first = upgrade.reminted(root)
    _write(root, "collections/late.json", json.dumps([TIES[0]]))                         # an old run saves its working id again
    history.snapshot(root, "an old run saved")
    assert upgrade.run(root, True, say=lambda *_: None) == 0
    late = json.loads((root / "collections" / "late.json").read_text(encoding="utf-8"))
    assert late[0]["id"] == first["p3-t1"] and upgrade.reminted(root) == first
    assert late[0]["properties"]["employee"] == [first["person-ann-lee"]]                  # its references too


def test_the_remint_refuses_while_another_writer_holds_the_archive(archive):
    root, _, _ = archive
    lock = writelock.path(root)
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"holder": "wiki", "pid": 1, "since": "2026-11-26T10:00:00Z", "host": "nt:elsewhere",
                                "token": "t", "beat": 1.0}), encoding="utf-8")
    before = (root / "collections" / "people.json").read_bytes()
    with pytest.raises(writelock.Busy):
        upgrade.run(root, True, say=lambda *_: None)
    assert (root / "collections" / "people.json").read_bytes() == before and set(upgrade.bespoke_ids(root)) == OLD


def test_an_upgrade_after_a_history_restore_judges_by_the_archive_not_its_last_build(archive):
    """Restored to before an upgrade, the files hold the old ids while the last build still holds the new ones: the
    upgrade builds again first, so the decisions follow (no orphan) and a stored computed H is published (CZ337)."""
    root, tag, _ = archive
    acme = next(r["body"] for r in _canon(root).values() if f"self/{tag}:acme" in r["members"])
    layer.set_pin(root, f"{archetypes.KEY}{acme}", {next(iter(archetypes.definitions(root)), "x"): "yes"})
    pre = history.snapshot(root, "before the upgrade")
    hs = _canon(root)
    assert upgrade.run(root, True, say=lambda *_: None) == 0
    build.build_archive(root)                                                            # the last build: the upgraded archive
    branches.restore(root, pre)
    assert set(upgrade.bespoke_ids(root)) == OLD and not freshness.up_to_date(root)
    said = []
    assert upgrade.run(root, True, say=said.append) == 0
    assert any("stored bodies: 1 computed H(s)" in s for s in said)
    new = upgrade.reminted(root)
    key = ids.merge_key(f"{tag}:{new['person-ann-lee']}", f"{tag}:{new['person-ann-lee-2']}")
    got = build.build_archive(root)
    assert [i for i in got["issues"] if i["code"] == "verdicts.orphan"] == []
    assert resources.review_rows(root)[key]["status"] == "confirmed"
    assert table.load(root)[acme]["state"] == "p" and entities.unsafe(root) == []
    after = _canon(root)
    assert {b: r["title"] for b, r in after.items()} == {b: r["title"] for b, r in hs.items()}   # every H keeps its body
    said = []
    assert upgrade.run(root, True, say=said.append) == 0 and "nothing to do" in said[0]


def test_a_decision_on_records_written_after_the_last_build_follows_the_re_mint(archive):
    """The decisions are traced through the rows of the files as they are now, not the last build's: a format-2
    archive (not built first) edited after its build keeps its decisions on the new records."""
    root, tag, _ = archive
    f = root / "collections" / "people.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    recs += [{"id": "person-zed-quill", "schema": "Person", "properties": {"name": ["Zed Quill"]}},
             {"id": "person-zed-quill-2", "schema": "Person", "properties": {"name": ["Zed Quill"]}}]
    f.write_text(json.dumps(recs, indent=1), encoding="utf-8")
    old = ids.merge_key(f"{tag}:person-zed-quill", f"{tag}:person-zed-quill-2")
    vd.set_verdict(root / layout.VERDICTS, old, "rejected")
    manifest.set_top(manifest.path(root), "format", 2)
    history.snapshot(root, "two more, decided before a build")
    assert old not in resources.review_rows(root)                                       # the last build never saw them
    assert upgrade.run(root, True, say=lambda *_: None) == 0
    new = upgrade.reminted(root)
    key = ids.merge_key(f"{tag}:{new['person-zed-quill']}", f"{tag}:{new['person-zed-quill-2']}")
    said = yaml.safe_load((root / layout.VERDICTS).read_text(encoding="utf-8"))
    assert old not in said and said[key] == "rejected"
    build.build_archive(root)
    assert key in resources.review_rows(root)


def test_a_record_whose_id_is_its_own_key_elsewhere_keeps_it(archive):
    """A record the Wikidata reader wrote (`Q42`, `upstream: wikidata:Q42`, cited by `Q42-wikidata`) is not re-minted:
    its id is Wikidata's key, written in the citation's title and address too, and a later read merges by it."""
    root, _, _ = archive
    f = root / "collections" / "wikidata.json"
    f.write_text(json.dumps([
        {"id": "Q42", "schema": "Person", "properties": {"name": ["Dee Ray"], "upstream": ["wikidata:Q42"],
                                                       "sources": ["Q42-wikidata"]}},
        {"id": "Q42-wikidata", "schema": "Article", "properties": {"title": ["Wikidata: Dee Ray (Q42)"],
                                                                  "sourceUrl": ["https://www.wikidata.org/wiki/Q42"]}}],
        indent=1), encoding="utf-8")
    before = f.read_bytes()
    history.snapshot(root, "a Wikidata read")
    assert set(upgrade.bespoke_ids(root)) == OLD
    assert upgrade.run(root, True, say=lambda *_: None) == 0
    assert "Q42" not in upgrade.reminted(root) and f.read_bytes() == before


def test_a_key_in_a_declared_namespace_is_not_an_id_even_when_a_record_shares_its_text(archive):
    root, tag, _ = archive
    f = root / "collections" / "people.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    recs.append({"id": "Q42", "schema": "Person", "properties": {"name": ["Dee Ray"]}})                 # a record id that is a Q-number
    recs[0]["properties"]["upstream"] = ["wikidata:Q42"]                                                  # another record pinned to the key
    f.write_text(json.dumps(recs, indent=1), encoding="utf-8")
    history.snapshot(root, "a Q record")
    assert upgrade.run(root, True, say=lambda *_: None) == 0
    new = upgrade.reminted(root)
    after = {r["id"]: r for r in json.loads(f.read_text(encoding="utf-8"))}
    assert "Q42" in new and new["Q42"] in after                                                           # the record is re-minted
    assert next(r for r in after.values() if r["properties"]["name"] == ["Ann Lee"])["properties"]["upstream"] == ["wikidata:Q42"]
