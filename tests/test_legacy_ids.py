"""GeoLink ids take the code `geo` (they took `sit`): the mint table, the derived id, and the upgrade step that
re-keys an archive's stored `sit-` ids (archive/upgrade.py)."""
import json

import pytest
import yaml

from _template import copy_template  # noqa: E402
from hydra import cli  # noqa: E402
from hydra.api import mint  # noqa: E402
from hydra.archive import layout, resources, upgrade, writelock  # noqa: E402
from hydra.archive.history import store as history  # noqa: E402
from hydra.build import run as build  # noqa: E402
from hydra.review import ids  # noqa: E402

OLD, TWIN = "sit-cccccccccc", "sit-dddddddddd"
PER, PLA, GONE = "per-aaaaaaaaaa", "pla-bbbbbbbbbb", "per-zzzzzzzzzz"


def test_a_geolink_is_minted_geo_and_an_old_sit_id_still_reads_as_minted():
    assert mint.code_for("GeoLink") == "geo" and mint.mint_id("GeoLink").startswith("geo-")
    assert "sit" not in mint.CODES.values() and set(mint.LEGACY.values()) <= set(mint.CODES.values())
    assert mint.is_minted(OLD) and mint.is_minted("draft:" + OLD)
    assert mint.renamed(OLD) == "geo-cccccccccc" and mint.renamed("draft:" + OLD) == "draft:geo-cccccccccc"
    for other in ("geo-cccccccccc", PER, "sit-1", "p37-t1", "draft:posit-cccccccccc"):
        assert mint.renamed(other) is None


def _geo(source=None):
    link = lambda i, ent: {"id": i, "schema": "GeoLink", "properties": {"entity": [ent], "location": [PLA], "role": ["birth"]}}
    return [{"id": PLA, "schema": "Place", "properties": {"name": ["Galveston"]}},
            link(OLD, GONE),                                            # an entity no record has: an unresolved row
            link(TWIN, PER), link("geo-dddddddddd", PER)]               # the same link written again after the rename


@pytest.fixture
def archive(tmp_path):
    root = copy_template(tmp_path / "a")
    cols = root / layout.COLLECTIONS_DIR
    (cols / "people.json").write_text(json.dumps([{"id": PER, "schema": "Person", "properties": {"name": ["Ann Lee"]}}]),
                                      encoding="utf-8")
    (cols / "geo.json").write_text(json.dumps(_geo(), indent=1), encoding="utf-8")
    rep = build.build_archive(root)
    tag = rep["prefixes"]["geo"]
    row = next(r for r in resources.review_rows(root).values()
               if r.get("rel") == "references" and r.get("record") == f"{tag}:{OLD}")
    (root / layout.VERDICTS).write_text(f"# decisions\n{row['id']}: {tag}:{PER}\ncap-{tag}:{OLD}: Ann's birthplace\n",
                                        encoding="utf-8")
    cite = root / layout.SOURCES_DIR / "citations.jsonl"
    cite.parent.mkdir(parents=True, exist_ok=True)
    cite.write_text(json.dumps({"record": f"{tag}:{OLD}", "source": "doc-x", "quote": "posit-cccccccccc stays"}) + "\n",
                    encoding="utf-8")
    return root, tag, row


def test_the_upgrade_previews_then_rekeys_records_references_decisions_and_citations(archive, capsys):
    root, tag, row = archive
    before = (root / "collections" / "geo.json").read_bytes()
    assert upgrade.run(root, False) == 0
    said = capsys.readouterr().out
    assert "'sit-' -> 'geo-'" in said and "2 record(s)" in said and "1 also written under the new id" in said
    assert (root / "collections" / "geo.json").read_bytes() == before                 # a preview changes nothing
    steps = len(history.log(root)) if history.head(root)[1] else 0

    assert upgrade.run(root, True) == 0
    recs = json.loads((root / "collections" / "geo.json").read_text(encoding="utf-8"))
    assert [r["id"] for r in recs] == [PLA, "geo-cccccccccc", "geo-dddddddddd"]          # the twin's old copy went
    doc = yaml.safe_load((root / layout.VERDICTS).read_text(encoding="utf-8"))
    new_key = ids.reference_key(f"{tag}:geo-cccccccccc", row["prop"], row["value"])
    assert doc == {new_key: f"{tag}:{PER}", f"cap-{tag}:geo-cccccccccc": "Ann's birthplace"}
    assert (root / layout.VERDICTS).read_text(encoding="utf-8").startswith("# decisions\n")   # comments stay
    cite = json.loads((root / layout.SOURCES_DIR / "citations.jsonl").read_text(encoding="utf-8"))
    assert cite["record"] == f"{tag}:geo-cccccccccc" and cite["quote"] == "posit-cccccccccc stays"
    assert len(history.log(root)) == steps + 1

    build.build_archive(root)
    rows = resources.review_rows(root)
    assert new_key in rows and rows[new_key]["record"] == f"{tag}:geo-cccccccccc"      # the decision finds its row
    assert not upgrade.legacy_ids(root) and upgrade.in_format_steps(root) == []       # once: a second run has nothing
    assert upgrade.run(root, True) == 0 and "nothing to do" in capsys.readouterr().out


def test_the_cli_upgrade_rekeys_under_its_own_lock(archive):
    root, _, _ = archive
    assert cli.main(["upgrade", str(root), "--confirm"]) == 0
    assert not upgrade.legacy_ids(root)


def test_the_upgrade_refuses_while_another_writer_holds_the_archive(archive):
    root, _, _ = archive
    lock = writelock.path(root)
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"holder": "wiki", "pid": 1, "since": "2026-11-25T10:00:00Z", "host": "nt:elsewhere",
                                "token": "t", "beat": 1.0}), encoding="utf-8")       # just touched: a live writer
    before = (root / "collections" / "geo.json").read_bytes()
    with pytest.raises(writelock.Busy):
        upgrade.run(root, True, say=lambda *_: None)
    assert (root / "collections" / "geo.json").read_bytes() == before
    assert upgrade.legacy_ids(root)
