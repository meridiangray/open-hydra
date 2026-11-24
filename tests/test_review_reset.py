"""Review's Reset forgets the answers the page recorded, and only those."""
import shutil

import pytest

from hydra.review import verdicts as vd
from hydra.wiki.pages import reviewqueue, reviewreset
from test_suggest import case, of, register  # noqa: F401  (the fixtures)
from test_suggest_decisions import pair


@pytest.fixture()
def arch(case, tmp_path):
    out = tmp_path / "c"
    shutil.copytree(case, out)
    return out


def test_reset_clears_review_answers_and_keeps_other_verdicts(arch):
    r, _ = pair(arch)
    reviewqueue.answer(arch, r["id"], "confirm")
    other = arch / ".hydra" / "review" / "verdicts.yaml"
    other.write_text(other.read_text(encoding="utf-8") + "geo-H-keepme: H-x\n", encoding="utf-8")
    assert r["id"] in reviewreset.keys(arch)
    n = reviewreset.reset(arch)
    assert n >= 1
    verdicts = vd.load(arch)[0]
    assert r["id"] not in verdicts and "geo-H-keepme" in verdicts
    assert reviewreset.keys(arch) == [] and reviewreset.reset(arch) == 0
