"""A package's `shelves`: validated against the one table of Bazaar shelves, carried into the index row, and what puts a
package on a Bazaar row (several allowed; the tag rules only for a package that names none)."""
from pathlib import Path

import yaml

from hydra.machine import packages as P
from hydra.wiki.look import bazaar

REG = Path(__file__).resolve().parents[1] / "src" / "hydra" / "registry"
BASE = {"name": "a/b", "version": "1", "licence": ["MIT"], "provides": {"themes": ["t.yaml"]}}


def bad(**extra):
    return [p for p in P.problems({**BASE, **extra}) if p.startswith("shelves")]


def test_shelves_validation():
    assert not bad(shelves=["insignia", "symbology"])
    assert bad(shelves=[]) and bad(shelves="insignia") and bad(shelves=["military"])
    assert bad(shelves=["insignia", "insignia"]) and bad(shelves=[["insignia"]])


def test_lane_labels_are_the_shelf_table():
    assert bazaar.LANE_LABEL is P.SHELF_LABEL and P.SHELF_LABEL["insignia"] == "Insignia"


def test_lanes_follow_shelves_then_tags():
    assert bazaar.lanes("symbology", ["military"], ["insignia", "symbology"]) == ["insignia", "symbology"]
    assert bazaar.lanes("symbology", ["insignia"]) == ["insignia"]
    assert bazaar.lanes("symbology", ["icons"]) == ["icons"]
    assert bazaar.lanes("theme", []) == ["theme"]
    assert bazaar.lanes("symbology", ["x"], ["nonsense"]) == ["symbology"]


def test_every_registry_package_names_its_shelves():
    rows = yaml.safe_load((REG / "index.yaml").read_text(encoding="utf-8"))["packages"]
    for r in rows:
        doc, text, _ = P.read_zip((REG / r["path"]).read_bytes())
        assert doc["shelves"] == r["shelves"] and P.manifest_sha(text) == r["sha256"], r["name"]
    saudi = next(r for r in rows if r["name"] == "hydra/military-insignia-saudi-arabia")
    assert saudi["shelves"] == ["insignia", "symbology"]
