"""Reader settings kept by the server (uiprefs.py): scope split, refusal, the files, and that a pack leaves them out."""
import json

import pytest

from hydra.wiki.pages import uiprefs


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    root = tmp_path / "arch"
    root.mkdir()
    return tmp_path, root


def test_scopes_are_declared_once():
    assert uiprefs.scope("hydra-sym-view") == "archive" and uiprefs.scope("hydra-map-base") == "archive"
    assert uiprefs.scope("hydra-minirail") == "machine" and uiprefs.scope("hydra-rail:lenses") == "machine"
    assert uiprefs.scope("hydra-theme") == "machine" and uiprefs.scope("hydra-side-shut") == "machine"
    assert uiprefs.scope("hydra-nothing") is None and uiprefs.scope("") is None and uiprefs.scope(3) is None


def test_update_splits_by_scope_and_survives_a_fresh_read(env):
    tmp, root = env
    got = uiprefs.update(root, {"set": {"hydra-sym-view": "list", "hydra-rail": "thin", "hydra-unknown": "x"}})
    assert got == {"hydra-sym-view": "list", "hydra-rail": "thin"}
    assert json.loads((root / ".hydra" / "ui" / "settings.json").read_text(encoding="utf-8")) == {"hydra-sym-view": "list"}
    assert json.loads((tmp / "cfg" / "ui.json").read_text(encoding="utf-8")) == {"hydra-rail": "thin"}
    other = tmp / "other"
    other.mkdir()
    assert uiprefs.load(other) == {"hydra-rail": "thin"}               # machine-wide choices follow the reader; views stay with the archive
    assert uiprefs.update(root, {"remove": ["hydra-rail"]}) == {"hydra-sym-view": "list"}


def test_bad_requests_are_refused(env):
    _, root = env
    for bad in ([], {"set": []}, {"set": {"hydra-rail": 3}}, {"remove": "x"}, {"set": {"hydra-hits-h": "9" * 70000}}):
        with pytest.raises(ValueError):
            uiprefs.update(root, bad)


def test_a_broken_file_reads_as_empty(env):
    _, root = env
    (root / ".hydra" / "ui").mkdir(parents=True)
    (root / ".hydra" / "ui" / "settings.json").write_text("{nope", encoding="utf-8")
    assert uiprefs.load(root) == {}


def test_history_leaves_the_ui_folder_out(env):
    from hydra.archive.history import store as history
    _, root = env
    (root / "hydra.yaml").write_text("name: x\n", encoding="utf-8")
    uiprefs.update(root, {"set": {"hydra-list": "favs"}})
    assert not any(r.startswith(".hydra/ui/") for r in history.tracked(root))
