"""Workflow guides, tracked tasks, sign-off claims, view checks, and geo geolink provenance."""
import json

import pytest

from hand_workflows import install

from hydra.agents import guides, tasks, workflows
from hydra.archive import layout, vcs, vcsread
from hydra.cli import init as hinit, main as cli
from hydra.geo import bind, query as gquery
from hydra.wiki.views import viewcheck

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


@pytest.fixture
def arch(built):
    return built("workflows", _make, "case")


def _make(root):
    hinit.create(root, name="case", prefix="c")
    install(root)
    src_file = root.parent / "source.txt"
    text = "Bandar bin Sultan was born in Taif. Riyadh Gov sits at 24.63 N, 46.72 E."
    src_file.write_text(text, encoding="utf-8")
    (root / layout.SOURCE_ENTRIES / "src1.json").write_text(json.dumps([{
        "id": "doc-abc1234567",
        "schema": "Article",
        "properties": {"title": ["Briefing"], "bodyText": [text], "sourceUrl": ["https://example.org/brief"]},
    }]), encoding="utf-8")
    (root / layout.COLLECTIONS_DIR / "main.json").write_text(json.dumps([
        P("per1", "Person", name="Bandar bin Sultan", birthPlace="Taif", sources="doc-abc1234567"),
        P("org1", "PublicBody", name="Ministry of Defence", country="sa", sources="doc-abc1234567"),
        P("pos1", "Position", name="Minister of Defence", organization="org1", sources="doc-abc1234567"),
        P("occ1", "Occupancy", holder="per1", post="pos1"),
        P("co1", "Company", name="Desert Holdings", country="sa", sources="doc-abc1234567"),
        P("evt1", "Event", name="Riyadh Summit", summary="Annual summit.", involved="co1"),
        P("own1", "Ownership", owner="per1", asset="org1"),
    ]), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    return root


def test_guides_list_read_and_slice_sections():
    idx = guides.list_guides()
    topics = [g["topic"] for g in idx]
    assert topics[0] == "start"
    assert {"rules", "sources", "identity", "fields", "tasks", "views", "tools", "limits", "mistakes",
            "workflow/enrich", "workflow/places", "views/org", "views/map"} <= set(topics)
    sec = guides.read_guide("views/map", "2")
    assert sec["section"].startswith("2.") and "site" in sec["content"]
    wf = guides.read_guide("workflow/enrich", "E")
    assert wf["section"].startswith("E.") and "E0" in wf["content"] and "Done when" in wf["content"]
    with pytest.raises(guides.GuideError):
        guides.read_guide("does-not-exist")


def test_guides_name_no_code_paths():
    """The guide is for agents at runtime: no module names, file paths or internals."""
    import re
    bad = re.compile(r"\.py|\.jsonl|\.geojson|parsed/|\[-1\]|[a-z]+\._[a-z]|[a-z]+\.[A-Z_]{4,}")
    for g in guides.list_guides():
        text = guides.read_guide(g["topic"])["content"]
        assert not bad.search(text), (g["topic"], bad.search(text).group(0))


def test_every_tool_a_workflow_names_exists_in_a_view_or_workflow_block():
    for w in workflows.list_workflows():
        wf = workflows.load_workflow(w["name"])
        blocks, guides_ = workflows.expand_blocks(wf, views=["org", "links", "radial", "map", "timeline", "panel"])
        for b in blocks:
            for s in b["steps"]:
                assert s.get("text") and s.get("done"), (w["name"], s["code"])
        for g in guides_:
            guides.read_guide(g)


def test_task_parser_round_trips_and_enforces_locks_and_evidence(arch):
    pre = tasks.create_task(arch, "Geo check", "places", collection="main", views=["map"])
    assert not pre["written"] and pre["views"] == ["map"]
    created = tasks.create_task(arch, "Geo check", "places", collection="main", views=["map"], confirm=True, who="agent:test", context="general")
    tid = created["id"]
    assert created["written"] and (arch / created["file"]).is_file()

    # Byte-for-byte round-trip when untouched
    raw = (arch / created["file"]).read_text(encoding="utf-8")
    assert tasks.render_task(tasks.parse_task(raw)) == raw

    vcs.init(arch)
    checked = tasks.checkout_task(arch, tid, holder="agent:one")
    assert checked["status"] == "checked-out" and checked["start_snapshot"] == vcsread.head(arch)

    # Exclusive lock: a second session cannot check out without force
    with pytest.raises(tasks.TaskError, match="already checked out by 'agent:one'.*idle.*stale after 2 h.*force=true"):
        tasks.checkout_task(arch, tid, holder="agent:two")

    # Evidence IDs are validated against the archive
    with pytest.raises(tasks.TaskError, match="unknown archive ID"):
        tasks.step_task(arch, tid, "G1", result="done", claim="bad evidence", evidence=["doc-notreal0000"], holder="agent:one")

    tasks.record_source(arch, tid, "doc-abc1234567", "read briefing")
    stepped = tasks.step_task(
        arch, tid, "G1", status="done",
        result="1 place reference found",
        claim="Verified initial geo_report and source doc-abc1234567",
        evidence=["doc-abc1234567", "c:per1", checked["start_snapshot"][:10]],
        holder="agent:one",
    )
    assert stepped["counts"]["done"] == 1 and len(stepped["claims"]) == 1
    assert stepped["cited_sources"] == ["doc-abc1234567"]

    # Cannot close as done while open steps remain
    with pytest.raises(tasks.TaskError, match="open step"):
        tasks.close_task(arch, tid, holder="agent:one")

    for s in stepped["steps"]:
        if s["status"] == "open":
            tasks.step_task(arch, tid, s["code"], status="skipped", reason="fixture test", holder="agent:one")
    closed = tasks.close_task(arch, tid, summary="completed test pass", holder="agent:one")
    assert closed["closed"] and closed["status"] == "done" and closed["counts"]["open"] == 0
    end = tasks.get_task(arch, tid)["end_snapshot"]
    assert end == vcsread.head(arch) and end != checked["start_snapshot"]
    assert vcsread.log(arch, end, 1)[0]["trailers"]["Kind"] == "task"
    assert closed["changes_since_start"]["sid"] == end


def test_step_needs_result_and_check_gates_done(arch):
    tid = tasks.create_task(arch, "Org", "view-prep", collection="main", views=["org"], confirm=True, context="general",
                            authorized=["save"])["id"]
    t = tasks.checkout_task(arch, tid, holder="agent:one")
    assert t["authorized"] == ["save"]
    assert t["next_step"]["code"] == "V1" and t["next_step"]["tool"] == "collections" and t["next_step"]["done"]
    with pytest.raises(tasks.TaskError, match="result"):
        tasks.step_task(arch, tid, "V1", holder="agent:one")
    snaps = len(vcsread.log(arch, "HEAD", 500))
    tasks.step_task(arch, tid, "V1", result="7 records, no views", holder="agent:one")
    assert len(vcsread.log(arch, "HEAD", 500)) == snaps        # a tick makes no commit
    # O5 runs view_check org, which still finds undated tenure: refused without a reason
    with pytest.raises(tasks.TaskError, match="org.undated-tenure"):
        tasks.step_task(arch, tid, "O5", result="checked", holder="agent:one", check_view=viewcheck.check_view)
    ok = tasks.step_task(arch, tid, "O5", result="checked", reason="the source dates no term", holder="agent:one",
                         check_view=viewcheck.check_view)                 # the front end passes the view check in
    assert ok["verification"]["ok"] is False
    assert "accepted: the source dates no term" in ok["updated_step"]["result"]
    assert "org.undated-tenure" in ok["updated_step"]["result"]
    # na is a skip; another holder is refused
    assert tasks.step_task(arch, tid, "V2", status="na", reason="views set", holder="agent:one")["updated_step"]["status"] == "skipped"
    with pytest.raises(tasks.TaskError, match="held by"):
        tasks.step_task(arch, tid, "V3", result="x", holder="agent:two")


def test_subject_block_without_subjects_is_titled_plainly(arch):
    pre = tasks.create_task(arch, "One", "enrich")
    assert "Subject" in pre["sections"] and not any("<" in s for s in pre["sections"])


def test_org_check_ignores_place_roles(arch):
    bind.site(arch, [{"entity": "Desert Holdings", "location": {"point": [46.72, 24.63]}, "role": "seat"}], confirm=True)
    assert cli(["build", str(arch)]) == 0 and cli(["universe", str(arch), "build"]) == 0
    rep = viewcheck.check_view(arch, "org")
    unranked = next((f for f in rep["findings"] if f["code"] == "org.unranked-roles"), {"examples": []})
    assert not any(e.startswith("seat") for e in unranked["examples"])


def test_view_check_and_collection_views(arch):
    pre = viewcheck.set_collection_views(arch, "main", {"org": True, "map": True})
    assert pre["enabled"] == ["org", "map"] and "next" in pre
    done = viewcheck.set_collection_views(arch, "main", {"org": True, "map": True}, confirm=True)
    assert done["enabled"] == ["org", "map"]
    ov = viewcheck.collections_overview(arch)
    assert ov[0]["enabled_views"] == ["org", "map"]

    org_rep = viewcheck.check_view(arch, "org", "main")
    assert any(f["code"] == "org.undated-tenure" for f in org_rep["findings"])

    map_rep = viewcheck.check_view(arch, "map", "main")
    codes = {f["code"] for f in map_rep["findings"]}
    assert {"map.country-only-hidden", "map.place-references"} <= codes

    panel_rep = viewcheck.check_view(arch, "panel", "main")
    panel_codes = {f["code"] for f in panel_rep["findings"]}
    assert {"panel.event-summary", "panel.ownership-non-asset"} <= panel_codes


def test_site_geolink_provenance_and_geo_report_entities(arch):
    rep = gquery.report(arch, include_entities=True)
    assert rep["place_references"] == 1
    assert rep["place_reference_items"][0]["prop"] == "birthPlace"
    assert any(e["title"] == "Desert Holdings" for e in rep["country_only_entities"])

    # GeoLink with `sources` keeps `sources` off GeoLink (Interval) and writes citations.jsonl cleanly
    out = bind.site(arch, [{
        "entity": "Desert Holdings",
        "location": {"point": [46.72, 24.63]},
        "precision": "approximate",
        "role": "seat",
        "sources": ["doc-abc1234567"],
        "notes": "Riyadh Gov sits at 24.63 N, 46.72 E.",
    }], confirm=True)
    assert not out["errors"] and out["written"] >= 2
    geo_recs = json.loads((arch / layout.COLLECTIONS_DIR / "geo.json").read_text(encoding="utf-8"))
    geolink = next(r for r in geo_recs if r["schema"] == "GeoLink")
    feat = next(r for r in geo_recs if r["schema"] == "Feature")
    assert "sources" not in geolink["properties"]
    assert geolink["properties"]["sourceUrl"] == ["https://example.org/brief"]
    assert feat["properties"]["precision"] == ["approximate"]
    assert feat["properties"]["sources"] == ["doc-abc1234567"]
    from hydra.sources import citations as hcite
    assert any(src.endswith("doc-abc1234567") for (_, src) in hcite.load(arch))


def test_cli_guide_task_and_view_commands(arch, capsys):
    assert cli(["guide", "--format", "json"]) == 0
    assert "workflow/enrich" in capsys.readouterr().out
    assert cli(["task", "workflows", "--format", "json"]) == 0
    assert "places" in capsys.readouterr().out
    assert cli(["task", "new", str(arch), "--title", "Audit", "--workflow", "country-audit", "--confirm", "--format", "json"]) == 0
    tid = json.loads(capsys.readouterr().out)["id"]
    assert cli(["task", "checkout", str(arch), tid, "--holder", "cli-user"]) == 0
    capsys.readouterr()
    assert cli(["view", "check", str(arch), "map", "--format", "json"]) == 0
    assert "map.place-references" in capsys.readouterr().out


def test_every_guide_topic_and_workflow_loads_and_validates():
    """Every listed topic reads (whole and by section); every built-in workflow fits the schema; the new topics exist."""
    import glob
    import jsonschema
    import yaml
    from pathlib import Path
    topics = [g["topic"] for g in guides.list_guides()]
    assert {"enrich", "labelling", "packages", "geo-drawing", "workflow/label", "workflow/collection-shape",
            "workflow/geo-analysis"} <= set(topics)
    for t in topics:
        got = guides.read_guide(t)
        assert got["content"].strip() and got["title"]
        for s in got["sections"]:
            assert guides.read_guide(t, s)["content"].startswith("## ")
    schema = yaml.safe_load((Path(guides.__file__).parents[1] / "template/.hydra/schema/archive/workflow.schema.yaml")
                            .read_text(encoding="utf-8"))
    for f in glob.glob(str(workflows.WORKFLOWS_DIR / "[a-z]*.yaml")):
        jsonschema.validate(yaml.safe_load(Path(f).read_text(encoding="utf-8")), schema)
