"""Collection titles, view specs, groups and the view URL (designs D1, part 1)."""
import json

import pytest
import yaml

from hydra.checks import lint
from hydra.archive import collmeta, layout, recordindex
from hydra.wiki.views import viewcheck


def test_view_url_params():
    assert collmeta.view_url("org", "pc") == "/org?c=pc"
    u = collmeta.view_url("graph", "pc", {"focus": "person-x", "depth": 2, "edges": ["Employment", "Membership"],
                                           "within": "universe", "title": "ignored"})
    assert u == "/graph?c=pc&focus=person-x&depth=2&edges=Employment,Membership&within=universe"
    assert collmeta.view_url("timeline", "g", {"from": 1984, "to": 1987}) == "/years?c=g&from=1984&to=1987"
    assert collmeta.view_url("map", "g") == "/atlas?c=g"
    assert collmeta.view_url("radial", None, {"focus": "H-d0-abc"}) == "/radial?focus=H-d0-abc"
    assert collmeta.view_url("org", "a b", {"focus": "x y"}) == "/org?c=a%20b&focus=x%20y"
    with pytest.raises(ValueError):
        collmeta.view_url("links", "c")


def test_title_falls_back_to_key():
    conf = {"collections": {"a": {"title": " Alpha report "}, "b": {"views": {"org": True}}}}
    assert collmeta.collection_title(conf, "a") == "Alpha report"
    assert collmeta.collection_title(conf, "b") == "b"
    assert collmeta.collection_title(conf, "sources/a") == "Alpha report"
    assert collmeta.collection_title(conf, "zz") == "zz"


def test_specs_and_problems():
    views = {"org": {"focus": "p"}, "graph": [{"depth": 2}, {"focus": "q"}], "map": True, "radial": False}
    assert collmeta.enabled_views(views) == ["org", "graph", "map"]
    assert collmeta.problems(views, lambda f: f == "p" or f == "q") == []
    got = collmeta.problems({"org": {"focus": "nope", "colour": "red", "depth": 0, "within": "x"}, "tree": True},
                            lambda f: False)
    text = " | ".join(got)
    for want in ("unknown spec key colour", "names no entity", "depth", "within", "unknown view tree"):
        assert want in text


def _archive(tmp_path, extra):
    root = tmp_path / "a"
    (root / "collections").mkdir(parents=True)
    (root / "collections" / "main.json").write_text(json.dumps(
        [{"id": "person-x", "schema": "Person", "properties": {"name": ["X"]}}]), encoding="utf-8")
    (root / "hydra.yaml").write_text(yaml.safe_dump({"name": "a", "format": layout.FORMAT_VERSION, **extra}), encoding="utf-8")
    recordindex.rebuild(root)
    return root


def test_lint_accepts_specs_title_groups(tmp_path):
    root = _archive(tmp_path, {"collections": {"main": {"title": "Main", "views": {
        "org": {"focus": "person-x", "depth": 3}, "graph": [{"focus": "person-x"}], "map": True}}},
        "collection_groups": {"g": {"title": "G", "collections": ["main"]}}})
    bad = [i for i in lint.check(root) if i["code"].startswith("archive.")]
    assert bad == []


def test_lint_flags_bad_specs_and_groups(tmp_path):
    root = _archive(tmp_path, {"collections": {"main": {"views": {
        "org": {"focus": "nobody"}, "graph": {"colour": 1}}}},
        "collection_groups": {"g": {"title": "G", "collections": ["ghost"]}, "h": {"collections": "main"}}})
    msgs = " | ".join(i["message"] for i in lint.check(root) if i["code"].startswith("archive."))
    assert "names no entity" in msgs and "unknown spec key colour" in msgs and "no collection 'ghost'" in msgs
    assert "collection_groups.h" in " ".join(i["where"] for i in lint.check(root))


def test_set_collection_views_with_spec_and_title(tmp_path):
    root = _archive(tmp_path, {})
    prev = viewcheck.set_collection_views(root, "main", {"org": {"focus": "person-x"}}, title="Main report")
    assert prev["enabled"] == ["org"] and prev["title"] == "Main report" and "written" not in prev
    with pytest.raises(viewcheck.ViewError, match="names no entity"):
        viewcheck.set_collection_views(root, "main", {"org": {"focus": "ghost"}})
    viewcheck.set_collection_views(root, "main", {"graph": {"focus": "person-x", "depth": 2}}, confirm=True, title="Main report")
    doc = yaml.safe_load((root / "hydra.yaml").read_text(encoding="utf-8"))
    assert doc["collections"]["main"]["title"] == "Main report"
    assert doc["collections"]["main"]["views"]["graph"] == {"focus": "person-x", "depth": 2}
    row = [c for c in viewcheck.collections_overview(root) if c["collection"] == "main"][0]
    assert row["title"] == "Main report" and row["enabled_views"] == ["graph"] and row["view_specs"]["graph"][0]["depth"] == 2
    viewcheck.set_collection_views(root, "main", confirm=True, title="Renamed")          # title alone keeps the views
    row = [c for c in viewcheck.collections_overview(root) if c["collection"] == "main"][0]
    assert row["title"] == "Renamed" and row["enabled_views"] == ["graph"]


def test_tasks_read_spec_views(tmp_path):
    from hydra.agents import tasks
    root = _archive(tmp_path, {"collections": {"main": {"views": {"org": {"focus": "person-x"}, "map": False}}}})
    assert tasks._collection_views(root, "main") == ["org"]


def test_source_collection_takes_its_entry_title(tmp_path):
    from hydra.archive import layout
    (tmp_path / "hydra.yaml").write_text("name: x\n", encoding="utf-8")
    d = tmp_path / layout.SOURCE_ENTRIES
    d.mkdir(parents=True)
    (d / "src-en-wikipedia-org.json").write_text(json.dumps([{"id": "d1", "schema": "Article", "properties": {"title": ["Wikipedia coordinates"]}}]), encoding="utf-8")
    (d / "two.json").write_text(json.dumps([{"id": "a", "properties": {"title": ["A"]}}, {"id": "b", "properties": {"title": ["B"]}}]), encoding="utf-8")
    assert collmeta.collection_title(tmp_path, "sources/src-en-wikipedia-org") == "Wikipedia coordinates"
    assert collmeta.collection_title(tmp_path, "src-en-wikipedia-org") == "Wikipedia coordinates"
    assert collmeta.collection_title(tmp_path, "two") == "two"            # not a single entry: the key
    (tmp_path / "hydra.yaml").write_text("collections:\n  src-en-wikipedia-org: {title: Mine}\n", encoding="utf-8")
    assert collmeta.collection_title(tmp_path, "src-en-wikipedia-org") == "Mine"      # a set title wins


def test_group_description_is_in_the_schema(tmp_path):
    ok = _archive(tmp_path / "ok", {"collection_groups": {"g": {"title": "G", "description": "Two sources.", "collections": ["main"]}}})
    assert [i for i in lint.check(ok) if i["code"].startswith("archive.")] == []
    bad = _archive(tmp_path / "bad", {"collection_groups": {"g": {"description": 3, "collections": ["main"]}}})
    assert "collection_groups.g" in " ".join(i["where"] for i in lint.check(bad) if i["code"].startswith("archive."))
    from hydra.archive import collmeta
    assert collmeta.groups(ok)["g"]["description"] == "Two sources." and collmeta.groups(bad)["g"]["description"] == "3"
