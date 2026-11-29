"""The Documents page (wiki/pages/documentspage.py, B70 slice 1): the kept sources by kind, and the Kept card."""
import json
import re

from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import documentspage
from tests.test_wiki import dynasty  # noqa: F401


def kept(tmp_path):
    """The dynasty archive with one kept web article, cited by two entries."""
    w = site.Wiki(dynasty(tmp_path))
    bodies = {p["title"]: b for b, p in w.pages.items()}
    w.pages["evidence"] = {
        "body": "evidence", "title": "Saved evidence", "schema": "Article", "h": "H-p0-4m1qk4kqbtm9",
        "infobox": [{"prop": k, "values": [{"value": v}]} for k, v in
                    (("sourceUrl", "https://publisher.example/evidence"), ("publisher", "Example publisher"),
                     ("author", "A. Writer"), ("publishedAt", "2025-03-04"), ("fileName", "evidence.txt"),
                     ("fileSize", "5942"), ("retrievedAt", "2025-01-01"))],
    }
    cite = {"member": "self", "record": "one-record", "urls": [], "docs": [{"h": "evidence", "title": "Saved evidence"}], "quote": "A note."}
    for title in ("Old King", "The Queen"):
        w.pages[bodies[title]]["citations"].append({**cite, "n": len(w.pages[bodies[title]]["citations"]) + 1})
    return w


def test_the_list_holds_kept_sources_by_kind_with_a_card_each(tmp_path):
    w = kept(tmp_path)
    m = documentspage.model(w, Links(static=False))
    d = next(d for d in m["docs"] if d["b"] == "evidence")
    assert d["k"] == "web" and d["n"] == 1 and d["site"] == "publisher.example" and d["date"] == "4 Mar 2025"
    for fact in ("Web page", "evidence.txt", "TXT", "5.8 KB", "1 Jan 2025", "H-P0-4m1qk4kqbtm9"):
        assert fact in d["card"]
    assert not d["cat"] and "A. Writer" not in d["card"]                      # no catalogue fields: the plain Local facts
    assert all(x["b"] in w.pages and x["card"].startswith("<section class=src-card>") for x in m["docs"])
    assert {x["k"] for x in m["docs"]} == {k for k, _, _ in m["kinds"]}          # a kind button only for a kind that is there


def test_the_page_is_live_in_the_nav_and_never_leaks_markup(tmp_path):
    w = kept(tmp_path)
    w.pages["evidence"]["infobox"][0]["values"][0]["value"] = "javascript:alert(1)"
    w.pages["evidence"]["title"] = "</script><img src=x onerror=alert(1)>"
    html = w.render_documents(Links(static=False))
    assert "href='/documents'" in html and "Planned: a page for each kept source" not in html
    assert "<h1>Documents</h1>" in html and "dc-wrap" in html and "data-right-rail" in html and "documents.js" in html
    assert "</script><img" not in html
    data = json.loads(re.search(r"id=dc-data>(.*?)</script>", html, re.S).group(1))
    assert data["steps"] == ["Local", "Text", "Records", "Quoted", "Review"]
    assert all(not d["url"].startswith("javascript:") for d in data["docs"])


def test_catalogue_fields_make_the_card(tmp_path):
    w = kept(tmp_path)
    w.pages["evidence"]["infobox"] += [{"prop": "summary", "values": [{"value": "About oil."}]}, {"prop": "keywords", "values": [{"value": "Oil"}]}]
    d = next(d for d in documentspage.model(w, Links(static=False))["docs"] if d["b"] == "evidence")
    assert d["cat"] and "A. Writer" in d["card"] and "About oil." in d["card"] and "H-P0-4m1qk4kqbtm9" in d["card"]


def wikipedia(tmp_path, url="https://en.wikipedia.org/wiki/House_of_Saud"):
    w = kept(tmp_path)
    w.pages["evidence"]["infobox"][0]["values"][0]["value"] = url
    return w


PAGE = ("<div class=mw-parser-output><p>The <b>House of Saud</b> rules.</p>"
        "<div class='mw-heading mw-heading2'><h2>History</h2></div><p>Founded in <i>1744</i>.</p>"
        "<div class='mw-heading mw-heading3'><h3>Early</h3></div><p>Diriyah.</p>"
        "<div class='mw-heading mw-heading2'><h2>See also</h2></div>"
        "<div class='mw-heading mw-heading2'><h2>References</h2></div><ol class=references><li>A reference.</li></ol></div>")


def fake(seen, qid=""):
    def get(url):
        seen.append(url)
        return {"parse": {"title": "House of Saud", "revid": 77, "text": PAGE,
                          "properties": [{"name": "wikibase_item", "value": qid}] if qid else []}}
    return get


def test_a_wikipedia_source_has_no_card_and_nothing_is_fetched_on_open(tmp_path, monkeypatch):
    w = wikipedia(tmp_path)
    monkeypatch.setattr(documentspage.wikipull, "_get", lambda url: (_ for _ in ()).throw(AssertionError("fetched on open")))
    d = next(d for d in documentspage.model(w, Links(static=False))["docs"] if d["b"] == "evidence")
    assert d["wk"] == "wikipedia" and d["pull"] and d["card"] == "" and d["wp"] == ""
    assert "documents.js" in w.render_documents(Links(static=False))


def test_retrieve_keeps_the_article_and_draws_its_sections(tmp_path, monkeypatch):
    w = wikipedia(tmp_path)
    seen = []
    monkeypatch.setattr(documentspage.wikipull, "_get", fake(seen))
    out = documentspage.retrieve(w, "evidence")
    assert len(seen) == 1 and seen[0].startswith("https://en.wikipedia.org/w/api.php?action=parse") and "House+of+Saud" in seen[0]
    assert "<h3" in out["html"] and "History" in out["html"] and "Founded in <em>1744</em>." in out["html"] and "revision 77" in out["html"]
    assert "See also" not in out["html"] and "References" not in out["html"]             # an empty section goes
    d = next(d for d in documentspage.model(w, Links(static=False))["docs"] if d["b"] == "evidence")
    assert d["wp"] == out["html"] and len(seen) == 1                                     # drawn from the kept copy, no second fetch


def test_retrieve_refuses_what_is_not_wikipedia_and_says_why_it_failed(tmp_path, monkeypatch):
    import pytest
    w = kept(tmp_path)
    with pytest.raises(documentspage.wikipull.Error):
        documentspage.retrieve(w, "evidence")
    w.pages["evidence"]["infobox"][0]["values"][0]["value"] = "https://en.wikipedia.org/wiki/House_of_Saud"
    monkeypatch.setattr(documentspage.wikipull, "_get", lambda url: {"error": {"code": "missingtitle"}})
    with pytest.raises(documentspage.wikipull.Error, match="no article"):
        documentspage.retrieve(w, "evidence")


def test_the_archive_app_button_comes_from_the_import_key_else_the_kind(monkeypatch):
    monkeypatch.setenv("HYDRA_ARCHIVEBOX_URL", "http://127.0.0.1:8000/")
    monkeypatch.setenv("HYDRA_CALIBRE_LIBRARY", "C:/Books/My Library")
    monkeypatch.delenv("HYDRA_VIDEO_URL", raising=False)
    app = documentspage.app_of
    assert app(["zotero:ABC123"], "web")["href"] == "zotero://select/library/items/ABC123"
    assert app(["zotero:g42/ABC123"], "article")["href"] == "zotero://select/groups/42/items/ABC123"
    assert app(["calibre:uuid-1/7"], "book")["href"] == "calibre://show-book/My_Library/7"
    assert app(["archivebox:1700000000.1"], "web")["href"] == "http://127.0.0.1:8000/archive/1700000000.1/index.html"
    assert app([], "article") == {"k": "zotero", "n": "Zotero", "href": "", "why": "Not in Zotero"}       # the kind names the app; no item
    assert app(["video:youtube:abc"], "video") == {"k": "tube", "n": "Tube Archivist", "href": "", "why": "No Tube Archivist address set"}
    monkeypatch.setenv("HYDRA_VIDEO_URL", "http://127.0.0.1:8946")
    assert app(["video:youtube:abc"], "video")["href"] == "http://127.0.0.1:8946/video/abc/"
    assert app([], "image")["href"] == "" and app([], "image")["why"] == "No photo app yet"
    assert app([], "report") == {}                                                                       # no app for the other kinds
    monkeypatch.delenv("HYDRA_CALIBRE_LIBRARY")
    monkeypatch.setattr(documentspage.libraryconf, "library_name", lambda: "")
    assert app(["calibre:uuid-1/7"], "book")["why"] == "No Calibre library set"


def test_documents_toolbar_assets_and_settings(tmp_path):
    w = kept(tmp_path)
    html = w.render_documents(Links(static=False))
    assert "offsite.js" in html and "documents.js" in html
    data = json.loads(re.search(r"id=dc-data>(.*?)</script>", html, re.S).group(1))
    assert "link" in data["icons"] and set(data["apps"]) == {"zotero", "calibre", "archivebox", "tube", "photo"}
    assert next(d for d in data["docs"] if d["b"] == "evidence")["app"]["k"] == "archivebox"
    settings = w.render_settings(Links(static=False))
    assert "<h2>Documents</h2>" in settings and "data-key='hydra-doc-link'" in settings and "data-key='hydra-doc-hl'" in settings
    from hydra.wiki.pages import uiprefs
    assert uiprefs.scope("hydra-doc-hl") == "machine" and uiprefs.scope("hydra-doc-link") == "machine"


def test_the_wikipedia_card_has_a_local_switch_only_when_exactly_one_entity_holds_the_articles_wikidata_key(tmp_path, monkeypatch):
    w = wikipedia(tmp_path)
    old_king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    queen = next(b for b, p in w.pages.items() if p["title"] == "The Queen")
    key = [{"ns": "wikidata", "key": "Q42", "label": "Wikidata", "declared": True}]
    kept_copy = {"format": 2, "title": "House of Saud", "url": "https://en.wikipedia.org/wiki/House_of_Saud", "revision": 1,
                 "retrieved": "2026-01-02", "text": "Hi.", "wikidata": "Q42",
                 "infobox": {"title": "House", "rows": [{"label": "Seat", "value": "[Riyadh](https://en.wikipedia.org/wiki/Riyadh)"}]}}
    monkeypatch.setattr(documentspage.wikipull, "stored", lambda root, b: kept_copy)
    drawn = lambda: next(d for d in documentspage.model(w, Links(static=False))["docs"] if d["b"] == "evidence")["wp"]
    assert "wpc-local" not in drawn() and "Seat" in drawn()                              # no entity holds the key: the Wikipedia card only
    w.pages[old_king]["keys"] = key
    assert "wpc-sw" not in drawn() and "wpc-local" in drawn() and "<table class=infobox>" in drawn() and "Old King" in drawn()
    w.pages[queen]["keys"] = key
    assert "wpc-local" not in drawn()                                                    # two hold it: none is chosen
    w.pages[old_king]["keys"] = w.pages[queen]["keys"] = []
    w.pages[queen]["title"] = "House of Saud"
    assert "wpc-local" not in drawn()                                                    # a name alone is not proof


def test_the_page_loads_the_card_script(tmp_path):
    assert "wpcard.js" in site.Wiki(dynasty(tmp_path)).render_documents(Links(static=False))


def test_a_background_retrieve_reports_steps_then_hands_over_the_article(tmp_path, monkeypatch):
    import time
    w = wikipedia(tmp_path)
    monkeypatch.setattr(documentspage.wikipull, "_get", fake([]))
    job = documentspage.start(w, "evidence")["job"]
    for _ in range(100):
        got = documentspage.poll(job)
        if got["state"] != "running":
            break
        time.sleep(0.05)
    assert got["state"] == "done" and "History" in got["html"]
    assert documentspage.poll("nope")["state"] == "failed"


def test_progress_tells_the_article_step_then_each_picture(tmp_path):
    from tests.test_wikipull import pictures_get, PNG
    told = []
    documentspage.wikipull.retrieve(tmp_path, "b1", "https://en.wikipedia.org/wiki/Al_Waleed", get=pictures_get([]),
                                    fetch=lambda u: PNG + u.encode(), progress=lambda d, t: told.append((d, t)))
    assert told[0] == (0, None) and told[1][0] == 1 and told[-1][0] == told[-1][1] and len({t for _, t in told[1:]}) == 1


def test_a_wikipedia_source_gets_the_app_and_photo_buttons(tmp_path):
    assert documentspage.app_of([], "wiki")["k"] == "archivebox" and documentspage.app_of([], "image")["k"] == "photo"


def test_a_wikipedia_source_gets_a_local_view_of_the_entity_it_is_about_drawn_by_the_entity_pages_own_renderers(tmp_path, monkeypatch):
    w = wikipedia(tmp_path)
    old_king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    copy = {"format": 4, "title": "House of Saud", "url": "https://en.wikipedia.org/wiki/House_of_Saud", "revision": 1,
            "retrieved": "2026-01-02", "text": "Hi.", "wikidata": "Q42", "infobox": {"title": "House", "rows": []}}
    monkeypatch.setattr(documentspage.wikipull, "stored", lambda root, b: copy)
    doc = lambda: next(d for d in documentspage.model(w, Links(static=False))["docs"] if d["b"] == "evidence")
    assert doc()["local"] == ""                                                         # no entity holds the key: no Local view
    w.pages[old_king]["keys"] = [{"ns": "wikidata", "key": "Q42", "label": "Wikidata", "declared": True}]
    p = w.pages[old_king]
    views_html, rest = w.views_of(Links(static=False), old_king, p, documentspage.pagectx.Ctx(w, Links(static=False), p))
    assert doc()["local"] == w.local_view(Links(static=False), old_king) and doc()["local"].startswith(views_html + rest)
    assert "class=xpanel" in doc()["local"]                                             # the entity page's panel of views, as it draws them
    assert "hydra-doc-view" in __import__("hydra.wiki.pages.uiprefs", fromlist=["x"]).MACHINE
    assert "panel.js" in w.render_documents(Links(static=False)) and "references.js" in w.render_documents(Links(static=False))


def test_a_source_in_a_running_library_opens_there_and_the_card_says_which(tmp_path, monkeypatch):
    """B137: no import key, but the library has the item (found by DOI / title): the app button is live, the card names the library."""
    w = kept(tmp_path)
    seen = {}

    def find(d, authors=None, identifiers=None):
        seen.update(title=d["title"], authors=authors)
        return {"app": "zotero", "key": "KEY12345", "href": "zotero://select/library/items/KEY12345"}
    monkeypatch.setattr(documentspage.libraryconf, "find", find)
    drawn = lambda static=False: next(d for d in documentspage.model(w, Links(static=static))["docs"] if d["b"] == "evidence")
    d = drawn()
    assert d["app"] == {"k": "zotero", "n": "Zotero", "href": "zotero://select/library/items/KEY12345", "why": ""}
    assert "<dt>Library</dt><dd>Zotero</dd>" in d["card"] and seen == {"title": "Saved evidence", "authors": ["A. Writer"]}
    assert drawn(static=True)["app"]["k"] == "archivebox"                    # a static site asks no library
    monkeypatch.setattr(documentspage.libraryconf, "find", lambda *a, **k: None)
    assert drawn()["app"]["k"] == "archivebox" and "<dt>Library</dt>" not in drawn()["card"]


def test_settings_connections_lists_zotero_and_calibre(tmp_path, monkeypatch):
    from hydra.wiki.pages import libraryconf
    if libraryconf.lib is None:
        return
    asked = []
    def detect(*a, fetch=None, **k):
        asked.append(fetch((("http://127.0.0.1:23119/connector/ping",)))[0] if fetch else "live")
        return {"zotero": {"ok": True, "status": "Connected", "address": "http://127.0.0.1:23119"},
                "calibre": {"ok": False, "status": "Not running", "address": "http://127.0.0.1:8080", "library": ""}}
    monkeypatch.setattr(libraryconf.lib, "detect", detect)
    html = kept(tmp_path).render_settings(Links(static=False))
    assert "<h2>Connections</h2>" in html and "<b>Zotero</b>" in html and "http://127.0.0.1:8080" in html
    assert html.count("class=test>Test</button>") == 2 and html.count("<output></output>") == 2   # the status comes after the page
    assert "live" not in asked                                                                      # drawing the page asks no app


def test_a_document_gets_the_entity_pages_pills_cut_to_the_records_that_cite_it(tmp_path):
    w = kept(tmp_path)
    L = Links(static=False)
    old_king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    assert w.cut_to(w.pages[old_king], "evidence") is None                           # nothing it says rests on the document yet: no sections
    assert w.cut_to(w.pages[old_king], "no-such-source") is None
    w.pages[old_king]["notes"] = ["A note."]
    assert "As recorded" not in w.document_views(L, "evidence", [old_king])           # B186: off by default
    w.conf["panel"] = [{"label": "As recorded", "sections": ["recorded"]}]            # an archive's wiki.yaml brings it back
    assert "As recorded" in w.document_views(L, "evidence", [old_king]) and "Old King" in w.document_views(L, "evidence", [old_king])
    doc = next(d for d in documentspage.model(w, L)["docs"] if d["b"] == "evidence")
    assert "recs" not in doc                                                          # B176: built when the document is opened
    assert "class=xpanel" in documentspage.records(w, "evidence") and "Old King" in documentspage.records(w, "evidence")
    assert documentspage.records(w, "no-such-source") == ""
    del w.conf["panel"]
    assert documentspage.records(w, "evidence") == ""                                 # B186: with As recorded off, nothing is left to show
