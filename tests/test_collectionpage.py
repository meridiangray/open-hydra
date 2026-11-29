"""The Collections page: a card per collection, from the wiki's own data."""
import re

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import collectionpage
from tests.test_wiki import dynasty, text  # noqa: F401


def _wiki(tmp_path):
    root = dynasty(tmp_path)
    return root, site.Wiki(root), Links(static=False)


def test_model_counts_types_and_coverage(tmp_path):
    _, w, L = _wiki(tmp_path)
    cards = collectionpage.model(w, L)
    dyn = next(c for c in cards if c["name"] == "dyn")
    assert dyn["n"] == sum(t["n"] for t in dyn["types"]) and dyn["n"] > 0
    assert any(t["schema"] == "Person" for t in dyn["types"])
    assert dyn["href"] == L.cat("collection", dyn["key"])
    assert dyn["tasks"] == [] and dyn["lenses"] == []


def test_task_provenance_and_empty_rows_omitted(tmp_path):
    root, w, L = _wiki(tmp_path)
    d = root / ".hydra" / "tasks"
    d.mkdir(parents=True, exist_ok=True)
    (d / "t1.md").write_text("---\nid: t1\ntitle: Enrich\nworkflow: enrich\ncollection: dyn\nstatus: done\n---\n"
                             "## Log\n- 2026-03-04T10:00:00Z close (done): signed off\n", encoding="utf-8")
    cards = collectionpage.model(w, L)
    dyn = next(c for c in cards if c["name"] == "dyn")
    assert dyn["tasks"][0]["workflow"] == "enrich" and dyn["tasks"][0]["closed"] == "2026-03-04"
    html = text(re.sub(r"<script.*?</script>", " ", collectionpage.render(w, L), flags=re.S))      # what a reader sees, not the rail's data
    assert "enrich, closed 2026-03-04" in html
    assert "none" not in html.lower().split("collections", 1)[1]


def test_page_renders(tmp_path):
    _, w, L = _wiki(tmp_path)
    html = w.render_collections(L)
    assert "cl-wrap" in html and "cl-item" in html and ">dyn<" in html and "id=cl-data" in html
    assert "data-b='" in html and "data-right-rail" in html and "data-tab=page" in html and '"nodes":{' in html   # the shared rail; a name picks its card
    assert "cl-unroll" in html and "cl-vh" in html                                # unrolls; the five views on each line


def test_each_collection_says_its_views_entries_and_scope(tmp_path):
    _, w, L = _wiki(tmp_path)
    dyn = next(c for c in collectionpage.model(w, L) if c["name"] == "dyn")
    assert [v["id"] for v in dyn["views"]] == [v for v in collectionpage.VIEWS if v != "radial"]   # the Radial is the Graph's other mode: one row
    assert all(v["state"] in ("ready", "gaps", "off") and v["href"] for v in dyn["views"])
    assert sum(g["n"] for g in dyn["entries"]) == dyn["n"] and dyn["scope"] in ("in scope", "background")


def test_the_side_panel_changes_preview_first(tmp_path):
    from hydra.archive import manifest
    from hydra.wiki.pages import collectionact as A
    root, w, L = _wiki(tmp_path)
    assert A.act(root, {"op": "title", "collection": "dyn", "value": "The dynasty"})["said"]
    assert manifest.read(root)["collections"]["dyn"]["title"] == "The dynasty"
    pv = A.act(root, {"op": "group", "collection": "dyn", "value": "new:Families"})
    assert pv["preview"] and "Families" in pv["preview"][0] and "collection_groups" not in manifest.read(root)
    assert A.act(root, {"op": "group", "collection": "dyn", "value": "new:Families", "confirm": True})["said"]
    assert manifest.read(root)["collection_groups"]["families"]["collections"] == ["dyn"]
    assert A.act(root, {"op": "rename", "collection": "dyn", "value": "dynasty"})["preview"]
    import pytest
    with pytest.raises(A.Refused):
        A.act(root, {"op": "merge", "collection": "dyn", "value": "dyn"})
    with pytest.raises(A.Refused):
        A.act(root, {"op": "views", "collection": "dyn", "view": "nope", "on": True})


def test_the_scope_switch_previews_then_makes_the_collection_a_seed_or_background(tmp_path):
    import pytest
    from hydra.records import collectionops, scope
    from hydra.wiki.pages import collectionact as A
    root, w, L = _wiki(tmp_path)
    collectionops.create(root, "side", None, True)
    assert not scope.active(scope.load(root))                       # no seeds: every collection is in scope
    pv = A.act(root, {"op": "scope", "collection": "dyn", "on": False})
    assert pv["preview"] and "background" in pv["preview"][0] and not scope.active(scope.load(root))
    assert A.act(root, {"op": "scope", "collection": "dyn", "on": True})["said"] == "No change."
    assert A.act(root, {"op": "scope", "collection": "dyn", "on": False, "confirm": True})["said"]
    assert scope.load(root)["seeds"]["collections"] == ["side"]      # the others became the seeds
    with pytest.raises(A.Refused):                                  # none left in scope would mean all in scope
        A.act(root, {"op": "scope", "collection": "side", "on": False})
    assert A.act(root, {"op": "scope", "collection": "dyn", "on": True, "confirm": True})["said"]
    assert "dyn" in scope.load(root)["seeds"]["collections"]


def test_every_page_carries_the_zoom_script(tmp_path):
    _, w, L = _wiki(tmp_path)
    assert "hydra-asset:zoom.js" in w.render_collections(L) and "hydra-asset:zoom.js" in w.render_home(L)


def test_a_collection_has_the_folder_until_an_icon_is_set_and_it_is_kept(tmp_path):
    from hydra.archive import collmeta
    from hydra.archive.history import store as history
    from hydra.wiki.pages import collectionact as A
    root, w, L = _wiki(tmp_path)
    assert next(c for c in collectionpage.model(w, L) if c["name"] == "dyn")["icon"] == "tabler:folder"
    assert collmeta.collection_icon(root, "dyn") == "tabler:folder" and "cl-ico" in w.render_collections(L)
    was = history.head(root)
    out = A.act(root, {"op": "icon", "collection": "dyn", "value": "tabler:crown"})
    assert out["said"] == "Icon: tabler:crown" and "icon: tabler:crown" in (root / "hydra.yaml").read_text(encoding="utf-8")
    assert collmeta.collection_icon(root, "dyn") == "tabler:crown"
    assert next(c for c in collectionpage.model(site.Wiki(root), L) if c["name"] == "dyn")["icon"] == "tabler:crown"   # a reload
    assert not history.enabled(root) or history.head(root) != was                   # one history step
    A.act(root, {"op": "icon", "collection": "dyn", "value": ""})
    assert collmeta.collection_icon(root, "dyn") == "tabler:folder"


def test_an_unknown_icon_name_is_refused(tmp_path):
    from hydra.archive import collmeta
    from hydra.wiki.pages import collectionact as A
    root, _, _ = _wiki(tmp_path)
    import pytest
    from hydra.machine import iconlib
    for bad in ("crown", "tabler:Not Real!", "other:crown", *(["tabler:no-such-icon-zzz-9"] if iconlib.available() else [])):   # a name the library lacks, when this machine has one
        with pytest.raises(A.Refused):
            A.act(root, {"op": "icon", "collection": "dyn", "value": bad})
    assert collmeta.collection_icon(root, "dyn") == "tabler:folder"


def test_a_group_shows_its_description_under_its_title(tmp_path):
    from hydra.archive import layout, manifest
    root, w, L = _wiki(tmp_path)
    manifest.set_top(root / layout.MANIFEST, "collection_groups",
                     {"g": {"title": "Two houses", "description": "Both houses, read side by side.", "collections": ["dyn"]}})
    html = site.Wiki(root).render_collections(L)
    assert re.search(r"<h3>Two houses</h3><p class=cl-desc>Both houses, read side by side\.</p>", html)
    assert "cl-desc" not in dynasty_html_without_description(tmp_path / "b")


def dynasty_html_without_description(path):
    root = dynasty(path)
    return site.Wiki(root).render_collections(Links(static=False))
