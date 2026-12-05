"""collectionops: create, rename, merge, move and group collections without losing a record, an id or an H."""
import json

import pytest
import yaml

from _template import copy_template  # noqa: E402
from hydra.records import collectionops as ops  # noqa: E402
from hydra.archive import collections_io, layout, manifest, recordindex, resources  # noqa: E402


def rec(i, name, schema="Person", **props):
    return {"id": i, "schema": schema, "properties": {"name": [name], **props}}


@pytest.fixture
def arch(tmp_path):
    root = copy_template(tmp_path / "a")
    (root / "universe").mkdir()
    (root / "universe" / "universe.yaml").write_text("title: t\nuid: abcdefgh\nmembers:\n  self: {}\n", encoding="utf-8")
    doc = yaml.safe_load((root / layout.MANIFEST).read_text(encoding="utf-8"))
    doc.update(prefix="case", collections={"people": {"title": "People", "views": {"org": True}}},
               collection_groups={"all": {"title": "All", "collections": ["people", "orgs"]}})
    (root / layout.MANIFEST).write_text(yaml.safe_dump(doc), encoding="utf-8")
    d = root / layout.COLLECTIONS_DIR
    (d / "people.json").write_text(json.dumps([rec("ann", "Ann Lee"), rec("bob", "Bob Ray")], indent=1), encoding="utf-8")
    (d / "orgs.json").write_text(json.dumps([rec("acme", "Acme Corp", "Company"), rec("bob2", "Bo Bay")], indent=1), encoding="utf-8")
    (d / "extra.json").write_text("".join(json.dumps(r) + "\n" for r in [rec("cy", "Cy Young")]), encoding="utf-8")
    for n in ("people", "orgs", "extra"):
        manifest.pin_prefix(root, n)
    recordindex.rebuild(root)
    return root


def ids(root):
    return {n: [r["id"] for r in collections_io.read(collections_io.path(root, n))[0]] for n in collections_io.names(root)}


def built_ids(root):
    return sorted(resources.declared_nodes(root))


def test_create_works_in_a_new_empty_archive(tmp_path):
    """Pollard run (2026-11-21): collection_create failed with "no records to build from yet" on a new archive."""
    root = copy_template(tmp_path / "empty")
    for f in (root / layout.COLLECTIONS_DIR).glob("*.json"):
        f.unlink()
    out = ops.create(root, "people", "People", confirm=True)
    assert out["changed"] and collections_io.path(root, "people").is_file()
    assert collections_io.read(collections_io.path(root, "people"))[0] == []


def test_nothing_is_written_without_confirm(arch):
    before = (arch / layout.MANIFEST).read_text(encoding="utf-8"), ids(arch)
    for out in (ops.rename(arch, "people", "folk"), ops.merge(arch, "people", "orgs"), ops.move(arch, ["cy"], "people"),
                ops.set_group(arch, "g", ["people"]), ops.create(arch, "new", "New")):
        assert out["changed"] is False and "next" in out
    assert before == ((arch / layout.MANIFEST).read_text(encoding="utf-8"), ids(arch))


def test_rename_keeps_ids_views_groups_and_prefix(arch):
    from hydra.build import run as build
    build.build_archive(arch)
    was = built_ids(arch)
    out = ops.rename(arch, "people", "folk", confirm=True, who="t")
    assert out["changed"] and out["groups"] == ["all"]
    assert ids(arch)["folk"] == ["ann", "bob"] and "people" not in ids(arch)
    doc = manifest.read(arch)
    assert doc["collections"]["folk"]["title"] == "People" and doc["collections"]["folk"]["views"] == {"org": True}
    assert doc["collections"]["folk"]["prefix"] == "case" and "people" not in doc["collections"]
    assert doc["collection_groups"]["all"]["collections"] == ["folk", "orgs"]
    assert built_ids(arch) == was                                   # the build derives the same records
    listing = json.loads((arch / layout.COLLECTIONS_LIST).read_text(encoding="utf-8"))
    assert "folk" in listing and "people" not in listing and listing["folk"]["prefix"] == "case"


def test_rename_refuses_what_it_cannot_do(arch):
    for old, new, why in (("nope", "x", "no such collection"), ("people", "orgs", "collection exists"),
                          ("people", "bad name", "bad collection name"), ("people", "people", "same name")):
        with pytest.raises(ops.OpError) as e:
            ops.rename(arch, old, new)
        assert e.value.error == why and e.value.do


def test_rename_unpinned_collection_pins_the_old_prefix(arch):
    (arch / layout.COLLECTIONS_DIR / "loose.json").write_text(json.dumps([rec("z", "Zed")]), encoding="utf-8")
    doc = manifest.read(arch)
    assert "loose" not in doc["collections"]
    pre = ops.prefix_of(arch, "loose")
    ops.rename(arch, "loose", "tight", confirm=True)
    assert manifest.read(arch)["collections"]["tight"]["prefix"] == pre


def test_merge_moves_every_record_and_drops_the_collection(arch):
    out = ops.merge(arch, "people", "orgs", confirm=True)
    assert out["changed"] and out["moves"] == 2 and out["groups"] == ["all"]
    assert ids(arch)["people"] == ["ann", "bob", "acme", "bob2"] and "orgs" not in ids(arch)
    assert manifest.read(arch)["collection_groups"]["all"]["collections"] == ["people"]


def test_merge_keeps_the_target_file_form_and_identical_duplicates(arch):
    (arch / layout.COLLECTIONS_DIR / "extra.json").write_text(
        "".join(json.dumps(r) + "\n" for r in [rec("cy", "Cy Young"), rec("ann", "Ann Lee")]), encoding="utf-8")
    out = ops.merge(arch, "extra", "people", confirm=True)
    assert out["identical_duplicates"] == ["ann"]
    recs, lines = collections_io.read(collections_io.path(arch, "extra"))
    assert lines and [r["id"] for r in recs] == ["cy", "ann", "bob"]


def test_merge_refuses_a_clash_and_different_prefixes(arch):
    (arch / layout.COLLECTIONS_DIR / "orgs.json").write_text(json.dumps([rec("ann", "Another Ann")]), encoding="utf-8")
    with pytest.raises(ops.OpError, match="clash"):
        ops.merge(arch, "people", "orgs")
    manifest.set_collection(arch, "extra", prefix="other")
    with pytest.raises(ops.OpError, match="different id prefixes"):
        ops.merge(arch, "people", "extra")


def test_move_records_between_collections_keeps_each_whole(arch):
    out = ops.move(arch, ["bob", "cy"], "orgs", confirm=True)
    assert out["changed"] and out["moves"] == 2
    assert ids(arch) == {"people": ["ann"], "orgs": ["acme", "bob2", "bob", "cy"], "extra": []}
    moved = next(r for r in collections_io.read(collections_io.path(arch, "orgs"))[0] if r["id"] == "bob")
    assert moved == rec("bob", "Bob Ray")


def test_move_refuses_the_whole_batch_when_one_cannot_go(arch):
    manifest.set_collection(arch, "extra", prefix="other")
    before = ids(arch)
    with pytest.raises(ops.OpError, match="cannot move") as e:
        ops.move(arch, ["bob", "cy", "ghost"], "orgs", confirm=True)
    assert "ghost" in e.value.why and "cy" in e.value.why
    assert ids(arch) == before


def test_move_round_trip_loses_nothing(arch):
    from hydra.build import run as build
    build.build_archive(arch)
    was = built_ids(arch)
    ops.move(arch, ["ann", "bob"], "orgs", confirm=True)
    ops.move(arch, ["ann", "bob"], "people", confirm=True)
    ops.merge(arch, "people", "extra", confirm=True)
    ops.rename(arch, "people", "all-in", confirm=True)
    now = ids(arch)
    assert sorted(i for v in now.values() for i in v) == ["acme", "ann", "bob", "bob2", "cy"]
    assert built_ids(arch) == was


def test_a_failed_rebuild_puts_everything_back(arch, monkeypatch):
    before = ids(arch), (arch / layout.MANIFEST).read_text(encoding="utf-8")
    calls = []

    def boom(root):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("build broke")
    monkeypatch.setattr(ops, "_rebuild", boom)
    with pytest.raises(ops.OpError, match="failed"):
        ops.rename(arch, "people", "folk", confirm=True)
    assert (ids(arch), (arch / layout.MANIFEST).read_text(encoding="utf-8")) == before


def test_create_pins_a_prefix_and_makes_an_empty_collection(arch):
    out = ops.create(arch, "fresh", "Fresh start", confirm=True)
    assert out["changed"] and ids(arch)["fresh"] == []
    e = manifest.read(arch)["collections"]["fresh"]
    assert e["title"] == "Fresh start" and e["prefix"] == "case"
    with pytest.raises(ops.OpError, match="exists"):
        ops.create(arch, "fresh")
    with pytest.raises(ops.OpError, match="bad collection name"):
        ops.create(arch, "../x")


def test_groups_are_set_changed_and_removed(arch):
    ops.set_group(arch, "pair", ["people", "extra"], "A pair", confirm=True)
    assert manifest.read(arch)["collection_groups"]["pair"] == {"title": "A pair", "collections": ["people", "extra"]}
    ops.set_group(arch, "pair", ["extra"], confirm=True)
    assert manifest.read(arch)["collection_groups"]["pair"] == {"title": "A pair", "collections": ["extra"]}
    ops.set_group(arch, "pair", [], confirm=True)
    assert "pair" not in manifest.read(arch)["collection_groups"]
    with pytest.raises(ops.OpError, match="no such collection"):
        ops.set_group(arch, "g", ["ghost"])


def test_old_format_is_refused(arch):
    manifest.set_top(arch / layout.MANIFEST, "format", 2)
    with pytest.raises(ops.OpError, match="old archive format"):
        ops.rename(arch, "people", "folk")


def test_delete_removes_an_empty_collection_its_entry_and_its_group_place(arch):
    ops.create(arch, "oops", title="Made by mistake", confirm=True, who="t")
    allg = manifest.read(arch)["collection_groups"]
    allg["all"]["collections"].append("oops")
    allg["solo"] = {"title": "Solo", "collections": ["oops"]}
    manifest.set_top(manifest.path(arch), "collection_groups", allg)
    pre = ops.delete(arch, "oops")
    assert pre["changed"] is False and pre["groups_removed"] == ["solo"] and "title" in pre["drops"]
    assert "oops" in collections_io.names(arch)
    out = ops.delete(arch, "oops", confirm=True, who="t")
    assert out["changed"]
    assert "oops" not in collections_io.names(arch)
    doc = manifest.read(arch)
    assert "oops" not in (doc.get("collections") or {})
    assert doc["collection_groups"]["all"]["collections"] == ["people", "orgs"] and "solo" not in doc["collection_groups"]


def test_delete_refuses_a_collection_that_holds_records(arch):
    with pytest.raises(ops.OpError) as e:
        ops.delete(arch, "people", confirm=True)
    assert e.value.error == "not empty"
    assert ids(arch)["people"] == ["ann", "bob"]
    with pytest.raises(ops.OpError):
        ops.delete(arch, "nowhere")


def test_group_description_is_set_kept_over_edits_and_dropped(arch):
    ops.set_group_description(arch, "all", "Two sources, read together.\n\nSecond line.  ")
    assert manifest.read(arch)["collection_groups"]["all"]["description"] == "Two sources, read together.\n\nSecond line."
    ops.set_group(arch, "all", ["people", "orgs", "extra"], "All of it", confirm=True)             # a regroup keeps the text
    g = manifest.read(arch)["collection_groups"]["all"]
    assert g["description"].startswith("Two sources") and g["title"] == "All of it"
    ops.set_group_description(arch, "all", "")
    assert "description" not in manifest.read(arch)["collection_groups"]["all"]
    with pytest.raises(ops.OpError, match="no such group"):
        ops.set_group_description(arch, "ghost", "x")
    with pytest.raises(ops.OpError, match="too long"):
        ops.set_group_description(arch, "all", "x" * 4001)


def test_delete_rebuilds_the_geo_layer_instead_of_keeping_it(arch, monkeypatch):
    """core-H5: a deleted collection's places must not be copied forward from the old located layer."""
    from hydra.universe import build as ubuild
    ops.create(arch, "oops", title="Made by mistake", confirm=True, who="t")
    seen = []
    real = ubuild.build
    monkeypatch.setattr(ubuild, "build", lambda r, **k: (seen.append(k), real(r, **k))[1])
    ops.delete(arch, "oops", confirm=True, who="t")
    assert seen and not seen[-1].get("keep_geo")
