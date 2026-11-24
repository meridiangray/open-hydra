"""The Labels New entity panel's server half (wiki/labnew.py): the types it serves, and create(): a record with a source, a graduated
stub without one, Background in scope.yaml. Writes go to a throwaway archive built here."""
import json
from types import SimpleNamespace

import pytest
import yaml

from hydra.enrich import labels
from hydra.archive import layout
from hydra.cli import init as hinit
from hydra.universe import build as ubuild
from hydra.wiki.labels import labnew
from hydra_mcp import core

P = lambda s, **p: {"schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
TEXT = "Vale Holdings is a company. Ann Lee sits on its board with Gretchen Schwartz."


def _make(root):
    hinit.create(root, name="newent", prefix="ne", universe=True)
    root = core.open_archive(str(root))
    got = core.ingest(root, [P("Company", name="Vale Holdings"), P("Person", name="Ann Lee"),
                             P("Membership", member="Gretchen Schwartz", organization="Vale Holdings", role="member")],
                      {"text": TEXT, "title": "A note"}, "base")
    assert got["saved"], got
    ubuild.build(root)
    return root


@pytest.fixture
def arch(built):
    return core.open_archive(str(built("labnew", _make, "ne")))


def source(root):
    return next(s["id"] for s in labels.sources_of(root, list(labels._pages(root).values())) if s["title"] == "A note")


def page(root, title):
    return next(p for p in labels._pages(root).values() if p["title"] == title)


def scope(root):
    f = root / layout.SCOPE
    return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.is_file() else {}


def test_types_serves_the_types_the_common_ten_and_the_kept_sources(arch):
    got = labnew.types(SimpleNamespace(root=arch))
    by = {t["name"]: t for t in got["types"]}
    assert got["common"] == ["Person", "Organization", "Company", "PublicBody", "Position", "RealEstate", "Address", "Vessel", "Airplane", "Event"]
    assert by["Person"]["start"] == ["nationality", "birthDate"] and "registrationNumber" not in by["RealEstate"]["start"]
    assert any(r[1] == "Membership" for r in by["Person"]["links"]) and "Organization" in got["ranges"]
    assert "Person" in got["ranges"]["LegalEntity"] and got["icons"]["user"].startswith("<svg")
    assert [s["title"] for s in got["sources"]] == ["A note"]
    json.dumps(got)


def test_with_a_source_it_is_a_record_citing_it_and_its_links_are_records(arch):
    out = labnew.create(arch, {"name": "Zed Lane", "schema": "Person", "props": {"nationality": ["sa"], "birthDate": ["1970"]},
                               "links": [{"edge": "Membership", "side": "s", "other": page(arch, "Vale Holdings")["h"]}],
                               "source": source(arch), "shown": "wiki"})
    assert out["title"] == "Zed Lane" and out["h"].startswith("H-") and out["body"] in labels._pages(arch)
    recs = labels._records(arch)
    _f, rec = recs["person-zed-lane"]
    assert rec["properties"]["name"] == ["Zed Lane"] and rec["properties"]["nationality"] == ["sa"]
    assert rec["properties"]["sources"] == [source(arch)] and rec["_meta"]["wd"]["birthDate"] == "P569"
    (_f, m), = [v for v in recs.values() if v[1]["schema"] == "Membership" and v[1]["properties"]["member"] == ["person-zed-lane"]]
    assert m["properties"]["organization"] and m["_meta"]["wd"]["organization"] == "P463"


def test_a_refused_record_says_why(arch):
    with pytest.raises(labels.LabelError):
        labnew.create(arch, {"name": "Bad Date", "schema": "Person", "props": {"birthDate": ["next tuesday"]}, "source": source(arch)})
    with pytest.raises(labels.LabelError, match="not a type"):
        labnew.create(arch, {"name": "X", "schema": "Document", "source": source(arch)})
    with pytest.raises(labels.LabelError, match="name"):
        labnew.create(arch, {"name": "  ", "schema": "Person"})
    with pytest.raises(labels.LabelError, match="not kept"):
        labnew.create(arch, {"name": "Y", "schema": "Person", "source": "no-such-source"})


def test_with_no_source_it_is_a_decision_not_a_fact(arch):
    with pytest.raises(labels.LabelError, match="Properties need a source"):
        labnew.create(arch, {"name": "Gretchen Schwartz", "schema": "Person", "props": {"nationality": ["sa"]}})
    with pytest.raises(labels.LabelError, match="Links need a source"):
        labnew.create(arch, {"name": "Gretchen Schwartz", "schema": "Person",
                             "links": [{"edge": "Membership", "other": page(arch, "Vale Holdings")["h"]}]})
    # owner (2026-11-19): an entity may be made without a source: its name and type only, citing nothing, so it
    # stands under Zero Citations on the Sources page until a source is given
    out = labnew.create(arch, {"name": "Nobody Named", "schema": "Person", "shown": "bg"})
    assert out["title"] == "Nobody Named" and out["body"]
    p = page(arch, "Nobody Named")
    assert p and p["schema"] == "Person"
    assert out["body"] in " ".join(scope(arch)["exclude"])                          # Background works without a source too
    recs = [r for f in (arch / layout.COLLECTIONS_DIR).glob("labelling-*.json")
            for r in __import__("json").loads(f.read_text(encoding="utf-8")) if r["properties"].get("name") == ["Nobody Named"]]
    assert len(recs) == 1 and not recs[0]["properties"].get("sources")


def test_background_goes_to_scope_exclude_and_on_the_wiki_to_include_only_with_seeds(arch):
    out = labnew.create(arch, {"name": "Quiet Villa", "schema": "RealEstate", "source": source(arch), "shown": "bg"})
    assert out["body"] in " ".join(scope(arch)["exclude"])
    out2 = labnew.create(arch, {"name": "Loud Villa", "schema": "RealEstate", "source": source(arch), "shown": "wiki"})
    assert not scope(arch).get("include")                                              # no seeds: everything is on the wiki already
    f = arch / layout.SCOPE
    f.write_text("# kept\nseeds:\n  collections: [base]\ninclude:\n  - Old Thing  # why\n", encoding="utf-8")
    out3 = labnew.create(arch, {"name": "Third Villa", "schema": "RealEstate", "source": source(arch), "shown": "wiki"})
    text = f.read_text(encoding="utf-8")
    assert text.startswith("# kept") and "# why" in text and out3["body"] in text and out2["body"] not in text


def test_a_property_may_rest_on_a_state_of_knowledge_kept_in_meta_basis(arch):
    """W1 (owner 2026-11-19): with no source, a property may still be written when it says what it rests on
    (Assumed, Estimated…); the state is kept with the value in `_meta.basis` and never shown."""
    import json
    from hydra.archive import archivespec
    with pytest.raises(labels.LabelError, match="a state"):
        labnew.create(arch, {"name": "Guessed Villa", "schema": "RealEstate", "props": {"country": ["sa"]}})
    out = labnew.create(arch, {"name": "Guessed Villa", "schema": "RealEstate", "props": {"country": ["sa"]},
                               "basis": {"country": "estimated"}})
    assert out["body"]
    rec = next(r for f in (arch / layout.COLLECTIONS_DIR).glob("labelling-*.json")
               for r in json.loads(f.read_text(encoding="utf-8")) if r["properties"].get("name") == ["Guessed Villa"])
    assert rec["properties"]["country"] == ["sa"] and rec["_meta"]["basis"] == {"country": "estimated"}
    assert not rec["properties"].get("sources")
    assert not archivespec.validate(rec, "record")                                     # the spec takes `_meta.basis`
