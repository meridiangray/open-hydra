"""The action button's quick changes (wiki/entityact.py): an entity renamed on its own records, the old name kept."""
import pytest

from hydra.archive import collections_io
from hydra.wiki import site
from hydra.wiki.pages import entityact
from tests.test_wiki import dynasty  # noqa: F401


def test_rename_puts_the_new_name_first_and_keeps_the_old_as_an_alias(tmp_path):
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    body = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    out = entityact.act(root, w, {"op": "rename", "body": body, "name": "  Old  King Testa "})
    assert out["said"] == "Old King → Old King Testa"
    w2 = site.Wiki(root)
    page = next(p for p in w2.pages.values() if p["title"] == "Old King Testa")
    recs = [r for n in collections_io.names(root) for r in collections_io.read(collections_io.path(root, n))[0] or []
            if "Old King Testa" in ((r.get("properties") or {}).get("name") or [])]
    assert recs and all("Old King" in r["properties"]["alias"] for r in recs)
    assert page["schema"] == "Person"


def test_rename_moves_a_pinned_title_to_the_new_name(tmp_path):
    """A title pinned in review (`cap-<body>`) wins over the records' names; the rename must move it, or the page
    keeps the old name as its header."""
    from hydra.universe import layer
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    body = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    layer.set_pin(root, f"cap-{body}", "Old King")
    entityact.act(root, w, {"op": "rename", "body": body, "name": "Old King Testa"})
    assert site.Wiki(root).pages[body]["title"] == "Old King Testa"


def test_rename_refuses_what_it_cannot_do(tmp_path):
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    body = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    with pytest.raises(entityact.Refused):
        entityact.act(root, w, {"op": "rename", "body": "nope", "name": "x"})
    with pytest.raises(entityact.Refused):
        entityact.act(root, w, {"op": "rename", "body": body, "name": "  "})
    assert entityact.act(root, w, {"op": "rename", "body": body, "name": "Old King"})["said"] == "No change."


def test_a_kept_geo_build_still_takes_the_new_names(tmp_path):
    """A rename skips recomputing places (keep_geo) but the names stored beside them follow it."""
    import json
    from hydra.archive import layout
    from hydra.geo import located
    d = tmp_path / layout.GEO_PARSED
    d.mkdir(parents=True)
    (d / "located.jsonl").write_text(json.dumps({"body": "b1", "title": "Old", "geolinks": [{"location": "p1", "title": "Place"}],
                                                 "reach": [{"other": "b2", "title": "Kin Old"}]}) + "\n", encoding="utf-8")
    (d / "features.geojson").write_text(json.dumps({"features": [{"properties": {"body": "b1", "title": "Old"}}]}), encoding="utf-8")
    (d / "findings.json").write_text(json.dumps([{"body": "b2", "title": "Kin Old"}]), encoding="utf-8")
    located.retitle(tmp_path, {"b1": "New", "b2": "Kin New"})
    row = json.loads((d / "located.jsonl").read_text(encoding="utf-8"))
    assert row["title"] == "New" and row["geolinks"][0]["title"] == "Place" and row["reach"][0]["title"] == "Kin New"
    assert json.loads((d / "features.geojson").read_text(encoding="utf-8"))["features"][0]["properties"]["title"] == "New"
    assert json.loads((d / "findings.json").read_text(encoding="utf-8"))[0]["title"] == "Kin New"


# ---- prop: one value added to the entity's own record, with a kept source

@pytest.fixture
def lab(built):
    from tests.test_labnew import _make
    from hydra_mcp import core
    return core.open_archive(str(built("u1prop", _make, "ne")))


def _ann(lab):
    from hydra.enrich import labels
    w = site.Wiki(lab)
    body = next(b for b, p in w.pages.items() if p["title"] == "Ann Lee")
    src = next(s["id"] for s in labels.sources_of(lab, list(labels._pages(lab).values())) if s["title"] == "A note")
    return w, body, src


def test_prop_adds_the_value_with_the_source_and_the_wikidata_code(lab):
    w, body, src = _ann(lab)
    out = entityact.act(lab, w, {"op": "prop", "body": body, "prop": "birthDate", "value": "1950-03-04", "source": src})
    assert "1950-03-04" in out["said"]
    recs = [r for n in collections_io.names(lab) for r in collections_io.read(collections_io.path(lab, n))[0] or []
            if (r.get("properties") or {}).get("birthDate")]
    assert recs and src in recs[0]["properties"]["sources"] and recs[0]["_meta"]["wd"]["birthDate"] == "P569"


def test_prop_refuses_without_a_source_a_bad_prop_or_a_bad_value(lab):
    w, body, src = _ann(lab)
    with pytest.raises(entityact.Refused, match="needs a source"):
        entityact.act(lab, w, {"op": "prop", "body": body, "prop": "birthDate", "value": "1950"})
    with pytest.raises(entityact.Refused):
        entityact.act(lab, w, {"op": "prop", "body": body, "prop": "nope", "value": "1", "source": src})
    with pytest.raises(entityact.Refused):
        entityact.act(lab, w, {"op": "prop", "body": body, "prop": "birthDate", "value": "next tuesday", "source": src})
