"""The machine's icon library (hydra/iconlib.py): names, normalising, searching, copying one icon into an archive.
No network: a tiny library is written by hand into a temporary config folder."""
import json

import pytest

from hydra.machine import iconlib
from hydra.wiki.look import icons, symbology

BLACK_SQUARE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><path d="M0 0h512v512H0z"/>'
                '<path fill="#fff" d="M10 10h20v20z"/></svg>')
TABLER = '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" class="icon"><path stroke="none" d="M0 0h24v24H0z" fill="none" /><path d="M5 12l-2 0"/></svg>'


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    base = tmp_path / "cfg" / "iconlib"
    (base / "tabler").mkdir(parents=True)
    (base / "game").mkdir()
    (base / "tabler" / "home.svg").write_text(TABLER, encoding="utf-8")
    (base / "game" / "spell-book.svg").write_text(iconlib.tidy(BLACK_SQUARE, "game"), encoding="utf-8")
    (base / "game" / "authors.json").write_text(json.dumps({"spell-book": "Delapouite"}), encoding="utf-8")
    (base / "VERSIONS.txt").write_text("test\n", encoding="utf-8")
    iconlib._cache.clear()
    icons._cache.clear()
    return base


def test_game_icon_is_normalised():
    out = iconlib.tidy(BLACK_SQUARE, "game")
    assert "M0 0h512v512H0z" not in out and "#fff" not in out
    assert 'fill="currentColor"' in out and 'width="24"' in out


def test_names_and_search(lib):
    assert iconlib.split("game:spell-book") == ("game", "spell-book")
    assert iconlib.split("spell-book") is None and iconlib.split("game:../x") is None
    assert iconlib.search("spell book") == ["game:spell-book"]
    assert iconlib.search("home") == ["tabler:home"]
    assert iconlib.author("game:spell-book") == "Delapouite" and iconlib.author("tabler:home") == ""
    assert iconlib.search("") == []


def test_prefixed_names_draw_inline_and_missing_ones_do_not(lib, tmp_path):
    root = tmp_path / "arch"
    root.mkdir()
    assert "<svg" in icons.svg(root, "game:spell-book", 18) and 'width="18"' in icons.svg(root, "game:spell-book", 18)
    assert 'class="ico"' in icons.svg(root, "game:spell-book", 18)
    assert icons.svg(root, "game:nothing") == "" and icons.svg(root, "bad:home") == ""


def test_import_copies_one_icon_with_its_credit(lib, tmp_path):
    root = tmp_path / "arch"
    root.mkdir()
    assert iconlib.import_to(root, "game:spell-book") == "game-spell-book"
    f = root / ".hydra" / "resources" / "icons" / "game-spell-book.svg"
    assert f.read_text(encoding="utf-8").startswith("<!-- game-icons.net, by Delapouite, CC BY 3.0 -->")
    assert (f.parent / "LICENSE-game-icons.txt").is_file()
    assert iconlib.import_to(root, "tabler:home") == "tabler-home"
    assert "M0 0h24v24H0z" not in (f.parent / "tabler-home.svg").read_text(encoding="utf-8")
    assert "<svg" in icons.svg(root, "tabler-home") and "<svg" in icons.svg(root, "game-spell-book")
    with pytest.raises(ValueError):
        iconlib.import_to(root, "game:nope")


def test_symbology_adopts_a_library_name(lib, tmp_path):
    root = tmp_path / "arch"
    root.mkdir()
    assert symbology._adopt(root, "game:spell-book") == "game-spell-book"
    assert symbology._adopt(root, "crown") == "crown"
    assert [x["name"] for x in symbology.search("spell")] == ["game:spell-book"]


def test_defaults_exist_in_the_shipped_set():
    from hydra.archive import resources
    d = resources.TEMPLATE / ".hydra" / "resources" / "icons"
    for t in [*icons.SCHEMA_ICON.values(), icons.EMBLEM, "plus", "arrow-up", "arrow-down", "eye-off", "cursor-text", "forms", "photo-plus"]:
        assert (d / f"{t}.svg").is_file(), t
