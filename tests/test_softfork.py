"""softfork.py: what Hydra adds to FollowTheMoney, read from the extension files (owner, 2026-11-19: track the soft fork)."""
from hydra.schema import softfork


def test_the_soft_fork_lists_hydras_own_types_and_the_properties_it_adds_to_ftm_types():
    a = softfork.added()
    types = {t["type"] for t in a["types"]}
    assert {"Place", "Feature", "GeoLink"} <= types                       # Hydra's own types
    assert "Person" not in types                                           # an FtM type is never listed as Hydra's
    added = {(p["type"], p["prop"]) for p in a["properties"]}
    assert ("Event", "amount") in added and ("Representation", "capacity") in added
    assert all(p["file"].startswith("extensions/") for p in a["properties"])
    assert not any(p["type"] == "Place" and p["prop"] == "parent" and p["wikidata"] for p in a["properties"])  # no borrowed code
    assert "| Event | `amount` |" in softfork.table()
