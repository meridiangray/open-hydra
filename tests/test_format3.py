"""Format 3: each row of notes/format-3.md's table, and `hydra-ctl upgrade` that moves a format-2 archive on (to format 4,
whose own steps are tests/test_format4.py)."""
import json

import pytest
import yaml

from _template import copy_template  # noqa: E402
from hydra import cli, media  # noqa: E402
from hydra.shape import archetypes  # noqa: E402
from hydra.checks import lint  # noqa: E402
from hydra.build import run as build  # noqa: E402
from hydra.schema import loader as schema  # noqa: E402
from hydra.archive import layout, manifest, resources  # noqa: E402
from hydra.archive import vcs, vcsread  # noqa: E402
import test_fold as t  # noqa: E402


def write(root, rel, text):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


@pytest.fixture
def new(tmp_path):
    root = copy_template(tmp_path / "a")
    for f in t.DEMO.glob("*.json"):
        if f.name != "manifest.json":                     # format 2's file; the fixture folder still holds it
            (root / layout.COLLECTIONS_DIR / f.name).write_bytes(f.read_bytes())
    return root


@pytest.fixture
def old(new):
    """The same archive as format 2 wrote it."""
    names = sorted(p.stem for p in (new / layout.COLLECTIONS_DIR).glob("*.json"))
    doc = yaml.safe_load((new / layout.MANIFEST).read_text(encoding="utf-8"))
    doc["format"] = 2
    doc["prefix"] = "case"
    (new / layout.MANIFEST).write_text(yaml.safe_dump(doc), encoding="utf-8")
    write(new, layout.OLD_COLLECTIONS_MANIFEST, json.dumps(
        {"format": 2, "collections": {n: {"prefix": "own" if i == 0 else "case", "file": f"{n}.json"} for i, n in enumerate(names)}}))
    write(new, "session/incoming/.gitkeep", "")
    write(new, "session/incoming/face.png", "png")
    write(new, "session/notes.txt", "keep me")
    write(new, f"{layout.INTERNAL}/wiki.yaml", "about: From the stray file\n")
    write(new, "universe/universe.yaml", "title: t\nuid: abcdefgh\nmembers:\n  self: {}\n")
    write(new, "universe/review/archetypes.yaml", "# decisions\n7mh311qfyh8v:\n  diplomatic-mission: 'yes'\n")
    write(new, layout.HINTS, "hints:\n  - match: {schema: Person}\n    set:   {badge: crown}\n# set: {badge: x}\n")
    return new, names


def test_the_format_is_4_and_a_new_archive_is_stamped_with_it(tmp_path):
    assert layout.FORMAT_VERSION == 4
    assert cli.main(["init", str(tmp_path / "n"), "--name", "n"]) == 0
    assert resources.archive_format(tmp_path / "n") == 4
    assert not (tmp_path / "n" / "session").exists()


def test_the_build_keeps_prefixes_in_hydra_yaml_and_the_list_in_parsed(new):
    names = sorted(p.stem for p in (new / layout.COLLECTIONS_DIR).glob("*.json"))
    manifest.set_collection(new, names[0], prefix="mine")
    build.build_archive(new)
    assert not (new / layout.OLD_COLLECTIONS_MANIFEST).exists()
    listed = json.loads((new / layout.COLLECTIONS_LIST).read_text(encoding="utf-8"))
    assert listed[names[0]]["prefix"] == "mine" and set(listed) == set(names)
    assert "format" not in yaml.safe_load((new / layout.BUILD_YAML).read_text(encoding="utf-8"))
    assert yaml.safe_load((new / layout.MANIFEST).read_text(encoding="utf-8"))["collections"][names[0]] == {"prefix": "mine"}


def test_the_manifest_writers_check_the_spec_and_keep_comments(new):
    text = (new / layout.MANIFEST).read_text(encoding="utf-8")
    manifest.set_defaults_off(new, {"hints", "generic"})
    got = (new / layout.MANIFEST).read_text(encoding="utf-8")
    assert "defaults_off: [generic, hints]" in got and "# same_name" in got        # a flow list; the comments stay
    assert resources.defaults_off(new) == {"generic", "hints"}
    manifest.set_defaults_off(new, set())
    assert (new / layout.MANIFEST).read_text(encoding="utf-8") == text
    with pytest.raises(SystemExit, match="left unchanged"):
        manifest.set_collection(new, "x", prefix="Main")
    assert (new / layout.MANIFEST).read_text(encoding="utf-8") == text


def test_defaults_command_writes_through_the_manifest(new, capsys):
    assert cli.main(["defaults", "off", str(new), "hierarchy"]) == 0
    assert yaml.safe_load((new / layout.MANIFEST).read_text(encoding="utf-8"))["defaults_off"] == ["hierarchy"]
    assert cli.main(["defaults", "on", str(new)]) == 0
    assert "defaults_off" not in (new / layout.MANIFEST).read_text(encoding="utf-8")


def test_the_ftm_stamp_is_checked(new):
    assert schema.ftm_hash(new) == yaml.safe_load((new / layout.MANIFEST).read_text(encoding="utf-8"))["ftm"]
    assert [i for i in lint.check(new) if i["code"] == "archive.ftm-changed"] == []
    f = next((new / layout.FTM_DIR / "followthemoney").glob("Person.yaml"))
    f.write_text(f.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    assert [i["where"] for i in lint.check(new) if i["code"] == "archive.ftm-changed"] == ["ftm"]


def test_universe_archetype_decisions_are_arch_lines_in_the_verdicts(new):
    write(new, "universe/universe.yaml", "title: t\nuid: abcdefgh\nmembers:\n  self: {}\n")
    defs = archetypes.definitions(new)
    aid = next(iter(defs))
    archetypes.decide(new, "7mh311qfyh8v", aid, "yes")
    doc = yaml.safe_load((new / layout.UNIVERSE_VERDICTS).read_text(encoding="utf-8"))
    assert doc == {"arc-H-7mh311qfyh8v": {aid: "yes"}}
    assert archetypes.decisions(new) == {"7mh311qfyh8v": {aid: "yes"}}
    assert not (new / "universe" / "review" / "archetypes.yaml").exists()
    archetypes.decide(new, "7mh311qfyh8v", aid, "clear")
    assert archetypes.decisions(new) == {}


def test_a_hint_sets_badges_as_a_list(new):
    from hydra.shape import rules
    assert rules.rule_set({"set": {"badges": ["crown"]}}) == {"badges": ["crown"]}
    assert rules.rule_set({"set": {"badges": "crown"}}) == {"badges": ["crown"]}
    assert rules.rule_set({"set": {"badge": "crown"}}) == {}                          # format 2's name: not read (upgrade moves it)
    write(new, layout.HINTS, "hints:\n  - match: {schema: Person}\n    set:   {badge: crown}\n")
    assert any(i["code"] == "hints.shape" for i in lint.check(new))                   # ...but format 3 says so
    write(new, layout.HINTS, "hints:\n  - match: {schema: Person}\n    set:   {badges: [crown]}\n")
    assert not any(i["code"] == "hints.shape" for i in lint.check(new))


def test_a_format_2_archive_is_refused_and_says_how_to_move_it(old):
    root, _ = old
    with pytest.raises(SystemExit, match=r"format 2.*hydra-ctl upgrade"):
        resources.archive(root)                                        # a command that writes
    with pytest.raises(SystemExit, match=r"format 2.*hydra-ctl upgrade"):
        resources.archive(root, read_only=True)                        # and one that reads
    assert resources.archive(root, older=True) == root                 # the upgrade itself
    assert [i["code"] for i in lint.check(root) if i["code"] == "archive.old-format"] == ["archive.old-format"]
    from hydra.archive import manifest as m
    assert not m.prefix_conf(root)["collections"]                      # manifest.json is the upgrade's to read


def test_upgrade_previews_then_moves_everything(old, capsys):
    root, names = old
    before = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert cli.main(["upgrade", str(root)]) == 0
    said = capsys.readouterr().out
    assert "Nothing changed" in said and "manifest.json" in said and "session/" in said
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == before
    steps = len(vcsread.log(root)) + (0 if vcsread.is_repo(root) else 1)           # the upgrade makes the repository first
    assert cli.main(["upgrade", str(root), "--confirm"]) == 0
    out = capsys.readouterr().out
    assert "notes.txt" in out                                          # what cannot be placed is named, not deleted
    doc = yaml.safe_load((root / layout.MANIFEST).read_text(encoding="utf-8"))
    assert doc["format"] == 4
    assert doc["collections"][names[0]]["prefix"] == "own" and doc["collections"][names[-1]]["prefix"] == "case"
    assert not (root / layout.OLD_COLLECTIONS_MANIFEST).exists()
    assert not (root / layout.INTERNAL / "wiki.yaml").exists()
    assert yaml.safe_load((root / "wiki.yaml").read_text(encoding="utf-8")) == {"about": "From the stray file"}
    assert [m.name for m in media.archive_store(root).list()]                  # the picture is in the media store, by its hash
    assert (root / "session" / "notes.txt").is_file() and not (root / "session" / "incoming").exists()
    assert yaml.safe_load((root / layout.UNIVERSE_VERDICTS).read_text(encoding="utf-8")) == {
        "arc-H-7mh311qfyh8v": {"diplomatic-mission": "yes"}}
    assert not (root / "universe/review/archetypes.yaml").exists()
    hints = (root / layout.HINTS).read_text(encoding="utf-8")
    assert "set:   {badges: [crown]}" in hints and "# set: {badge: x}" in hints     # comments are not rewritten
    snaps = vcsread.log(root)
    assert len(snaps) == steps + 1 and snaps[0]["subject"] == "Upgrade to format 4" and snaps[0]["trailers"]["Kind"] == "upgrade"
    assert cli.main(["upgrade", str(root), "--confirm"]) == 0
    assert "already format 4" in capsys.readouterr().out
    got = build.build_archive(root, write=False)
    assert got["issues"] is not None
    assert resources.archive(root) == root                              # writes are open now
    assert [i for i in lint.check(root) if i["code"] in ("archive.old-format", "layout.old-folder")] == []


def test_upgrade_refuses_while_another_writer_holds_the_lock(old, capsys):
    """Another process holding `.hydra/write.lock`: the preview says so (1), the confirm is Busy, nothing changes."""
    import os
    from hydra.archive import upgrade, writelock
    root, _ = old
    lock = writelock.path(root)
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"holder": "wiki", "pid": os.getppid(), "since": "2026-11-26T00:00:00Z",
                                "host": writelock.HOST, "token": "x"}), encoding="utf-8")
    assert writelock.status(root)                                         # a live writer, not this process
    before = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert upgrade.run(root, False) == 1
    out = capsys.readouterr().out
    assert "wiki is writing" in out and "Nothing changed" in out
    with pytest.raises(writelock.Busy):
        upgrade.run(root, True)
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == before
    assert (root / layout.OLD_COLLECTIONS_MANIFEST).is_file()


def test_upgrade_commits_unsaved_edits_first(old, capsys):
    from hydra.archive import upgrade
    root, _ = old
    vcs.init(root)                                                        # a no-op when the fixture already made it
    vcs.commit(root, "before the upgrade", kind="edits")
    assert upgrade.refusal(root) is None                                  # committed: free to go
    write(root, "collections/extra.json", "[]")
    assert vcsread.dirty(root)
    assert upgrade.run(root, True) == 0
    log = vcsread.log(root, "HEAD", 10)
    assert [s["subject"] for s in log[:2]] == [f"Upgrade to format {layout.FORMAT_VERSION}", "Edits before upgrade"]
    assert "collections/extra.json" in vcsread.tree(root, log[1]["sha"]) and not vcsread.dirty(root)


def test_the_ids_survive_the_upgrade(old):
    """The prefixes format 2's manifest held are the prefixes hydra.yaml holds after the move: every record keeps its id."""
    from hydra.archive import upgrade
    root, _ = old
    held = {n: e["prefix"] for n, e in json.loads((root / layout.OLD_COLLECTIONS_MANIFEST).read_text(encoding="utf-8"))
            ["collections"].items()}
    upgrade.run(root, True, say=lambda *_: None)
    assert {n: e["prefix"] for n, e in manifest.read(root)["collections"].items()} == held
    ids = _ids(root)
    assert any(i.startswith("own:") for i in ids) and any(i.startswith("case:") for i in ids)


def _ids(root):
    ir = json.loads((root / layout.READS["declared"]).read_text(encoding="utf-8"))
    return sorted(i for i in ir["nodes"] if i.startswith(("alpha:", "late:", "imp:")) or ":" in i)


def test_a_new_collection_pins_its_prefix_with_its_first_write(tmp_path):
    """Ids never change because the archive's prefix or name changes later: the prefix is written to hydra.yaml
    by the write that makes the collection (not by the build), and only when it is not set yet."""
    from hydra.archive import collections_io
    assert cli.main(["init", str(tmp_path / "a"), "--name", "First name", "--prefix", "alpha"]) == 0
    root = tmp_path / "a"
    rec = [{"id": "p1", "schema": "Person", "properties": {"name": ["Ann Lee"]}}]
    collections_io.upsert(root, "people", rec)
    assert manifest.read(root)["collections"]["people"] == {"prefix": "alpha"}
    before = (root / layout.MANIFEST).read_text(encoding="utf-8")
    collections_io.upsert(root, "people", rec)                                  # a second write changes nothing
    assert (root / layout.MANIFEST).read_text(encoding="utf-8") == before
    build.build_archive(root)
    assert (root / layout.MANIFEST).read_text(encoding="utf-8") == before       # the build writes nothing authored
    ids = _ids(root)
    assert "alpha:p1" in ids
    doc = yaml.safe_load(before)
    doc["prefix"], doc["name"] = "late", "Second name"
    (root / layout.MANIFEST).write_text(yaml.safe_dump(doc), encoding="utf-8")
    collections_io.upsert(root, "other", [{"id": "p2", "schema": "Person", "properties": {"name": ["Bo Kim"]}}])
    assert manifest.read(root)["collections"]["other"] == {"prefix": "late"}    # a later collection takes the prefix then
    build.build_archive(root)
    ids2 = _ids(root)
    assert "alpha:p1" in ids2 and "late:p2" in ids2 and set(ids) <= set(ids2)


def test_import_pins_the_prefix_too(tmp_path, capsys):
    assert cli.main(["init", str(tmp_path / "a"), "--name", "n", "--prefix", "alpha"]) == 0
    root = tmp_path / "a"
    src = tmp_path / "imp.json"
    src.write_text(json.dumps([{"id": "x1", "schema": "Person", "properties": {"name": ["Cy Vale"]}}]), encoding="utf-8")
    assert cli.main(["import", str(root), str(src), "--format", "ftm", "--name", "imp", "--no-build"]) == 0
    assert manifest.read(root)["collections"]["imp"] == {"prefix": "alpha"}
