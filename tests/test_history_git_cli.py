"""hydra-ctl history: read-only over git (log, diff); the store's writing subcommands are gone."""
import json

import pytest

from hydra.archive import vcs
from hydra.cli import main as cli


@pytest.fixture
def arch(tmp_path):
    root = tmp_path / "case"
    assert cli(["init", str(root), "--name", "case", "--prefix", "c"]) == 0
    vcs.init(root)
    (root / "collections").mkdir(exist_ok=True)
    (root / "collections" / "a.json").write_text(json.dumps(
        [{"id": "c:p1", "schema": "Person", "properties": {"name": ["Ann Lee"]}}]), encoding="utf-8")
    vcs.commit(root, "Add Ann", kind="save", author="you")
    return root


def test_log_and_diff_read_git(arch, capsys):
    assert cli(["history", str(arch), "log"]) == 0
    out = capsys.readouterr().out
    assert "Add Ann" in out and "first commit" in out and "(save)" in out
    assert cli(["history", str(arch), "diff"]) == 0
    assert "Add Ann" in capsys.readouterr().out
    assert cli(["history", str(arch), "--format", "json", "log", "-n", "1"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["subject"] == "Add Ann"


@pytest.mark.parametrize("verb", ["restore", "merge", "fetch", "squash", "relabel", "gc", "save", "snapshot"])
def test_writing_subcommands_are_gone(arch, verb):
    with pytest.raises(SystemExit):
        cli(["history", str(arch), verb])
