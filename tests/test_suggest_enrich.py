"""D18: the ledger of what Enrich wrote, Hide, Delete and Reset, with the outside sources replaced by fakes.

Every test works on a copy of the small archive built in test_suggest.py."""
import json
import shutil

import pytest

from hydra import media
from hydra.enrich import enrichlog, suggest
from hydra.archive import layout
from hydra.review import verdicts as vd
from hydra.wiki import site
from hydra.wiki.labels import suggestview
from hydra.wikidata import api
from test_suggest import WP, body, case, register  # noqa: F401  (the fixtures)


def _snak(v, kind="wikibase-entityid"):
    return {"mainsnak": {"snaktype": "value", "datavalue": {
        "type": kind, "value": {"id": v} if kind == "wikibase-entityid" else v}}, "rank": "normal"}


ITEMS = {
    "Q42": {"id": "Q42", "labels": {"en": {"language": "en", "value": "Ann Lee"}}, "descriptions": {},
            "claims": {"P31": [_snak("Q5")], "P21": [_snak("Q6581072")],
                       "P569": [_snak({"time": "+1952-03-11T00:00:00Z", "precision": 11}, "time")],
                       "P570": [_snak({"time": "+2020-01-02T00:00:00Z", "precision": 11}, "time")]}},
    "Q5": {"id": "Q5", "labels": {"en": {"language": "en", "value": "human"}}, "descriptions": {}, "claims": {}},
    "Q6581072": {"id": "Q6581072", "labels": {"en": {"language": "en", "value": "female"}}, "descriptions": {}, "claims": {}},
}
FETCH = {"wikidata": lambda page, req: {"qid": "Q42", "items": ITEMS},
         "wikidata.P18": lambda page, req: {"qid": "Q42", "file": "Ann Lee.png", "licence": "CC BY 4.0", "artist": "A. Photographer"},
         "wikipedia.lead": lambda page, req: {"url": WP, "title": "Ann Lee", "rev": "1234", "type": "standard",
                                              "extract": "Ann Lee (born 1952) is an invented person."}}


@pytest.fixture()
def arch(case, tmp_path, monkeypatch):
    out = tmp_path / "c"
    shutil.copytree(case, out)
    monkeypatch.setattr(api, "fetch", lambda qids, cache, refs=True: dict(ITEMS))
    monkeypatch.setattr(suggest, "_get_image", lambda url: (b"PNG fake", "image/png"))
    return out


def compare(root, ann, rows):
    suggest.probe(root, ann, "wikidata", fetchers=FETCH)
    diff = suggest._read_probe(root, "wikidata", ann)["mapped"]["diff"]
    pick = [i for i, d in enumerate(diff) if d["property"] in rows]
    return suggestview.apply(root, ann, "wkd", {"rows": pick})


def portrait(root, ann):
    suggest.probe(root, ann, "commons", fetchers=FETCH)
    return suggestview.apply(root, ann, "cmn", {})


def wiki_page(root, ann):
    w = site.Wiki(root)
    return w.pages[ann]


def test_compare_writes_one_ledger_line_naming_exactly_what_it_wrote(arch):
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate", "deathDate"})
    (row,) = enrichlog.read(arch, ann)
    assert row["enricher"] == "wikidata" and row["label"] == "Compare" and row["source"]["qid"] == "Q42" and row["at"] and row["who"]
    claims = {(c["collection"], c["record"], c["property"]): c["added"] for c in row["wrote"]["claims"]}
    assert claims[("wikidata", "Q42", "birthDate")] == ["1952-03-11"] and claims[("wikidata", "Q42", "deathDate")] == ["2020-01-02"]
    assert {"collection": "wikidata", "id": "Q42"} in row["wrote"]["records"]
    assert not any(c["property"] == "gender" for c in row["wrote"]["claims"])             # only what was ticked


def test_portrait_ledger_names_the_file_the_rule_and_delete_removes_them_all(arch):
    ann = body(arch, "Ann Lee")
    portrait(arch, ann)
    (row,) = enrichlog.read(arch, ann)
    store = media.archive_store(arch)
    (kept,) = store.list()
    rel = f"media/{kept.name}"
    assert row["wrote"]["files"] == [rel] and row["wrote"]["rules"][0]["set"] == {"portrait": rel}
    assert store.head(kept.key) and store.credit(kept.key)
    assert wiki_page(arch, ann)["media"]
    pre = enrichlog.plan(arch, ann, row["id"])                                              # a preview writes nothing
    assert pre["files"] == [rel] and store.head(kept.key)
    assert any("image" in x for x in enrichlog.lines(pre))
    steps = len(__import__("hydra.archive.history.store", fromlist=["x"]).log(arch, limit=500))
    out = enrichlog.delete(arch, ann, row["id"])
    assert out["files"] == [rel]
    assert store.head(kept.key) is None and list(store.list()) == []
    assert kept.key not in (arch / layout.HINTS).read_text(encoding="utf-8")
    assert not wiki_page(arch, ann)["media"] and enrichlog.read(arch, ann) == []
    from hydra.archive.history import store as history
    assert len(history.log(arch, limit=500)) == steps + 1                                   # one step for the delete


def test_delete_removes_only_that_enrichments_values(arch):
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate"})
    compare(arch, ann, {"deathDate"})
    first, second = enrichlog.read(arch, ann)
    recs = json.loads((arch / "collections" / "wikidata.json").read_text(encoding="utf-8"))
    q42 = next(r for r in recs if r["id"] == "Q42")["properties"]
    assert q42["birthDate"] and q42["deathDate"]
    pre = enrichlog.plan(arch, ann, second["id"])
    assert [(c["property"], c["remove"]) for c in pre["claims"]] == [("deathDate", ["2020-01-02"])] and not pre["records"]
    enrichlog.delete(arch, ann, second["id"])
    q42 = next(r for r in json.loads((arch / "collections" / "wikidata.json").read_text(encoding="utf-8")) if r["id"] == "Q42")["properties"]
    assert q42["birthDate"] == ["1952-03-11"] and "deathDate" not in q42
    assert [r["id"] for r in enrichlog.read(arch, ann)] == [first["id"]]
    enrichlog.delete(arch, ann, first["id"])                                                # the last one takes the record it made
    assert not (arch / "collections" / "wikidata.json").exists() or not any(
        r["id"] == "Q42" for r in json.loads((arch / "collections" / "wikidata.json").read_text(encoding="utf-8")))


def test_hide_keeps_the_data_and_the_page_leaves_it_out(arch):
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate", "deathDate"})
    (row,) = enrichlog.read(arch, ann)
    shown = lambda: {b["prop"]: [v["value"] for v in b["values"]] for b in wiki_page(arch, ann)["infobox"]}
    assert shown()["birthDate"] and shown()["deathDate"]
    out = enrichlog.hide(arch, ann, row["id"])
    assert out["hidden"] and f"hdn-{ann}.{row['id']}" in vd.load(arch)[0]
    assert "birthDate" not in shown() and "deathDate" not in shown() and shown()                  # the rest of the page stays
    assert enrichlog.entries(arch, ann)[0]["hidden"]
    assert any(r["id"] == "Q42" for r in json.loads((arch / "collections" / "wikidata.json").read_text(encoding="utf-8")))
    enrichlog.hide(arch, ann, row["id"], on=False)
    assert shown()["birthDate"]
    with pytest.raises(SystemExit, match="nothing was added"):
        enrichlog.hide(arch, ann, "nope")


def test_hidden_portrait_leaves_the_page_but_not_the_disk(arch):
    ann = body(arch, "Ann Lee")
    portrait(arch, ann)
    (row,) = enrichlog.read(arch, ann)
    enrichlog.hide(arch, ann, row["id"])
    assert not wiki_page(arch, ann)["media"] and not wiki_page(arch, ann)["images"]
    assert list(media.archive_store(arch).list())                                         # the file stays in the store


def test_lead_section_is_logged_and_deleted(arch, monkeypatch):
    pytest.importorskip("hydra_mcp")
    from hydra.records import articles
    from hydra.api import sources
    monkeypatch.setattr(sources, "fetch", lambda root, url: {"source_id": "doc-ann-lee"})
    ann = body(arch, "Ann Lee")
    suggest.probe(arch, ann, "wikipedia", fetchers=FETCH)
    suggestview.apply(arch, ann, "wkp", {})
    (row,) = enrichlog.read(arch, ann)
    assert row["label"] == "Lead" and row["source"]["rev"] == "1234" and len(row["wrote"]["sections"]) == 1
    assert articles.load(arch, ann)
    enrichlog.delete(arch, ann, row["id"])
    assert articles.load(arch, ann) == [] and enrichlog.read(arch, ann) == []


def test_match_pin_is_logged_through_the_mcp_path(arch, monkeypatch):
    pytest.importorskip("hydra_mcp")
    from hydra_mcp import suggestions as ms
    bo = body(arch, "Bo Grant")
    cand = {"qid": "Q43", "label": "Bo Grant", "description": "", "also": []}
    suggest.probe(arch, bo, "wikidata-find", fetchers={"wikidata.search": lambda page, req: {"hits": [], "query": "Bo Grant"}})
    f = suggest._cache_file(arch, "wikidata-find", bo)
    kept = json.loads(f.read_text(encoding="utf-8"))
    kept["mapped"] = {"candidates": [cand]}
    f.write_text(json.dumps(kept), encoding="utf-8")
    out = ms.apply(arch, bo, "wkf", {"candidate": 0}, confirm=True)
    assert out["tool"] == "pin_upstream"
    (row,) = enrichlog.read(arch, bo)
    assert row["label"] == "Match" and any(c["property"] == "upstream" and "wikidata:Q43" in c["added"] for c in row["wrote"]["claims"])
    ms.enrichment_delete(arch, bo, row["id"], confirm=True)
    recs = json.loads((arch / "collections" / "case.json").read_text(encoding="utf-8"))
    assert "wikidata:Q43" not in next(r for r in recs if r["id"] == "bo")["properties"].get("upstream", [])


def test_reset_forgets_dismissals_and_kept_answers_and_writes_no_records(arch):
    ann = body(arch, "Ann Lee")
    suggest.probe(arch, ann, "wikidata", fetchers=FETCH)
    suggest.dismiss(arch, ann, "wkp")
    recs = (arch / "collections" / "case.json").read_text(encoding="utf-8")
    assert "wikipedia" not in {s["rule"] for s in suggest.suggestions(arch, ann)}
    plan = enrichlog.reset_plan(arch, ann)
    assert plan["dismissed"] == ["wkp"] and any("wikidata" in p for p in plan["probes"])
    enrichlog.reset(arch, ann)
    assert "wikipedia" in {s["rule"] for s in suggest.suggestions(arch, ann)}
    assert not suggest._cache_file(arch, "wikidata", ann).exists()
    assert (arch / "collections" / "case.json").read_text(encoding="utf-8") == recs
    assert f"sug-{ann}.wikipedia" not in vd.load(arch)[0]


def test_the_band_has_all_tabs_and_added_rows_with_hide_and_delete(arch):
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate"})
    page = suggest._page(arch, ann)[1]
    got = suggestview.band(arch, page)
    for t in ("graduate", "enrich"):
        assert f"data-tab='{t}'" in got
    assert "data-tab='link'" not in got                                 # Link folded into Enrich (owner, CZ543)
    assert "<details class=sg-hist><summary>Added <small>1</small>" in got and "class=ad-hide" in got and "class=ad-del" in got and "class=sg-reset" in got
    assert "row sg-rename" in got                                           # Transform's Rename, the first row of its list
    assert "Compare" in got and "Born 1952-03-11" in got or "Born" in got
    (row,) = enrichlog.read(arch, ann)
    enrichlog.hide(arch, ann, row["id"])
    assert "title='Show'" in suggestview.band(arch, page)


def test_preview_of_delete_and_reset(arch):
    ann = body(arch, "Ann Lee")
    portrait(arch, ann)
    (row,) = enrichlog.read(arch, ann)
    pv = suggestview.preview(arch, ann, "delete", row["id"])
    assert pv["apply"]["enabled"] and row["wrote"]["files"][0].rsplit("/", 1)[-1] in pv["html"] and pv["op"] == "/suggest/delete"
    assert list(media.archive_store(arch).list())                                         # the file stays in the store
    rs = suggestview.preview(arch, ann, "reset")
    assert rs["op"] == "/suggest/reset" and rs["apply"]["enabled"]                     # the kept Commons answer


def test_hide_leaves_a_value_the_archives_own_record_also_states(arch):
    from hydra.build import run as build
    from hydra.universe import build as ubuild
    from hydra.wiki.pages import reviewqueue
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate"})
    (row,) = enrichlog.read(arch, ann)
    f = arch / "collections" / "case.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    next(r for r in recs if r["id"] == "ann")["properties"]["birthDate"] = ["1952-03-11"]      # the owner's own, sourced claim
    f.write_text(json.dumps(recs), encoding="utf-8")
    build.build_archive(arch)
    ubuild.build(arch)
    suggest._CACHE.clear()
    shown = lambda: [v["value"] for b in wiki_page(arch, ann)["infobox"] if b["prop"] == "birthDate" for v in b["values"]]
    assert shown() == ["1952-03-11"]
    enrichlog.hide(arch, ann, row["id"])
    assert shown() == ["1952-03-11"]                                                       # still stated by the own record
    d = next(x for x in reviewqueue.decided(arch) if x["key"] == f"hdn-{ann}.{row['id']}")
    assert d["g"] == "hide" and d["said"] == "Hidden" and d["q"].startswith("Compare from Wikidata Q42 on Ann Lee")


def _pre_ledger_state(arch):
    """Compare run and Q42 pinned the way an older apply did: no ledger line says so."""
    from hydra.build import run as build
    from hydra.universe import build as ubuild
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate", "gender"})
    enrichlog.path(arch, ann).unlink()
    f = arch / "collections" / "case.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    rec = next(r for r in recs if r["properties"].get("name") == ["Ann Lee"])
    rec["properties"]["upstream"] = ["wikidata:Q42"]
    f.write_text(json.dumps(recs), encoding="utf-8")
    build.build_archive(arch)
    ubuild.build(arch)
    suggest._CACHE.clear()
    return ann, rec["id"]


def test_purge_removes_what_wikidata_added_with_no_ledger_line(arch):
    ann, rid = _pre_ledger_state(arch)
    assert (arch / "collections" / "wikidata.json").is_file() and suggest._qid(suggest._page(arch, ann)[1]) == "Q42"
    plan = enrichlog.purge_plan(arch, ann)
    assert {r["id"] for r in plan["records"]} >= {"Q42"} and plan["docs"] and plan["pins"]
    assert any("Born" in l or "birthDate" in l for l in enrichlog.purge_lines(plan)) or plan["facts"]
    enrichlog.purge(arch, ann)
    assert not (arch / "collections" / "wikidata.json").exists()
    recs = json.loads((arch / "collections" / "case.json").read_text(encoding="utf-8"))
    assert "upstream" not in next(r for r in recs if r["id"] == rid)["properties"]
    page = suggest._page(arch, ann)[1]
    assert page["body"] == ann and suggest._qid(page) is None
    assert "wikidata-find" in {s["rule"] for s in suggest.suggestions(arch, ann)}


def test_purge_keeps_the_match_when_asked_and_what_an_own_source_states(arch):
    ann, rid = _pre_ledger_state(arch)
    plan = enrichlog.purge_plan(arch, ann, forget_match=False)
    assert plan["pins"] == []
    enrichlog.purge(arch, ann, forget_match=False)
    recs = json.loads((arch / "collections" / "case.json").read_text(encoding="utf-8"))
    assert next(r for r in recs if r["id"] == rid)["properties"]["upstream"] == ["wikidata:Q42"]
    assert next(r for r in recs if r["id"] == rid)["properties"]["name"] == ["Ann Lee"]
    assert enrichlog.purge_empty(enrichlog.purge_plan(arch, ann, forget_match=False))


def test_purge_preview_and_ledger_lines_go_too(arch):
    ann = body(arch, "Ann Lee")
    compare(arch, ann, {"birthDate"})
    suggest.dismiss(arch, ann, "wkp")
    suggest.dismiss(arch, ann, "wkd")
    assert enrichlog.read(arch, ann)
    pv = suggestview.preview(arch, ann, "purge")
    assert pv["op"] == "/suggest/purge" and pv["apply"]["enabled"] and "pg-forget" in pv["html"]
    enrichlog.purge(arch, ann)
    assert enrichlog.read(arch, ann) == [] and not suggest._cache_file(arch, "wikidata", ann).exists()
    assert f"sug-{ann}.wikidata" not in vd.load(arch)[0]
    assert not suggestview.preview(arch, ann, "purge")["apply"]["enabled"]
    assert "class=sg-purge" in suggestview.band(arch, suggest._page(arch, ann)[1])
