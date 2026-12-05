"""Format 4: the H change log (format-upgrade S5) and the move from format 3 (`hydra-ctl upgrade`).

The log: every write of the H-table appends one row per row it changes (publish, merge, reject, split, a redirect, a
re-key), the catalog reads an entry's rows (its own H's and those merged into it), and `check` names an H the log does
not explain. The move: the stored decision keys take their three-letter forms in every stored file, pictures go into the
media store, the log is seeded, the build runs again, all of it one history step recorded in `.hydra/upgraded.json`; a
second run changes nothing; any other command refuses a format-3 archive."""
import json

import pytest

from hydra.archive import layout, manifest, resources, upgrade, vcs, vcsread
from hydra.build import run as hbuild
from hydra.cli import check as check_cli, init as hinit
from hydra.records import entities
from hydra.review import verdicts as vd
from hydra.universe import build as ubuild, hid, layer, review, table

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
ANN, BO, CY = "per-000000000a", "per-000000000b", "per-000000000c"     # minted ids: the re-mint step leaves them


def make(path, records, name="a"):
    hinit.create(path, name=name, prefix=name, universe=True)
    (path / "collections" / f"{name}.json").write_text(json.dumps(records), encoding="utf-8")
    hbuild.build_archive(path)
    ubuild.build(path)
    return path


def body_of(root, title):
    return next(r["body"] for r in layer.read_parsed(root, "canon.jsonl") if r["title"] == title and not r.get("redirect"))


@pytest.fixture
def arch(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    return make(tmp_path / "a", [P(ANN, "Person", name="Ann Lee"), P(BO, "Person", name="Bo Grant"),
                                 P(CY, "Person", name="Cy Vale")])


def test_every_review_verb_logs_its_rows_and_the_catalog_reads_them(arch):
    ann, bo, cy = (body_of(arch, t) for t in ("Ann Lee", "Bo Grant", "Cy Vale"))
    review.publish(arch, [ann, bo], by="t")
    keep = review.merge(arch, ann, bo, by="t", source="test")
    gone = bo if keep == ann else ann
    ubuild.build(arch)
    moved = f"self/a:{BO if keep == ann else ANN}"
    left, new = review.split(arch, f"H-{keep}", [moved], by="t")
    review.reject(arch, f"H-{keep}", cy, by="t")
    got = [(e["verb"], hid.parse(e["h"])[2], e.get("other")) for e in table.log(arch)]
    assert set(got[:2]) == {("publish", ann, None), ("publish", bo, None)}
    assert ("merge", keep, gone) in got and ("redirect", gone, keep) in got
    assert got.index(("merge", keep, gone)) < got.index(("split", left, new))       # read back in the order written
    assert ("split", new, left) in got and ("reject", cy, keep) in got
    assert all(e["at"].endswith("Z") and "row" in e for e in table.log(arch))
    last = {hid.parse(e["h"])[2]: e["row"] for e in table.log(arch)}
    assert all(last[b] == table._written(b, r) for b, r in table.load(arch).items())
    assert table.unexplained(arch) == []
    ubuild.build(arch)
    cat = entities.catalog(arch)
    assert {e["verb"] for e in cat.changes(keep)} >= {"merge", "split", "reject"}
    assert any(hid.parse(e["h"])[2] == gone for e in cat.changes(keep))               # the H merged into it too


def test_a_hand_edit_of_the_h_table_is_reported(arch):
    ann = body_of(arch, "Ann Lee")
    review.publish(arch, [ann], by="t")
    p = arch / layout.CANON
    p.write_text(p.read_text(encoding="utf-8").replace('"by": "t"', '"by": "someone"'), encoding="utf-8")
    assert table.unexplained(arch) == [ann]
    assert [i["where"] for i in check_cli.run(arch) if i["code"] == "universe.unlogged"] == [f"H-{ann}"]


def test_seed_writes_one_row_per_unlogged_row_once(arch):
    ann = body_of(arch, "Ann Lee")
    review.publish(arch, [ann], by="t")
    (arch / layout.CHANGES).unlink()
    assert table.unexplained(arch) == [ann]
    assert table.seed(arch) == 1 and table.seed(arch) == 0
    assert [e["verb"] for e in table.log(arch)] == ["seeded"] and table.unexplained(arch) == []


def as_format3(root):
    """The archive as format 3 wrote it: long decision keys, a picture named by hand, no change log."""
    ann, bo = body_of(root, "Ann Lee"), body_of(root, "Bo Grant")
    review.publish(root, [ann, bo], by="t")
    (root / layout.CHANGES).unlink()
    vf = root / layout.VERDICTS
    vf.write_text(vf.read_text(encoding="utf-8")
                  + "merge-0123456789abcdef: {status: confirmed, basis: 89abcdef01234567}\n"
                  + "contra-merge-0123456789abcdef: rejected\n"
                  + "place-fedcba9876543210: rejected\n"
                  + "stub-Vale_Holdings: Company\n"
                  + f"date-a:{ANN}.birthDate: unknown\n"
                  + f"hide-{ann}.e1: rejected\n"
                  + f"sug-{ann}.wikidata-find: rejected\n"
                  + f"sug-{bo}.merge.merge-0123456789abcdef: rejected\n", encoding="utf-8")
    uv = root / layout.UNIVERSE_VERDICTS
    uv.parent.mkdir(parents=True, exist_ok=True)
    uv.write_text(f"arch-H-{ann}:\n  politician: 'yes'\n", encoding="utf-8")
    (root / layout.REVIEW_DIR / "links.json").write_text(json.dumps(
        {"tsk-1": {"applied": ["merge.merge-0123456789abcdef", f"{ann}|coref.ann"],
                   "asked": {f"{bo}|wikidata-find": "ask-1", f"{bo}|resolve.france": "ask-2"}}}, indent=1), encoding="utf-8")
    (root / layout.REVIEW_DIR / "suggest-dismissed.yaml").write_text(
        f"{ann}:\n  merge.merge-0123456789abcdef: {{kind: merge, key: merge-0123456789abcdef}}\n", encoding="utf-8")
    pic = root / layout.RESOURCES_DIR / "portraits" / "ann.png"
    pic.parent.mkdir(parents=True, exist_ok=True)
    pic.write_bytes(b"\x89PNG\r\n\x1a\nnot really")
    hints = root / layout.HINTS
    hints.write_text((hints.read_text(encoding="utf-8") if hints.is_file() else "")
                     + "\n# portrait: portraits/ann.png\n", encoding="utf-8")
    manifest.set_top(manifest.path(root), "format", 3)
    vcs.init(root)                                                           # a no-op when the fixture made it
    vcs.commit(root, "as format 3", kind="edits")
    return ann, bo


def test_a_format3_archive_is_refused_until_upgraded(arch):
    as_format3(arch)
    with pytest.raises(SystemExit, match="hydra-ctl upgrade"):
        resources.archive(arch, read_only=True)
    assert resources.archive(arch, older=True) == arch


def test_upgrade_3_to_4_previews_moves_records_and_runs_once(arch):
    ann, bo = as_format3(arch)
    before = (arch / layout.VERDICTS).read_text(encoding="utf-8")
    said = []
    assert upgrade.run(arch, confirm=False, say=said.append) == 0
    text = "\n".join(said)
    assert "decision keys:" in text and "media: 1 picture(s)" in text and "changes.jsonl" in text and "-> 4" in text
    assert (arch / layout.VERDICTS).read_text(encoding="utf-8") == before                      # the preview writes nothing
    said = []
    assert upgrade.run(arch, confirm=True, say=said.append) == 0
    assert resources.archive_format(arch) == 4
    keys = set(vd.load(arch)[0])
    assert {"mrg-0123456789abcdef", "cnt-mrg-0123456789abcdef", "plu-fedcba9876543210", "stb-Vale_Holdings",
            f"dat-a:{ANN}.birthDate", f"hdn-{ann}.e1", f"sug-{ann}.wkf", f"sug-{bo}.mrg.mrg-0123456789abcdef"} <= keys
    assert not any(k.startswith(("merge-", "contra-", "place-", "stub-", "date-", "hide-")) for k in keys)
    assert f"arc-H-{ann}" in (arch / layout.UNIVERSE_VERDICTS).read_text(encoding="utf-8")
    links = json.loads((arch / layout.REVIEW_DIR / "links.json").read_text(encoding="utf-8"))["tsk-1"]
    assert links["applied"] == ["mrg.mrg-0123456789abcdef", f"{ann}|crf.ann"]
    assert set(links["asked"]) == {f"{bo}|wkf", f"{bo}|rsv.france"}
    made = (arch / layout.REVIEW_DIR / "suggest-dismissed.yaml").read_text(encoding="utf-8")
    assert "mrg.mrg-0123456789abcdef: {kind: merge, key: mrg-0123456789abcdef}" in made
    assert not (arch / layout.RESOURCES_DIR / "portraits").exists()
    assert "portraits/ann.png" not in (arch / layout.HINTS).read_text(encoding="utf-8")
    assert [e["verb"] for e in table.log(arch)] == ["seeded", "seeded"]
    rec = upgrade.upgraded(arch)["4"]
    assert rec["media"]["moved"] == 1 and rec["logged"] == 2 and rec["keys"]["merge-0123456789abcdef"] == "mrg-0123456789abcdef"
    log = vcsread.log(arch)                                                  # the repository the upgrade made
    assert log[0]["subject"] == "Upgrade to format 4" and log[0]["trailers"]["Kind"] == "upgrade" and log[1]["subject"] == "as format 3"
    assert not vcsread.dirty(arch)
    assert entities.catalog(arch, build=False).pages                                           # built again
    said = []
    assert upgrade.run(arch, confirm=True, say=said.append) == 0
    assert said == [f"{arch} is already format 4; nothing to do"]


def test_upgrade_removes_the_old_history_store_and_its_key(arch):
    as_format3(arch)
    old = arch / layout.HISTORY_DIR / "snapshots"
    old.mkdir(parents=True)
    (old / "s.json").write_text("{}", encoding="utf-8")
    manifest.set_top(manifest.path(arch), "history", "off")
    vcs.commit(arch, "history key", kind="edits")
    said = []
    assert upgrade.run(arch, confirm=False, say=said.append) == 0
    text = " ".join(said)
    assert f"{layout.HISTORY_DIR}/ (the old snapshot store) is removed" in text and "the `history:` key" in text
    assert (old / "s.json").is_file()                                                          # the preview removes nothing
    assert upgrade.run(arch, confirm=True, say=lambda *_: None) == 0
    assert not (arch / layout.HISTORY_DIR).exists() and "history" not in manifest.read(arch)
    assert vcsread.is_repo(arch) and not [f for f in vcsread.dirty(arch)]
