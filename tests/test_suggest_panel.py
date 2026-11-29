"""The Suggestions panel (design D2, mock-up B2): when the strip is drawn, the routes behind it, and the review list.

The engine is tested in test_suggest.py; this checks the page: a live, writable server draws the strip when the
entry has suggestions and never otherwise (never in a static export, never on a read-only server, nothing for an
entry with none); the cast is the engine's, shown as lines; Apply and Dismiss are POSTs that pass the same host and
header checks as the other writes. Writes go to copies."""
import http.client
import json
import shutil
import threading

import pytest

from hydra.enrich import suggest
from hydra.archive import layout
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.look import assets
from hydra.wiki.views import pagectx
from hydra.wiki.pages import reviewqueue
from hydra.wiki.labels import suggestview
from test_suggest import REGISTER, body, case, register  # noqa: F401  (the fixtures)


@pytest.fixture()
def copy(case, tmp_path):
    out = tmp_path / "case"
    shutil.copytree(case, out)
    return out


def wiki_for(root, writable=True):
    w = site.Wiki(root)
    w.writable = writable
    return w


def band(w, title, static=False):
    b = body(w.root, title)
    L = Links(static=static)
    return suggestview.action_band(w.pages[b], pagectx.Ctx(w, L, w.pages[b]))


def test_the_strip_is_live_and_writable_only(case):
    w = wiki_for(case)
    got = band(w, "Ann Lee")
    assert "data-sg-root" in got and "class=strip" in got and "hydra-asset:suggest.js" in got
    assert band(w, "Ann Lee", static=True) == ""                                   # never in a static export
    assert band(wiki_for(case, writable=False), "Ann Lee") == ""                  # a read-only server cannot apply
    assert "Suggestions" not in site.Wiki(case).render_page(Links(static=True), body(case, "Ann Lee"))


def test_an_entry_with_nothing_to_suggest_still_has_its_three_tabs(case, monkeypatch):
    w = wiki_for(case)
    monkeypatch.setattr(suggestview, "items_state", lambda root, b, defer=False: ([], False))      # what the band asks
    got = band(w, "Ann Lee")
    assert all(f"data-tab='{t}' aria-selected=false title" in got for t in ("graduate", "enrich"))
    assert "aria-selected=false disabled" not in got and "class=row" not in got and "class=sg-reset" in got        # tabs open; nothing listed; Reset is there
    monkeypatch.setattr(suggestview, "items_state", lambda root, b, defer=False: (_ for _ in ()).throw(SystemExit("no build")))
    assert band(w, "Ann Lee") == ""                                                  # an unbuilt archive draws nothing


def test_one_icon_per_tab_with_its_count_and_a_row_per_suggestion(case):
    w = wiki_for(case)
    found = suggestview.items(case, body(case, "Ann Lee"))
    got = band(w, "Ann Lee")
    for tab in ("graduate", "enrich"):
        n = sum(1 for x in found if x["tab"] == tab)
        assert (f"data-tab='{tab}'" in got) and (f"<span class=dot>{n}</span>" in got if n else f"data-tab='{tab}' aria-selected=false disabled" not in got)
    assert got.count("class=row") == len(found)
    for x in found:
        assert f"data-sg='{x['id']}'" in got and f"<b>{x['label']}</b>" in got
    assert "title='" in got and "class=cast hidden" in got                          # the tooltip; the cast fills on a click
    assert "sg-chat-btn" not in got and "sg-sep" not in got                       # AR-chat: the chat is its own circle (act.js), not in the pill


def test_rows_carry_a_one_verb_label_and_a_quiet_note(case):
    found = {x["rule"]: x for x in suggestview.items(case, body(case, "Bo Grant"))}
    assert found["locate"]["label"] == "Locate" and found["locate"]["note"] == "Galveston, Texas"
    assert found["wikidata-find"]["note"] == "Wikidata" and found["locate"]["tip"].startswith("Place of birth")        # the field in words, not its code name


def test_locate_cast_is_a_before_after_line_with_the_link(case):
    s = next(x for x in suggest.suggestions(case, body(case, "Bo Grant")) if x["rule"] == "locate")
    got = suggestview.view(case, body(case, "Bo Grant"), s["id"])
    assert "Galveston, Texas" in got["html"] and "kindchip" in got["html"] and "geonames:4692883" in got["html"]
    assert "<div class=ref>Born</div>" not in got["html"] and "geo link" not in got["html"]   # AQ1 (owner): no role word under a place (the row's field says it)
    assert ">Place of birth<" in got["html"] and got["apply"] == {"label": "Locate", "enabled": True, "reason": "", "ticks": 0, "radios": 0}


def test_match_lists_candidates_as_radios_and_names_the_key_write(case):
    bo = body(case, "Bo Grant")
    s = next(x for x in suggest.suggestions(case, bo) if x["rule"] == "wikidata-find")
    asked = []
    hits = [{"qid": "Q1", "label": "Bo Grant", "description": "a person"},
            {"qid": "Q2", "label": "Bo Grant", "description": "a namesake"}]
    fetchers = {"wikidata.search": lambda page, req: asked.append(req.get("query")) or {
        "query": req.get("query") or "Bo Grant", "hits": hits}}
    suggest.probe(case, bo, "wikidata-find", fetchers=fetchers)                          # kept, so the view asks nothing
    got = suggestview.view(case, bo, s["id"])
    assert got["html"].count("type=radio") == 2 and "wikidata.org/wiki/Q2" in got["html"] and "a namesake" in got["html"] and "name=q value='Bo Grant'" in got["html"]
    assert got["apply"] == {"label": "Match", "enabled": True, "reason": "", "ticks": 0, "radios": 2}
    assert suggest.apply(case, bo, s["id"], {"candidate": 1}) == {
        "tool": "pin_upstream", "args": {"collection": "case", "record": "bo", "h": "wikidata:Q2"}}
    typed = suggest.probe(case, bo, "wikidata-find", fetchers=fetchers, query="  Bo   Grant Jr ")
    assert asked[-1] == "Bo Grant Jr" and typed["request"]["query"] == "Bo Grant Jr" and typed["raw"]["query"] == "Bo Grant Jr"
    assert suggest.probe(case, bo, "wikidata-find", fetchers={"wikidata.search": None})["raw"]["query"] == "Bo Grant Jr"


def test_match_searches_wikidata_by_name_context_and_type(case, monkeypatch):
    from hydra.wikidata import api
    asked = []

    def get(params):
        asked.append(params)
        if params["action"] == "query":
            return {"query": {"search": [{"title": "Q9"}, {"title": "Property:P1"}]}}
        return {"search": [{"id": "Q9", "label": "Ann Lee", "description": "dup"}, {"id": "Q8", "label": "Ann", "description": "x"}]}
    monkeypatch.setattr(api, "_get", get)
    monkeypatch.setattr(api, "_entities", lambda ids, props: {"Q9": {"labels": {"en": {"value": "Ann Lee"}},
                                                                     "descriptions": {"en": {"value": "prime minister"}}}})
    ann = body(case, "Ann Lee")
    page = suggest._ctx(case)["pages"][ann]
    raw = suggest._src_search(page, {"root": str(case)})
    full = next(p for p in asked if p["action"] == "query")
    assert full["srsearch"].startswith("Ann Lee ") and full["srsearch"].endswith("haswbstatement:P31=Q5")
    assert raw["query"] == full["srsearch"].removesuffix(" haswbstatement:P31=Q5")
    assert [h["qid"] for h in raw["hits"]] == ["Q9", "Q8"] and raw["hits"][0]["description"] == "prime minister"
    assert next(p for p in asked if p["action"] == "wbsearchentities")["search"] == "Ann Lee"
    asked.clear()
    assert suggest._src_search(page, {"root": str(case), "query": "Ann Lee Atlantis"})["query"] == "Ann Lee Atlantis"
    assert asked[0]["srsearch"].startswith("Ann Lee Atlantis ") and asked[1]["search"] == "Ann Lee Atlantis"


def test_match_context_is_only_what_the_archive_states(case):
    ctx = suggest._ctx(case)
    assert suggest._context(ctx["pages"][body(case, "Cy Moss")], ctx) == []          # no position linked, nothing to add
    assert all(isinstance(w, str) for w in suggest._context(ctx["pages"][body(case, "Ann Lee")], ctx))


def test_compare_shows_a_tick_per_field(case):
    ann = body(case, "Ann Lee")
    snak = lambda v, kind="wikibase-entityid": {"mainsnak": {"snaktype": "value", "datavalue": {
        "type": kind, "value": {"id": v} if kind == "wikibase-entityid" else v}}, "rank": "normal"}
    items = {"Q42": {"id": "Q42", "labels": {"en": {"language": "en", "value": "Ann Lee"}}, "descriptions": {},
                     "claims": {"P31": [snak("Q5")], "P569": [snak({"time": "+1952-03-11T00:00:00Z", "precision": 11}, "time")]}},
             "Q5": {"id": "Q5", "labels": {"en": {"language": "en", "value": "human"}}, "descriptions": {}, "claims": {}}}
    suggest.probe(case, ann, "wikidata", fetchers={"wikidata": lambda page, req: {"qid": "Q42", "items": items}})
    got = suggestview.view(case, ann, "wkd")
    assert "type=checkbox" in got["html"] and "March 11, 1952" in got["html"]
    assert got["apply"]["label"] == "Add {n} to page" and got["apply"]["ticks"] == got["html"].count("type=checkbox") >= 1


# ---- the routes -----------------------------------------------------------------------------------------------

class Live:
    def __init__(self, root, writable=True):
        self.httpd, self.wiki = site.serve(root, 0, writable=writable)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def call(self, method, path, data=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        h = {"Content-Type": "application/json", **(headers or {})}
        c.request(method, path, json.dumps(data) if data is not None else None, h)
        r = c.getresponse()
        raw = r.read()
        return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)

    def post(self, route, data, ok=True):
        return self.call("POST", route, data, {"X-Hydra-Review": "1"} if ok else {})

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def live(copy):
    s = Live(copy)
    yield s
    s.stop()


def test_the_list_route_and_the_page_agree(live, copy):
    b = body(copy, "Bo Grant")
    code, got = live.call("GET", f"/suggest/{b}.json")
    assert code == 200 and {x["rule"] for x in got["items"]} >= {"locate", "wikidata-find"}
    assert live.call("GET", "/suggest/nope.json")[0] == 404
    code, page = live.call("GET", f"/e/{b}")                     # the page does not wait for its pill: act.js fetches the band
    assert code == 200 and b"data-sg-root" not in page and b"id=act-entry" in page
    code, got = live.call("GET", f"/suggest/{b}.band")
    assert code == 200 and b"data-sg-root" in got and b"class=strip" in got


def test_the_band_route_serves_the_pill_for_a_chart(live, copy):
    b = body(copy, "Bo Grant")
    code, got = live.call("GET", f"/suggest/{b}.band")
    assert code == 200 and b"data-sg-root" in got and b"act-pill" in got and b"sg-rename" in got
    assert live.call("GET", "/suggest/nope.band")[0] == 404


def test_posts_need_the_header_the_host_and_a_known_entry(live, copy):
    b = body(copy, "Bo Grant")
    for route in ("/suggest/cast", "/suggest/apply", "/suggest/dismiss"):
        assert live.post(route, {"body": b, "id": "wkf"}, ok=False)[0] == 403          # no X-Hydra-Review
        assert live.call("POST", route, {"body": b, "id": "wkf"},
                         {"X-Hydra-Review": "1", "Host": "evil.example"})[0] == 403
        assert live.post(route, {"body": "nope", "id": "x"})[0] == 400
        assert live.post(route, {"body": b, "id": "not-a-suggestion"})[0] == 400
    ro = Live(copy, writable=False)
    try:
        assert ro.post("/suggest/dismiss", {"body": b, "id": "wkf"})[0] == 403
        assert ro.call("GET", f"/suggest/{b}.json")[0] == 404
    finally:
        ro.stop()


def test_cast_route_returns_the_lines_and_the_apply_state(live, copy):
    b = body(copy, "Bo Grant")
    s = next(x for x in suggest.suggestions(copy, b) if x["rule"] == "locate")
    code, got = live.post("/suggest/cast", {"body": b, "id": s["id"]})
    assert code == 200 and got["ok"] and "Galveston" in got["html"] and got["apply"]["enabled"]


def test_dismiss_writes_the_decision_and_the_page_stops_offering_it(live, copy):
    b = body(copy, "Bo Grant")
    code, got = live.post("/suggest/dismiss", {"body": b, "id": "wkf"})
    assert code == 200 and got["ok"]
    key = f"sug-{b}.wkf"
    assert key in (copy / layout.VERDICTS).read_text(encoding="utf-8")
    assert "wikidata-find" not in {x["rule"] for x in live.call("GET", f"/suggest/{b}.json")[1]["items"]}
    assert b"data-sg='wkf'" not in live.call("GET", f"/e/{b}")[1]


def test_apply_runs_the_tool_the_engine_names_and_refuses_a_tick_less_compare(live, copy):
    pytest.importorskip("hydra_mcp")
    b = body(copy, "Ann Lee")
    assert live.post("/suggest/apply", {"body": b, "id": "wkd", "picks": {"rows": []}})[0] == 400
    s = next(x for x in suggest.suggestions(copy, b) if x["rule"] == "appoint")
    code, got = live.post("/suggest/apply", {"body": b, "id": s["id"], "picks": {"candidate": 0}})
    assert code == 200 and got["ok"]
    assert not any(x["id"] == s["id"] for x in suggest.suggestions(copy, b))              # written: no longer offered


# ---- review and settings --------------------------------------------------------------------------------------

def test_a_dismissal_is_listed_as_a_suggestion_not_as_other(copy):
    b = body(copy, "Bo Grant")
    suggest.dismiss(copy, b, "wkf")
    row = next(r for r in reviewqueue.decided(copy) if r["key"] == f"sug-{b}.wkf")
    assert row["g"] == "sug" and row["said"] == "Not wanted" and row["q"] == "Offer “Match” for Bo Grant?"
    assert reviewqueue.answer(copy, row["key"], "clear").startswith("Cleared")
    assert "wikidata-find" in {s["rule"] for s in suggest.suggestions(copy, b)}              # offered again
    with pytest.raises(ValueError):
        reviewqueue.answer(copy, f"sug-{b}.wkf", "confirm")


def test_settings_has_a_suggestions_row_per_reader(case):
    w = wiki_for(case)
    html = w.render_settings(Links(static=False))
    assert "data-key='hydra-suggestions'" in html and "data-default='1'" in html and ">Hidden<" in html
    assert ':root[data-suggestions="0"] .sg' in (assets.text("wiki.css"))


def test_lead_cast_quotes_the_article_with_its_revision_and_licence(case):
    ann = body(case, "Ann Lee")
    lead = {"url": "https://en.wikipedia.org/wiki/Ann_Lee", "title": "Ann Lee", "rev": "1234", "type": "standard",
            "extract": "Ann Lee (born 1952) is a person.\nMore."}
    suggest.probe(case, ann, "wikipedia", fetchers={"wikipedia.lead": lambda page, req: lead}, refresh=True)
    got = suggestview.view(case, ann, "wkp")
    assert "Ann Lee (born 1952) is a person." in got["html"] and "More." not in got["html"]
    assert "revision 1234" in got["html"] and "CC BY-SA 4.0" in got["html"] and got["apply"]["enabled"]


def test_resource_cast_ticks_each_fact_that_has_a_cited_reference(case, monkeypatch):
    ann = body(case, "Ann Lee")
    recs = [{"collection": "case", "record": "ann", "url": "u", "quote": "Ann Lee was born in 1952.",
             "refs": [{"url": "https://news.example/a", "title": "Born", "publisher": "News"}]},
            {"collection": "case", "record": "bo", "url": "u", "quote": "Bo chaired Vale.", "refs": []}]
    wiki = {ann: {"wikipedia_only": 2, "citations": 2, "records": recs}}

    def fake_wiki():                       # the context is read again after a build, so the patch is made on whichever one is current
        ctx = suggest._ctx(case)
        monkeypatch.setitem(ctx, "wiki", wiki)
        monkeypatch.setitem(ctx, "built", {})
    fake_wiki()
    suggest.probe(case, ann, "footnotes", fetchers={"wikipedia.footnotes": lambda page, req: {"records": recs}}, refresh=True)
    fake_wiki()                            # a fresh probe writes an H-table step (entities.keep), which rebuilds the catalog and the context with it
    got = suggestview.view(case, ann, "ftn")
    assert got["html"].count("type=checkbox") == 1 and "Born" in got["html"] and "no cited reference" in got["html"]
    assert got["apply"]["label"] == "Swap" and got["apply"]["ticks"] == 1 and got["apply"]["enabled"]


def test_match_names_a_candidate_by_the_label_or_alias_that_matched(case, monkeypatch):
    from hydra.wikidata import api

    def get(params):
        if params["action"] == "query":
            return {"query": {"search": [{"title": "Q7"}]}}
        return {"search": [{"id": "Q7", "label": "Isaac Shamir", "description": "7th Prime Minister",
                            "match": {"type": "label", "language": "mul", "text": "Yitzhak Shamir"}}]}
    monkeypatch.setattr(api, "_get", get)
    monkeypatch.setattr(api, "_entities", lambda ids, props: {"Q7": {
        "labels": {"en": {"value": "Isaac Shamir"}, "mul": {"value": "Yitzhak Shamir"}}, "descriptions": {},
        "aliases": {"en": [{"value": "Yitzhak Rosenberg"}]}}})
    page = suggest._ctx(case)["pages"][body(case, "Ann Lee")]
    hit = suggest._src_search(page, {"root": str(case), "query": "Yitzhak Shamir"})["hits"][0]
    assert hit["label"] == "Yitzhak Shamir" and hit["also"] == ["Isaac Shamir", "Yitzhak Rosenberg"]
    got = suggestview._probe_rows(case, page, {"rule": "wikidata-find"}, {"mapped": {"candidates": [hit, hit]}})[0][0]
    assert "<b>Yitzhak Shamir</b>" in got and "also Isaac Shamir, Yitzhak Rosenberg" in got and "7th Prime Minister" in got
