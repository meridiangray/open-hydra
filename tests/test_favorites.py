import json

import pytest

from hydra.wiki.pages import favorites

KNOWN = {"a", "b", "c", "d"}


def test_add_order_remove(tmp_path):
    assert favorites.listing(tmp_path, KNOWN) == []
    favorites.add(tmp_path, KNOWN, "a")
    favorites.add(tmp_path, KNOWN, "b")
    assert favorites.add(tmp_path, KNOWN, "c", before="a") == ["c", "a", "b"]
    assert favorites.add(tmp_path, KNOWN, "b", before="c") == ["b", "c", "a"]      # an id already in moves
    assert favorites.add(tmp_path, KNOWN, "b") == ["c", "a", "b"]
    assert favorites.remove(tmp_path, KNOWN, "a") == ["c", "b"]
    assert favorites.listing(tmp_path, KNOWN) == ["c", "b"]


def test_unknown_ids_dropped_and_refused(tmp_path):
    favorites.add(tmp_path, KNOWN, "a")
    favorites.add(tmp_path, KNOWN, "b")
    assert favorites.listing(tmp_path, {"b"}) == ["b"]                              # "a" no longer resolves
    with pytest.raises(ValueError):
        favorites.add(tmp_path, KNOWN, "zzz")
    assert favorites.add(tmp_path, {"b", "c"}, "c") == ["b", "c"]                   # and is gone from the file for good


def test_act_and_broken_file(tmp_path):
    assert favorites.act(tmp_path, KNOWN, {"op": "add", "id": "d"}) == ["d"]
    assert favorites.act(tmp_path, KNOWN, {"op": "remove", "id": "d"}) == []
    for bad in ({"op": "add"}, {"op": "x", "id": "a"}, {"op": "add", "id": 3}):
        with pytest.raises(ValueError):
            favorites.act(tmp_path, KNOWN, bad)
    (tmp_path / ".hydra" / "ui" / "favorites.json").write_text("{not json", encoding="utf-8")
    assert favorites.listing(tmp_path, KNOWN) == []
    (tmp_path / ".hydra" / "ui" / "favorites.json").write_text(json.dumps({"ids": ["a", "a", 5, "b"]}), encoding="utf-8")
    assert favorites.listing(tmp_path, KNOWN) == ["a", "b"]
