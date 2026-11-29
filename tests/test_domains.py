"""Domains presets (hydra/domains.py) and what the views' column offers of them (wiki/viewside.py)."""
import pytest

from hydra.shape import domains
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.views import viewside

from test_wiki import dynasty


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "config"))
    return dynasty(tmp_path)


def put(root, text):
    f = root / domains.OWN
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def test_shipped_presets_load_and_an_archive_file_overrides_by_id(root):
    got = domains.presets(root)
    assert {"royal-family", "government", "business", "places"} <= set(got)
    assert got["government"]["types"][0] == "PublicBody" and got["security"]["match"] == "any"
    put(root, "government:\n  label: Ministries\n  types: [PublicBody]\nmine:\n  label: Mine\n  links: [Family]\n")
    got = domains.presets(root)
    assert got["government"]["label"] == "Ministries" and got["government"]["links"] == []
    assert got["mine"]["links"] == ["Family"] and "business" in got        # shipped ids not named stay


def test_a_broken_file_is_a_clear_error(root):
    put(root, "oops:\n  label: Nothing\n")
    with pytest.raises(domains.DomainError, match=r"domains.yaml: oops: lists nothing"):
        domains.presets(root)
    put(root, "oops:\n  types: [Person]\n  archetypes: [x]\n  match: any\n")
    with pytest.raises(domains.DomainError, match="match: any cannot combine"):
        domains.presets(root)
    put(root, "oops: [1\n")
    with pytest.raises(domains.DomainError, match="not valid YAML"):
        domains.presets(root)


def test_a_preset_keeps_by_schema_and_archetype():
    p = {"types": ["Person"], "archetypes": ["f"], "match": "all"}
    assert domains.keeps(p, ("Person", "Thing"), ["f"]) and not domains.keeps(p, ("Person",), [])
    assert not domains.keeps(p, ("Company",), ["f"])
    assert domains.keeps({**p, "types": [], "match": "any"}, ("Company",), ["f"])


def test_the_column_lists_only_presets_that_keep_an_entry(root):
    w, L = site.Wiki(root), Links(static=False)
    ids = {d["id"]: d for d in viewside.data(w, L, sorted(w.listed), "radial")["domains"]}
    assert "government" in ids and ids["government"]["n"] >= 3 and "Person" in ids["government"]["t"]
    assert ids["government"]["links"] and ids["government"]["i"] == "landmark"
    assert "places" not in ids and "documents" not in ids          # the dynasty holds no place and no document
    put(root, "people:\n  label: People\n  types: [Person]\nnone:\n  label: None\n  types: [Airplane]\n")
    got = {d["id"] for d in viewside.data(site.Wiki(root), L, sorted(w.listed), "radial")["domains"]}
    assert {"people", "government"} <= got and "none" not in got
