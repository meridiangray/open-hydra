"""suggest.py: casts, probes and links for one entry, from local data only; dismissals; probes with the network replaced.

Rules are checked on a small archive built here (each condition holds for one entry and not for another) and
on the two demos, read-only; dismissals write only to copies."""
import json
import shutil
import socket

import pytest
import yaml

from hydra import media
from hydra.enrich import suggest
from hydra.archive import layout
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.review import verdicts as vd

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}
WP = "https://en.wikipedia.org/wiki/Ann_Lee"
LABELS = {"Locate", "Appoint", "Affiliate", "Identify", "Classify", "Compare", "Match", "Lead", "Portrait", "Resource",
          "Merge", "Resolve"}


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    root = tmp_path_factory.mktemp("sug") / "case"
    hinit.create(root, name="case", prefix="case", universe=True)
    recs = [P("pm", "Position", name="Prime Minister"),
            P("v1", "Company", name="Vale Holdings"),
            P("ann", "Person", name="Ann Lee", upstream="wikidata:Q42", sourceUrl=WP, nationality="us",
              birthPlace="Galveston, Texas", position="Prime Minister of Atlantis"),
            P("bo", "Person", name="Bo Grant", position="Chairman of Vale Holdings", birthPlace="Galveston, Texas",
              nationality="us"),
            P("cy", "Person", name="Cy Moss", position="Head cook"),
            P("m1", "Membership", member="Bo Grant", organization="Vale Holdings", role="chair"),
            P("m2", "Membership", member="Ann Lee", organization="Vale Holdings", role="advisor"),
            P("m3", "Membership", member="Gretchen Schwartz", organization="Vale Holdings", role="member"),
            P("o1", "Person", name="Dee Park", birthDate="1950"),
            P("o2", "Person", name="Dee Park", birthDate="1951")]
    (root / "collections" / "case.json").write_text(json.dumps(recs), encoding="utf-8")
    assert cli(["build", str(root)]) == 0
    assert cli(["universe", str(root), "build"]) == 0
    return root


REGISTER = {"Galveston, Texas": [{"key": "geonames:4692883", "name": "Galveston", "level": "settlement",
                                  "placeType": "city", "within": ["iso3166:US"], "score": 1.0}]}


@pytest.fixture(autouse=True)
def register(monkeypatch, request):
    """The local register, replaced by a fixed answer: its data is installed per machine."""
    if "real_register" not in request.node.name:
        monkeypatch.setattr(suggest, "places_for", lambda root, text, countries: REGISTER.get(text, []))


def real_register_installed():
    try:
        return bool(suggest._places_for("Galveston, Texas", ["US"]))
    except Exception:
        return False


def body(root, title):
    return next(b for b, p in suggest._ctx(root)["pages"].items() if p["title"] == title)


def of(root, title):
    return suggest.suggestions(root, body(root, title))


def rules(root, title):
    return {s["rule"] for s in of(root, title)}


def test_enrich_probes_are_offered_by_what_the_entry_has(case):
    ann, bo = rules(case, "Ann Lee"), rules(case, "Bo Grant")
    assert {"wikidata", "wikipedia", "commons"} <= ann and "wikidata-find" not in ann      # Q key, Wikipedia link
    assert "wikidata-find" in bo and not {"wikidata", "wikipedia", "commons"} & bo
    assert {e["id"]: e["label"] for e in suggest.enrichers(case)} == {
        "wikidata": "Compare", "wikidata-find": "Match", "wikipedia": "Lead", "commons": "Portrait", "footnotes": "Resource"}
    s = next(x for x in of(case, "Ann Lee") if x["rule"] == "commons")
    assert s["tab"] == "enrich" and s["label"] == "Portrait" and s["apply"] is None        # applies after a probe


def test_needs_follow_the_page(case):
    ctx = suggest._ctx(case)
    pg = dict(ctx["pages"][body(case, "Ann Lee")])
    en = lambda p: {s["rule"] for s in suggest._enrich(p, ctx)}
    assert "commons" in en(pg) and "commons" not in en({**pg, "images": ["a.jpg"]})
    got = en({**pg, "keys": []})
    assert "wikidata-find" in got and not {"wikidata", "commons"} & got
    old = ctx["wiki"]
    ctx["wiki"] = {pg["body"]: {"wikipedia_only": 2, "citations": 3,
                                "records": [{"collection": "c", "record": "r", "url": WP, "quote": "q"}]}}
    try:
        assert "footnotes" in en(pg)
    finally:
        ctx["wiki"] = old
    assert "footnotes" not in en(pg)


def test_locate_needs_a_rule_and_a_lookup_hit(case):
    s = next(x for x in of(case, "Bo Grant") if x["rule"] == "locate")
    assert s["tab"] == "graduate" and s["label"] == "Locate" and s["preview"]["field"] == "Person.birthPlace"
    top = s["preview"]["candidates"][0]
    assert top["source"] == "register" and top["title"] == "Galveston"
    h = suggest._ctx(case)["pages"][body(case, "Bo Grant")]["h"]
    assert s["apply"] == {"tool": "site", "args": {"geolinks": [
        {"entity": h, "role": "born", "location": {"register": top["key"]}}]}}
    c = suggest.cast(case, body(case, "Bo Grant"), "locate", "Zzyzx Qwerty")              # no hit, no cast
    assert c["candidates"] == [] and c["apply"] is None
    assert "locate" not in rules(case, "Cy Moss")


def test_appoint_offers_only_an_existing_position(case):
    got = [x for x in of(case, "Ann Lee") if x["rule"] == "appoint"]
    assert got and got[0]["preview"]["candidates"][0]["title"] == "Prime Minister" and got[0]["apply"]["tool"] == "save"
    assert got[0]["apply"]["args"]["records"][0]["schema"] == "Occupancy"
    assert "appoint" not in rules(case, "Cy Moss")                                         # "Head cook": no Position
    assert suggest.cast(case, body(case, "Cy Moss"), "appoint", "Head cook")["candidates"] == []


def test_a_bare_name_is_never_cast(case):
    for t in ("Ann Lee", "Bo Grant", "Cy Moss", "Vale Holdings", "Dee Park"):
        assert not any(x["kind"] == "cast" and "new" in {c["source"] for c in x["preview"]["candidates"]} for x in of(case, t))
        assert "make-entity" not in rules(case, t)


def test_resolve_a_stub_name_searches_then_offers_new_last(case):
    s = next(x for x in of(case, "Vale Holdings") if x["rule"] == "resolve")
    assert s["tab"] == "enrich" and s["label"] == "Resolve"
    cands = s["preview"]["candidates"]
    assert cands[-1] == {"source": "new", "title": "Gretchen Schwartz", "schema": "LegalEntity"}
    assert suggest.apply(case, body(case, "Vale Holdings"), s["id"], {"candidate": len(cands) - 1})["tool"] == "graduate_stub"


def test_merge_comes_from_the_review_questions(case):
    ctx = suggest._ctx(case)
    pairs = {r["id"]: r for rows in ctx["merges"].values() for r in rows}
    assert pairs, "the fixture asks about the two Dee Parks"
    r = next(iter(pairs.values()))
    s = next(x for x in suggest.suggestions(case, ctx["by_record"][r["a"]]) if x["id"] == f"mrg.{r['id']}")
    assert s["tab"] == "enrich" and s["label"] == "Merge"
    assert s["apply"] == {"tool": "answer", "args": {"id": r["id"], "choice": "confirm"}}


def test_identify_offers_a_key_the_rules_name(case):
    ctx = suggest._ctx(case)
    pg = {**ctx["pages"][body(case, "Vale Holdings")], "infobox": [
        {"label": "LEI", "prop": "leiCode", "type": "string",
         "values": [{"value": "5493001KJTIIGC8Y1R12", "cites": [], "h": None}]}]}
    got = [s for s in suggest._graduate(pg, ctx) if s["rule"] == "identify"]
    assert got and got[0]["preview"]["candidates"][0]["key"] == "lei:5493001KJTIIGC8Y1R12" and got[0]["apply"] is None


def test_classify_is_a_fit_awaiting_yes_or_no(case):
    ctx = suggest._ctx(case)
    pg = ctx["pages"][body(case, "Ann Lee")]
    ctx["archetypes"] = {pg["body"]: [{"id": "diplomat", "label": "Diplomat", "score": 80, "met": ["name says envoy"]}]}
    try:
        s = next(x for x in suggest._graduate(pg, ctx) if x["rule"] == "classify")
    finally:
        ctx["archetypes"] = None
    assert s["label"] == "Classify" and "Diplomat" in s["tip"] and s["apply"]["args"]["choice"] == "yes"


def test_an_archives_own_rule_file_replaces_the_shipped_one(case, tmp_path):
    copy = tmp_path / "c"
    shutil.copytree(case, copy)
    (copy / layout.RULES_DIR / "casts.yaml").write_text(
        "locate: {from: [Person.birthPlace], to: Place, lookup: [universe]}\n", encoding="utf-8")
    assert "locate" not in rules(copy, "Bo Grant")                                         # register no longer a lookup
    assert set(suggest.casts(copy)) == {"locate"}


def test_suggestions_never_touch_the_network(case, monkeypatch, demos):
    def refuse(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    for b in suggest._ctx(case)["pages"]:
        suggest.suggestions(case, b)
    for a in ("demo-pollard", "mapsaud"):
        pages = suggest._ctx(demos / a)["pages"]
        for b in list(pages)[:60]:
            suggest.suggestions(demos / a, b)


def test_demo_pollard(demos):
    root = demos / "demo-pollard"
    pages = suggest._ctx(root)["pages"]
    by = {p["title"]: b for b, p in pages.items()}
    got = {s["rule"] for s in suggest.suggestions(root, by["Jonathan Jay Pollard"])}
    assert "locate" not in got                                                            # linked at birth
    has_q = any(k.get("ns") == "wikidata" for k in pages[by["Jonathan Jay Pollard"]].get("keys") or ())
    assert ("wikidata" if has_q else "wikidata-find") in got and ("wikidata-find" if has_q else "wikidata") not in got
    assert "wikipedia" in {s["rule"] for s in suggest.suggestions(root, by["Suitland, Maryland"])}
    for b in pages:
        for s in suggest.suggestions(root, b):
            assert s["tab"] in suggest.TABS and s["id"] and s["icon"] and s["tip"].endswith(".") and s["label"] in LABELS


def test_real_register_demo_mapsaud_locates(demos):
    if not real_register_installed():
        pytest.skip("the local register is not installed on this machine")
    root = demos / "mapsaud"
    pages = suggest._ctx(root)["pages"]
    by = {p["title"]: b for b, p in pages.items()}
    assert "locate" in {s["rule"] for s in suggest.suggestions(root, by["Abdullah bin Bandar"])}


def test_demo_mapsaud(demos):
    root = demos / "mapsaud"
    pages = suggest._ctx(root)["pages"]
    by = {p["title"]: b for b, p in pages.items()}
    # the demo is the owner's live archive: an entry matched to Wikidata (a Q key) is offered Compare, one not yet matched Find
    got = {s["rule"] for s in suggest.suggestions(root, by["Alwaleed bin Talal"])}
    has_q = any(k.get("ns") == "wikidata" for k in pages[by["Alwaleed bin Talal"]].get("keys") or ())
    assert "wikipedia" in got and ("wikidata" if has_q else "wikidata-find") in got and ("wikidata-find" if has_q else "wikidata") not in got
    assert "merge" in {s["rule"] for s in suggest.suggestions(root, by["Ma'aden Wa'ad Al Shamal Phosphate"])}


def test_dismissal_hides_it_and_is_a_decision_line(tmp_path, demos):
    copy = tmp_path / "pollard"
    shutil.copytree(demos / "demo-pollard", copy)
    b = next(b for b, p in suggest._ctx(copy)["pages"].items() if p["title"] == "Jonathan Jay Pollard")
    before = [s["id"] for s in suggest.suggestions(copy, b)]
    assert "wkd" in before
    out = suggest.dismiss(copy, b, "wkd")
    assert [s["id"] for s in suggest.suggestions(copy, b)] == [i for i in before if i != "wkd"]
    assert out["key"] == f"sug-{b}.wkd" and vd.load(copy)[0][out["key"]] == "rejected"
    assert out["key"] in (copy / layout.VERDICTS).read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="not a suggestion"):
        suggest.dismiss(copy, b, "wkf")
    assert cli(["build", str(copy)]) == 0                                                  # a build accepts the line
    assert "wikidata" not in {s["rule"] for s in suggest.suggestions(copy, b)}


def test_probes_keep_the_raw_answer_and_work_offline(case, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    ann = body(case, "Ann Lee")

    def snak(v, kind="wikibase-entityid"):
        return {"mainsnak": {"snaktype": "value", "datavalue": {
            "type": kind, "value": {"id": v} if kind == "wikibase-entityid" else v}}, "rank": "normal"}
    items = {"Q42": {"id": "Q42", "labels": {"en": {"language": "en", "value": "Ann Lee"}}, "descriptions": {},
                     "claims": {"P31": [snak("Q5")],
                                "P569": [snak({"time": "+1952-03-11T00:00:00Z", "precision": 11}, "time")]}},
             "Q5": {"id": "Q5", "labels": {"en": {"language": "en", "value": "human"}}, "descriptions": {}, "claims": {}}}
    calls = []
    text = "Ann Lee (born 1952) is an invented person, used here only to test the lead of an article.\nShe has more."
    fetchers = {"wikidata": lambda page, req: calls.append(1) or {"qid": "Q42", "items": items},
                "wikidata.P18": lambda page, req: {"qid": "Q42", "file": "Ann Lee.jpg", "licence": "CC BY-SA 4.0"},
                "wikipedia.lead": lambda page, req: {"url": WP, "title": "Ann Lee", "rev": "1234", "extract": text,
                                                     "type": "standard"}}
    got = suggest.probe(case, ann, "wikidata", fetchers=fetchers)
    assert {"property": "birthDate", "now": None, "value": "1952-03-11", "reference": None} in got["mapped"]["diff"]
    kept = case / layout.CACHE_DIR / "probes" / "wikidata" / f"{ann}.json"
    assert json.loads(kept.read_text(encoding="utf-8"))["raw"]["qid"] == "Q42" and got["request"]["title"] == "Ann Lee"
    again = suggest.probe(case, ann, "wikidata", fetchers={"wikidata": refuse})              # from the kept answer
    assert again["mapped"] == got["mapped"] and calls == [1]
    assert suggest.apply(case, ann, "wkd") == {"tool": "wikidata_import", "args": {"qid": "Q42", "properties": ["birthDate"]}}
    assert suggest.apply(case, ann, "wkd", {"rows": []})["args"]["properties"] == []
    pt = suggest.probe(case, ann, "commons", fetchers=fetchers)["mapped"]
    assert pt["licence"] == "CC BY-SA 4.0" and "Special:FilePath/Ann_Lee.jpg" in pt["download"]
    plan = suggest.apply(case, ann, "cmn")
    assert plan["tool"] == "portrait_import" and plan["args"]["body"] == ann and plan["args"]["record"]
    assert "Special:FilePath/Ann_Lee.jpg" in plan["args"]["download"] and plan["args"]["licence"] == "CC BY-SA 4.0"
    lead = suggest.probe(case, ann, "wikipedia", fetchers=fetchers)["mapped"]
    assert lead["lead"].startswith("Ann Lee (born 1952)") and "more" not in lead["lead"]
    assert (lead["title"], lead["rev"], lead["licence"]) == ("Ann Lee", "1234", "CC BY-SA 4.0")
    assert suggest.apply(case, ann, "wkp") == {"tool": "article_import", "args": {
        "body": ann, "url": WP, "title": "Ann Lee", "rev": "1234", "text": lead["lead"]}}
    with pytest.raises(SystemExit, match="does not meet"):
        suggest.probe(case, body(case, "Bo Grant"), "wikidata", fetchers=fetchers)


# ---- applying: Lead, Compare, Resource -------------------------------------------------------------------------

def test_the_lead_is_wikipedias_own_summary_never_infobox_wikitext(case, monkeypatch):
    pytest.importorskip("hydra_mcp")
    from hydra.api import sources
    asked = []
    summary = {"title": "Ann Lee", "revision": "98765", "type": "standard", "extract": "Ann Lee (born 1952) is a person.\nMore.",
               "content_urls": {"desktop": {"page": WP}}}
    monkeypatch.setattr(sources, "_get", lambda url: asked.append(url) or (json.dumps(summary).encode(), url))
    page = suggest._ctx(case)["pages"][body(case, "Ann Lee")]
    raw = suggest._src_lead(page, {"root": str(case)})
    assert asked == ["https://en.wikipedia.org/api/rest_v1/page/summary/Ann_Lee"] and raw["rev"] == "98765"
    m = suggest._map_lead(case, page, raw)
    assert m["lead"] == "Ann Lee (born 1952) is a person." and m["licence"] == "CC BY-SA 4.0"
    assert suggest._map_lead(case, page, {**raw, "type": "disambiguation"})["lead"] is None


def test_applying_a_lead_keeps_the_article_and_writes_an_imported_section(case, tmp_path, monkeypatch):
    pytest.importorskip("hydra_mcp")
    from hydra.records import articles
    from hydra.api import sources
    copy = tmp_path / "c"
    shutil.copytree(case, copy)
    ann = body(copy, "Ann Lee")
    kept = []
    monkeypatch.setattr(sources, "fetch", lambda root, url: kept.append(url) or {"source_id": "doc-ann-lee"})
    args = {"body": ann, "url": WP, "title": "Ann Lee", "rev": "1234", "text": "Ann Lee (born 1952) is a person."}
    out = suggest.run(copy, "article_import", args)
    assert kept == [WP] and out["section"]["from"] == "enwiki:Ann_Lee@1234" and out["section"]["licence"] == "CC BY-SA 4.0"
    (sec,) = articles.load(copy, ann)
    assert articles.is_imported(sec) and sec["heading"] == "Lead" and sec["text"].startswith("Ann Lee (born 1952)")
    suggest.run(copy, "article_import", {**args, "rev": "2000", "text": "A newer lead."})            # the same article again
    (sec,) = articles.load(copy, ann)
    assert sec["from"] == "enwiki:Ann_Lee@2000" and sec["text"] == "A newer lead."


def test_compare_imports_only_the_ticked_properties_into_one_wikidata_collection(case, tmp_path, monkeypatch):
    from hydra.wikidata import api, collect
    copy = tmp_path / "c"
    shutil.copytree(case, copy)
    snak = lambda v, kind="wikibase-entityid": {"mainsnak": {"snaktype": "value", "datavalue": {
        "type": kind, "value": {"id": v} if kind == "wikibase-entityid" else v}}, "rank": "normal"}
    item = lambda q, name, claims: {"id": q, "labels": {"en": {"language": "en", "value": name}}, "descriptions": {}, "claims": claims}
    items = {"Q42": item("Q42", "Ann Lee", {"P31": [snak("Q5")], "P21": [snak("Q6581072")],
                                            "P569": [snak({"time": "+1952-03-11T00:00:00Z", "precision": 11}, "time")]}),
             "Q43": item("Q43", "Bo Grant", {"P31": [snak("Q5")],
                                             "P569": [snak({"time": "+1960-01-01T00:00:00Z", "precision": 11}, "time")]}),
             "Q5": item("Q5", "human", {}), "Q6581072": item("Q6581072", "female", {})}
    monkeypatch.setattr(api, "fetch", lambda qids, cache, refs=True: dict(items))
    out = collect.import_properties(copy, "Q42", ["birthDate"])
    assert out["collection"] == "wikidata" and out["properties"] == ["birthDate"]
    collect.import_properties(copy, "Q43", ["birthDate"])
    f = copy / "collections" / "wikidata.json"
    recs = json.loads(f.read_text(encoding="utf-8"))
    assert sorted(r["id"] for r in recs) == ["Q42", "Q42-wikidata", "Q43", "Q43-wikidata"] and not list((copy / "collections").glob("wikidata-*"))
    src = next(r for r in recs if r["id"] == "Q42-wikidata")["properties"]            # cited as a source, not a bare link
    assert src["title"] == ["Wikidata: Ann Lee (Q42)"] and src["sourceUrl"] == ["https://www.wikidata.org/wiki/Q42"]
    assert next(r for r in recs if r["id"] == "Q42")["properties"]["sources"] == ["Q42-wikidata"]
    assert "sourceUrl" not in next(r for r in recs if r["id"] == "Q42")["properties"]
    assert yaml.safe_load((copy / "hydra.yaml").read_text(encoding="utf-8"))["collections"]["wikidata"]["title"] == "Wikidata"
    q42 = next(r for r in recs if r["id"] == "Q42")["properties"]
    assert q42["birthDate"] == ["1952-03-11"] and "gender" not in q42 and q42["upstream"] == ["wikidata:Q42"]
    collect.import_properties(copy, "Q42", ["gender"])                                       # later: another property, same record
    q42 = next(r for r in json.loads(f.read_text(encoding="utf-8")) if r["id"] == "Q42")["properties"]
    assert q42["birthDate"] == ["1952-03-11"] and q42["gender"]


def test_compare_import_keeps_the_entrys_own_title(case, tmp_path, monkeypatch):
    from hydra.wikidata import api
    copy = tmp_path / "t"
    shutil.copytree(case, copy)
    items = {"Q42": {"id": "Q42", "labels": {"en": {"language": "en", "value": "Annabel Q. Lee"}}, "descriptions": {},
                     "claims": {"P31": [{"mainsnak": {"snaktype": "value", "datavalue": {"type": "wikibase-entityid",
                                                                                         "value": {"id": "Q5"}}}, "rank": "normal"}],
                                "P569": [{"mainsnak": {"snaktype": "value", "datavalue": {"type": "time", "value": {
                                    "time": "+1952-03-11T00:00:00Z", "precision": 11}}}, "rank": "normal"}]}},
             "Q5": {"id": "Q5", "labels": {"en": {"language": "en", "value": "human"}}, "descriptions": {}, "claims": {}}}
    monkeypatch.setattr(api, "fetch", lambda qids, cache, refs=True: dict(items))
    ann = body(copy, "Ann Lee")
    from hydra.universe import review
    review.publish_one(copy, ann)                                                          # as the panel does before a write
    suggest.run(copy, "wikidata_import", {"qid": "Q42", "properties": ["birthDate"]})
    from hydra.universe import build as ubuild
    ubuild.build(copy)
    suggest._CACHE.clear()
    page = suggest._ctx(copy)["pages"][ann]
    assert page["title"] == "Ann Lee" and "Annabel Q. Lee" in page["aliases"]


def test_resource_keeps_each_reference_and_swaps_it_in_when_it_states_the_fact(case, monkeypatch):
    from hydra.api import sources
    from hydra.api import edits as agent          # suggest calls hydra.api.edits.swap_source (I2c)
    ann = body(case, "Ann Lee")
    recs = [{"collection": "case", "record": "ann", "url": WP, "quote": "Ann Lee was born in 1952.",
             "refs": [{"url": "https://news.example/a", "title": "Born", "publisher": "News", "date": "2001"}]},
            {"collection": "case", "record": "bo", "url": WP, "quote": "Bo chaired Vale.", "refs": []},
            {"collection": "case", "record": "cy", "url": WP, "quote": "Cy cooks.",
             "refs": [{"url": "https://news.example/c", "title": "Cook"}]}]
    ctx = suggest._ctx(case)
    monkeypatch.setitem(ctx, "wiki", {ann: {"wikipedia_only": 3, "citations": 3, "records": recs}})
    monkeypatch.setitem(ctx, "built", {})
    got = suggest.probe(case, ann, "footnotes", fetchers={"wikipedia.footnotes": lambda page, req: {"records": recs}}, refresh=True)
    ctx = suggest._ctx(case)                            # the probe published Ann's H: the pages, and the context, are read anew
    monkeypatch.setitem(ctx, "wiki", {ann: {"wikipedia_only": 3, "citations": 3, "records": recs}})
    monkeypatch.setitem(ctx, "built", {})
    assert len(suggest.apply(case, ann, "ftn")["args"]["swaps"]) == 2                  # the one with no reference is not offered
    plan = suggest.apply(case, ann, "ftn", {"rows": [0]})
    assert plan["tool"] == "swap_wikipedia_refs" and plan["args"]["swaps"] == [
        {"collection": "case", "record": "ann", "url": "https://news.example/a", "quote": "Ann Lee was born in 1952."}]
    texts = {"https://news.example/a": "Ann Lee was born in 1952. The paper says so.", "https://news.example/c": "Nothing here."}
    monkeypatch.setattr(sources, "page", lambda url: {"text": texts[url]})
    monkeypatch.setattr(sources, "fetch", lambda root, url: {"source_id": "doc-" + url[-1]})
    swapped = []
    monkeypatch.setattr(agent, "swap_source", lambda root, c, r, src, q, confirm: swapped.append((c, r, src, q, confirm)))
    out = suggest.run(case, "swap_wikipedia_refs", suggest.apply(case, ann, "ftn")["args"])
    assert swapped == [("case", "ann", "doc-a", "Ann Lee was born in 1952.", True)]
    assert [x["record"] for x in out["swapped"]] == ["ann"] and out["skipped"][0]["record"] == "cy"
    assert got["mapped"]["records"][0]["refs"][0]["title"] == "Born"


# ---- Locate on a machine without the fine register ----------------------------------------------------------------

def _layer(tmp, name, feats):
    import gzip
    doc = {"type": "FeatureCollection", "attribution": "t", "licence": "t", "features": feats}
    (tmp / f"{name}.json.gz").write_bytes(gzip.compress(json.dumps(doc).encode()))


def _poly(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def test_match_falls_back_to_the_critical_layers_without_the_fine_register(tmp_path):
    from hydra.geo import register
    adm0 = {"properties": {"key": "iso3166:WL", "keys": ["iso3166:WL"], "name": "Westland", "alt": [], "codes": ["WL"],
                           "level": "adm0", "placeType": "country"}, "geometry": _poly(0, 0, 10, 10)}
    _layer(tmp_path, "adm0", [adm0])
    reg = register.Store(tmp_path, packaged=tmp_path / "none")
    assert reg.match("Westland")[0]["key"] == "iso3166:WL"                                  # the shipped adm0 alone
    assert reg.match("Seaton", "iso3166:WL") == []                                           # no error, nothing to offer
    with pytest.raises(register.RegisterError, match="boundaries layer"):
        reg.match("Seaton", "iso3166:WL", "adm1")
    _layer(tmp_path, "admin1", [{"properties": {"key": "iso3166:WL-N", "keys": ["iso3166:WL-N"], "name": "Northshire", "alt": [],
                                                "level": "adm1", "within": ["iso3166:WL"]}, "geometry": _poly(0, 5, 10, 10)}])
    _layer(tmp_path, "cities", [{"properties": {"key": "geonames:1", "keys": ["geonames:1"], "name": "Seaton", "alt": [],
                                                "level": "settlement", "population": 40000, "within": ["iso3166:WL"]},
                                 "geometry": {"type": "Point", "coordinates": [2, 2]}}])
    reg = register.Store(tmp_path, packaged=tmp_path / "none")
    assert [c["key"] for c in reg.match("Northshire", "iso3166:WL", "adm1")] == ["iso3166:WL-N"]
    assert [c["key"] for c in reg.match("Seaton", "iso3166:WL")] == ["geonames:1"]
    assert reg.match("Seaton", "iso3166:WL-N") == []                                         # outside that region's outline


def test_locate_is_not_offered_when_no_register_layer_is_installed(tmp_path, monkeypatch):
    from hydra.geo import register
    monkeypatch.setattr(register, "_STORE", register.Store(tmp_path / "empty", packaged=tmp_path / "none"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "empty"))
    assert suggest._places_for("Galveston, Texas", ["US"]) == [] and suggest._places_for("Galveston", ["US"]) == []


def test_portrait_downloads_once_keeps_the_credit_and_pins_to_the_entry(case, monkeypatch):
    ann = body(case, "Ann Lee")
    seen = []
    monkeypatch.setattr(suggest, "_get_image", lambda url: seen.append(url) or (b"PNG fake", "image/png"))
    plan = {"body": ann, "record": suggest._record_id(suggest._page(case, ann)[1]), "title": "Ann Lee", "file": "Ann Lee.png",
            "download": "https://commons.wikimedia.org/wiki/Special:FilePath/Ann_Lee.png?width=800",
            "commons": "https://commons.wikimedia.org/wiki/File:Ann_Lee.png", "licence": "CC BY 4.0", "artist": "A. Photographer"}
    out = suggest.run(case, "portrait_import", plan)
    suggest.run(case, "portrait_import", plan)                                     # repeat: the kept file, no new download
    store = media.archive_store(case)
    (kept,) = store.list()                                                         # one object, by its hash
    assert seen == [plan["download"]] and out["image"] == f"media/{kept.name}"
    assert store.get(kept.key) == b"PNG fake" and store.credit(kept.key)["licence"] == "CC BY 4.0"
    hints = (case / layout.HINTS).read_text(encoding="utf-8")
    assert f"{{record: '{plan['record']}'}}" in hints and "titled" not in hints.split("hints:")[-1]
    assert suggest._page(case, ann)[1]["media"][0]["credit"]["artist"] == "A. Photographer"
    monkeypatch.setattr(suggest, "_get_image", lambda url: (_ for _ in ()).throw(SystemExit("hydra: not an image")))
    with pytest.raises(SystemExit):
        suggest._get_image("x")


def test_cast_writes_ids(tmp_path):
    """Appoint and Affiliate write the record ids of the two entries the person picked, never their titles: two
    Positions share the title "Deputy Minister", and the one picked is the one named. A candidate with no record
    in this archive is refused, as Resolve refuses it."""
    root = tmp_path / "ids"
    hinit.create(root, name="ids", prefix="ids", universe=True)
    recs = [P("d1", "Position", name="Deputy Minister", organization="Ministry of Works"),
            P("d2", "Position", name="Deputy Minister", organization="Ministry of Roads"),
            P("w", "PublicBody", name="Ministry of Works"), P("r", "PublicBody", name="Ministry of Roads"),
            P("v1", "Company", name="Vale Holdings"),
            P("ann", "Person", name="Ann Lee", position="Deputy Minister")]
    (root / "collections" / "ids.json").write_text(json.dumps(recs), encoding="utf-8")
    assert cli(["build", str(root)]) == 0 and cli(["universe", str(root), "build"]) == 0
    ann = body(root, "Ann Lee")
    got = suggest.cast(root, ann, "appoint", "Deputy Minister")
    assert sorted(c["record"] for c in got["candidates"]) == ["ids:d1", "ids:d2"]
    for n, c in enumerate(got["candidates"]):
        s = next(x for x in of(root, "Ann Lee") if x["rule"] == "appoint")
        plan = suggest.apply(root, ann, s["id"], {"candidate": n})
        assert plan["args"]["records"] == [{"schema": "Occupancy", "properties": {"holder": ["ids:ann"], "post": [c["record"]]}}]
    aff = suggest.cast(root, ann, "affiliate", "Vale Holdings")
    assert aff["apply"]["args"]["records"] == [{"schema": "Employment", "properties": {"employee": ["ids:ann"],
                                                                                       "employer": ["ids:v1"]}}]
    page = suggest._ctx(root)["pages"][ann]
    far = {**got["candidates"][0], "source": "universe", "record": None}
    for rule in ("appoint", "affiliate"):
        plan = suggest._cast_apply(page, rule, suggest.casts(root)[rule], "position", "Deputy Minister", far)
        assert plan["tool"] is None and "universe" in plan["note"]
