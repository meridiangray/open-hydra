"""The rarity scale and its authored layer (hydra/rarity/layer.py)."""
import pytest

from hydra.archive import layout
from hydra.rarity import layer


def test_the_scale_has_six_named_coloured_levels():
    assert [layer.name(n) for n in layer.LEVELS] == ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythic"]
    assert [layer.colour(n) for n in layer.LEVELS] == ["grey", "green", "blue", "purple", "gold", "orange"]
    assert layer.name(layer.HIGH) == "Legendary"


def test_a_missing_layer_is_empty_and_a_value_round_trips(tmp_path):
    assert layer.read(tmp_path) == {} and layer.get(tmp_path, "x") is None
    key = "H-d4-7k2m9q4xbz3t"
    assert layer.put(tmp_path, key, 5, "agent", run="r1", reason="Buys 5% of the company.", pages=[14, 12, 12]) == "set"
    assert layer.get(tmp_path, key) == {"level": 5, "by": "agent", "run": "r1", "reason": "Buys 5% of the company.",
                                        "pages": [12, 14]}
    assert (tmp_path / layout.RARITY).is_file()


def test_a_person_wins_over_an_agent_and_an_agent_never_replaces_a_person(tmp_path):
    layer.put(tmp_path, "t-a", 2, "agent", "r1", "first")
    assert layer.put(tmp_path, "t-a", 4, "person", reason="mine") == "set"
    assert layer.put(tmp_path, "t-a", 6, "agent", "r2", "again") == "kept"
    assert layer.get(tmp_path, "t-a")["level"] == 4 and layer.get(tmp_path, "t-a")["by"] == "person"
    assert layer.put(tmp_path, "t-a", 1, "person", reason="Nothing special.") == "set"


def test_a_bad_level_or_author_is_refused_and_a_wiki_note_is_kept_only_when_given(tmp_path):
    for level in (0, 7, "3", True):
        with pytest.raises(ValueError):
            layer.put(tmp_path, "t-a", level, "agent", reason="r")
    with pytest.raises(ValueError):
        layer.put(tmp_path, "t-a", 3, "robot", reason="r")
    layer.set_many(tmp_path, {"t-a": {"level": 3, "reason": "r", "wiki": "agrees"}, "t-b": {"level": 2, "reason": "s"}}, "agent", "r1")
    doc = layer.read(tmp_path)
    assert doc["t-a"]["wiki"] == "agrees" and "wiki" not in doc["t-b"]


def test_a_level_without_a_reason_is_refused_for_everyone_naming_the_key(tmp_path):
    for by in layer.BY:
        for reason in ("", "  ", None):
            with pytest.raises(ValueError, match="rarity of t-a: a level needs a reason"):
                layer.put(tmp_path, "t-a", 3, by, reason=reason)
    with pytest.raises(ValueError, match="t-b"):
        layer.set_many(tmp_path, {"t-a": {"level": 3, "reason": "r"}, "t-b": {"level": 6}}, "person")
    assert layer.read(tmp_path) == {}                                                 # nothing written when one is refused
    assert layer.put(tmp_path, "t-a", 6, "person", reason="Mine.") == "set"          # a person's high level needs a reason, not scale words


def test_drop_removes_the_named_entries_in_one_write(tmp_path):
    layer.set_many(tmp_path, {"a": {"level": 2, "reason": "x"}, "b": {"level": 3, "reason": "y"}}, "agent")
    layer.put(tmp_path, "c", 4, "person", reason="z")
    assert layer.drop(tmp_path, ["a", "c", "gone"]) == 2
    assert set(layer.read(tmp_path)) == {"b"} and layer.drop(tmp_path, []) == 0
