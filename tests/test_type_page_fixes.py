"""Three small fixes from the type-pages findings: the palace accent, road and pipeline no longer measure every
Company, and an owner with a start and no end is not "current"."""
from types import SimpleNamespace

import pytest

from hydra.shape import archetypes as A
from hydra.wiki.views import deals

from test_archetypes_themes import page


@pytest.fixture
def defs(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    (tmp_path / "arch" / ".hydra" / "rules").mkdir(parents=True)
    return tmp_path / "arch"


def shipped(root, *ids):
    d = A.definitions(root)
    return {k: d[k] for k in ids}


def test_palace_fits_a_chateau_with_its_accent(defs):
    pages = {"a": page("a", "RealEstate", "Château Louis XIV"), "b": page("b", "RealEstate", "Chateau Serene"),
             "c": page("c", "RealEstate", "A bungalow")}
    got = A.measure(defs, pages, shipped(defs, "palace"))
    assert got["a"]["palace"]["score"] > 0 and got["b"]["palace"]["score"] > 0
    assert "c" not in got or "palace" not in got["c"]


def test_road_and_pipeline_do_not_measure_a_company(defs):
    pages = {"co": page("co", "Company", "Saks Fifth Avenue", props=[("country", "us")]),
             "re": page("re", "RealEstate", "Trans-Arabian Pipeline", props=[("country", "sa")])}
    got = A.measure(defs, pages, shipped(defs, "road", "pipeline"))
    assert "co" not in got
    assert got["re"]["pipeline"]["score"] > 0


VOCAB = {"status": {"applies_to": ["Ownership.status"], "values": {"current": {"label": "Current"}, "former": {"ended": True}}}}
W = SimpleNamespace(vocab=VOCAB)


def own(**kw):
    return {"edge": "Ownership", **kw}


def test_a_start_with_no_end_is_not_current():
    r = own(startDate="1805")
    assert deals._former(W, r) is False and deals._current(W, r) is False
    assert deals.when(r) == "since 1805"


def test_current_needs_no_start_or_a_current_status():
    assert deals._current(W, own()) is True                                      # undated: nothing says it ended
    assert deals._current(W, own(startDate="1805", status="current")) is True    # a source says so
    assert deals._current(W, own(startDate="1805", endDate="1900")) is False
    assert deals._current(W, own(status="former")) is False
