"""The wiki: display methods on a small dynasty, red links, and the server's addresses."""
import json
import re
import threading
import urllib.error
import urllib.request

import pytest

from hydra.archive import recordindex
from hydra.cli import init as hinit
from hydra.universe import build
from hydra.wiki import site
from hydra.wiki.look import themes
from hydra.wiki.links import Links
from hydra.wiki import export
from hydra.wiki.views import methods as views, pagectx

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def dynasty(tmp_path):
    """The dynasty archive at tmp_path/dyn: built once per process, copied for each caller."""
    from conftest import built_copy
    return built_copy("dynasty", _make_dynasty, tmp_path / "dyn")


def _make_dynasty(root):
    root = hinit.create(root, name="dyn", prefix="dyn")
    recs = [
        P("k", "Person", name="Old King", gender="male", nationality="sa", birthDate="1900", deathDate="1960",
          notes="House: Testa\nSource: https://en.wikipedia.org/wiki/Old_King"),
        P("q", "Person", name="The Queen", gender="female"),
        P("a", "Person", name="Amir One", gender="male", birthDate="1925", deathDate="1990"),
        P("b", "Person", name="Amira Two", gender="female", birthDate="1930"),
        P("m", "PublicBody", name="Ministry of Tests", country="sa"),
        P("pos", "Position", name="Minister of Tests", organization="Ministry of Tests"),
        P("o1", "Occupancy", holder="Old King", post="Minister of Tests", startDate="1940", endDate="1950",
          notes="Recorded as: Minister of Tests 1940–50"),
        P("o2", "Occupancy", holder="Amir One", post="Minister of Tests", startDate="1950", endDate="1951"),
        P("f1", "Family", person="Amir One", relative="Old King", relationship="father"),
        P("f2", "Family", person="Amira Two", relative="Old King", relationship="father"),
        P("f3", "Family", person="Amir One", relative="The Queen", relationship="mother",
          publisherUrl="https://en.wikipedia.org/wiki/Amir_One"),
        P("f4", "Family", person="Amira Two", relative="Nobody Recorded", relationship="mother"),
    ]
    (root / "collections" / "dyn.json").write_text(json.dumps(recs), encoding="utf-8")
    recordindex.rebuild(root)
    build.build(root)
    return root


def text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_heading_fonts_follow_sidebar_font_by_default():
    for theme in themes.THEMES:
        sheet = themes.sheet(theme)
        assert "--serif:var(--sans);" in sheet
        assert f"--sans:{themes._SANS};" in sheet
    custom = themes.theme_vars(custom={"fonts": {"heading": "Example Heading", "body": "Example Body"}})
    assert "--serif:Example Heading;" in custom
    assert "--sans:Example Body;" in custom


def test_browse_categories_show_labels_before_counts(tmp_path):
    from hydra.wiki.pages import landing

    w = site.Wiki(dynasty(tmp_path))
    L = Links(static=False)
    html = landing.domains(w, L)
    assert "<nav class='wide domains'" in html
    assert "aria-label='Entry categories'" in html
    assert "<span class=lbl>People</span><span class=count>4</span>" in html
    assert html.count("class=card") == len({w.pages[b]["schema"] for b in w.listed})
    assert L.cat("type", "Person") in html
    assert "<b>" not in html


def test_landing_section_labels(tmp_path, monkeypatch):
    from datetime import date
    from types import SimpleNamespace
    from hydra.wiki.pages import landing

    root = dynasty(tmp_path)
    (root / "collections" / "current.json").write_text(json.dumps([
        P("o3", "Occupancy", holder="The Queen", post="Minister of Tests", startDate="1960")
    ]), encoding="utf-8")
    build.build(root)
    w, L = site.Wiki(root), Links(static=False)
    monkeypatch.setattr(landing, "date", SimpleNamespace(today=lambda: date(1965, 1, 1)))
    assert "<h2>Featured entity</h2>" in landing.featured(w, L)
    assert "<h2>Officeholders " in landing.in_office(w, L)
    assert "<h2>Anniversaries</h2>" in landing.years_ago(w, L)
    assert "<h2>Timeline</h2>" in landing.decades(w, L)
    assert "<h2>Data quality</h2>" in landing.attention(w, L)
    assert "<h1>Officeholders</h1>" in w.render_current(L)
    monkeypatch.setattr(landing, "changes", lambda *args: [{"collections": [{"added": ["dyn:k"]}]}])
    assert "<h2>New entries</h2>" in landing.added(w, L)


def test_utility_pages_have_clear_tables_and_empty_states(tmp_path, monkeypatch):
    from hydra.wiki.pages import landing

    w, L = site.Wiki(dynasty(tmp_path)), Links(static=False)
    assert "cl-group" in w.render_collections(L) and "cl-item" in w.render_collections(L)
    monkeypatch.setattr(landing, "changes", lambda *args: [])
    assert "No archive changes recorded yet." not in w.render_changes(L)
    w.provenance["origins"] = []
    sources = w.render_sources(L)
    assert "id=sp-rail" in sources and "id=sp-data" in sources
    body = next(iter(w.pages))
    assert "<table class=wikitable>" in w.render_talk(L, body)


def test_source_browser_deduplicates_records_and_links_saved_documents(tmp_path):
    w = site.Wiki(dynasty(tmp_path))
    bodies = {p["title"]: b for b, p in w.pages.items()}
    url = "https://publisher.example/evidence"
    w.pages["evidence"] = {
        "body": "evidence", "title": "Saved evidence", "schema": "Article",
        "infobox": [{"prop": k, "values": [{"value": v}]} for k, v in
                    (("sourceUrl", url), ("publisherUrl", "https://publisher.example/"),
                     ("publisher", "Example publisher"), ("retrievedAt", "2025-01-01"))],
    }
    citation = {"member": "self", "record": "one-record", "urls": [url, "https://publisher.example/"],
                "docs": [{"h": "evidence", "title": "Saved evidence"}], "quote": "An editorial note."}
    for title in ("Old King", "The Queen"):
        w.pages[bodies[title]]["citations"].append(dict(citation))
    data = w.source_catalog
    saved = next(d for d in data["documents"] if d["id"] == "document:evidence")
    assert saved["kind"] == "saved" and saved["group"] == "Example publisher"     # grouped by its named publisher
    assert saved["retrieved"] == "2025-01-01"
    assert len(saved["cites"]) == 1 and len(saved["entries"]) == 2       # one record, cited from two entries
    assert saved["cites"][0]["q"] == "An editorial note."
    assert not any(d["id"] == "url:" + url for d in data["documents"])
    homepage = next(d for d in data["documents"] if d["id"] == "url:https://publisher.example/")
    assert homepage["kind"] == "link"
    assert set(saved["cites"][0]["es"]) == {bodies["Old King"], bodies["The Queen"]}
    family = next(d for d in data["documents"] if d["url"].endswith("/Amir_One"))
    assert len(family["cites"]) == 1 and len(family["entries"]) >= 2
    assert any(entry["missing"] for entry in data["entries"])
    assert any(entry["coverage"] == "wiki" for entry in data["entries"])


def test_source_browser_escapes_evidence_and_supports_static_links(tmp_path):
    from hydra.wiki.pages import sourcebrowser

    w = site.Wiki(dynasty(tmp_path))
    page = next(p for p in w.pages.values() if p["citations"])
    payload = "</script><img src=x onerror=alert(1)>"
    page["citations"][0]["quote"] = payload
    page["citations"][0]["urls"] = ["https://example.test/source", "javascript:alert(1)"]
    for static in (False, True):
        links = Links(static=static)
        rendered = sourcebrowser.render(w, links)
        assert payload not in rendered
        encoded = re.search(r"id=source-data>(.*?)</script>", rendered, re.S).group(1)
        data = json.loads(encoded)
        assert any(payload in c["q"] for doc in data["documents"] for c in doc["cites"])
        assert all(not doc["url"].startswith("javascript:") for doc in data["documents"])
        assert all(entry["href"] == links.page(entry["id"]) for entry in data["entries"])
    assert sourcebrowser.safe_url("file:///private/file") == ""
    assert sourcebrowser.safe_url("https://[broken") == ""


def test_source_browser_empty_archive(tmp_path):
    root = hinit.create(tmp_path / "empty", name="empty", prefix="empty")
    build.build(root)
    w = site.Wiki(root)
    assert w.source_catalog == {"documents": [], "entries": []}
    rendered = w.render_sources(Links(static=False))
    assert "id=sp-data" in rendered


def test_display_methods(tmp_path):
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    L = Links(static=False)
    body = {p["title"]: b for b, p in w.pages.items()}
    king = text(w.render_page(L, body["Old King"]))
    assert "served as Minister of Tests (1940–1950)" in king
    assert "Died 1960 [1] (aged 59–60)" in king
    assert "House Testa" not in king and "Old King – Wikipedia" in king   # B186: the house is only in "As recorded", hidden by default
    assert "Succeeded by" in king and "Amir One" in king.split("Succeeded by")[1]
    assert "Issue (2)" in king and "Amira Two" in king
    assert "Amir One – Wikipedia" not in king            # a child's link belongs on the child's page
    amir = text(w.render_page(L, body["Amir One"]))
    assert "son of Old King [" in amir and "Old King" in amir.split("Preceded by")[1]
    assert "Paternal half-siblings (1)" in amir and "Amir One – Wikipedia" in amir
    post = text(w.render_page(L, body["Minister of Tests"]))
    assert "2 people have held it since 1940" in post and "10 years" in post and "1 year " in post
    cats = w.page_cats[body["Old King"]]
    assert ("births", "1900") in cats and ("office", "Minister of Tests") in cats
    assert pagectx.country("SA") == "Saudi Arabia"


def test_a_name_with_no_record_is_a_red_link(tmp_path):
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    body = {p["title"]: b for b, p in w.pages.items()}
    html = w.render_page(Links(static=False), body["Amira Two"])
    assert "class=new" in html and "Nobody Recorded" in html
    assert not any(p["title"] == "Nobody Recorded" for p in w.pages.values())   # a stub gets no page


def test_category_list_is_a_panel_of_rows(tmp_path):
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    html = w.render_cat(Links(static=False), "births", "1900")
    assert "<section class=cl-panel>" in html and "class=cl-row" in html and "Old King" in html
    assert "entities</p>" not in html and "class=conns" not in html


def test_server_addresses(tmp_path):
    root = dynasty(tmp_path)
    httpd, w = site.serve(root, 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)

    def get(path):
        try:
            r = opener.open(f"http://127.0.0.1:{port}{path}")
            return r.status, r.headers.get("Location")
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Location")
    try:
        b = next(b for b, p in w.pages.items() if p["title"] == "Old King")
        h = w.pages[b]["h"]
        assert get(f"/e/{b}") == (200, None)
        assert get(f"/e/{h}")[0] == 301 and get(f"/e/{h}")[1] == f"/e/{b}"
        from hydra.universe import hid
        shown = hid.display(h)
        assert shown != h and get(f"/e/{shown}") == (301, f"/e/{b}")      # the upper-case display form resolves too
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/e/{b}").read().decode("utf-8")
        assert f"permanent id'>{shown}</code>" in page and f">{h}</code>" not in page
        assert get("/search?q=old+king") == (302, f"/e/{b}")
        assert get("/e/zzzzzzzzzzzz")[0] == 404 and get("/")[0] == 200
        assert get("/c/births/1900")[0] == 200
    finally:
        httpd.shutdown()


def test_rule_snapshots_are_loaded_once_per_wiki(tmp_path, monkeypatch):
    from hydra.schema import keys, kinship, vocab

    root = dynasty(tmp_path)
    calls = {"kin": 0, "keys": 0, "vocab": 0}
    for name, module in (("kin", kinship), ("keys", keys), ("vocab", vocab)):
        original = module.load

        def load(root=None, _name=name, _load=original):
            calls[_name] += 1
            return _load(root)

        monkeypatch.setattr(module, "load", load)
    w = site.Wiki(root)
    assert calls == {"kin": 1, "keys": 1, "vocab": 1}
    snapshots = w.kin, w.keyconf, w.vocab
    for _ in range(3):
        assert w.kin is snapshots[0]
        assert w.keyconf is snapshots[1]
        assert w.vocab is snapshots[2]
    assert calls == {"kin": 1, "keys": 1, "vocab": 1}
    assert not w.kin.is_("guardian", "parent")
    (root / ".hydra/rules/kinship.yaml").write_text("words: {guardian: {is: parent}}\n", encoding="utf-8")
    other = site.Wiki(root)
    assert other.kin.is_("guardian", "parent")
    assert not w.kin.is_("guardian", "parent")
    assert other.kin is not w.kin
    assert other.keyconf is not w.keyconf
    assert other.vocab is not w.vocab


def test_schema_is_prepared_before_serving(tmp_path, monkeypatch):
    from hydra.schema import loader as schema

    root = dynasty(tmp_path)
    schema.SCHEMA.clear()
    server, w = site.serve(root, 0)
    try:
        assert schema.LOADED["source"] == str(root)
        assert schema.SCHEMA
        monkeypatch.setattr(schema, "load", lambda *args: (_ for _ in ()).throw(AssertionError("late schema load")))
        w.render_page(Links(static=False), next(iter(w.pages)))
    finally:
        server.server_close()


def test_server_entry_cache_is_bounded_and_snapshot_local(tmp_path, monkeypatch):
    root = dynasty(tmp_path)
    calls = []
    original = site.Wiki.render_page

    def render(self, links, body):
        calls.append((id(self), body))
        return original(self, links, body)

    monkeypatch.setattr(site.Wiki, "render_page", render)
    for _ in range(2):
        server, w = site.serve(root, 0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        body = next(iter(w.pages))
        url = f"http://127.0.0.1:{server.server_address[1]}/e/{body}"
        try:
            with urllib.request.urlopen(url) as response:
                first = response.read()
            with urllib.request.urlopen(url + "?mode=dark") as response:
                assert response.read() == first
            assert calls.count((id(w), body)) == 1
            assert w.page_cache.cache_info().maxsize == 128
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
    assert len(calls) == 2


def test_collection_wiki_overrides_resolve_per_page(tmp_path):
    """`hydra.yaml` `collections.X.wiki:` gives one collection's pages its own roles/sections/icons/badge_rules."""
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    (root / "collections" / "people.json").write_text(json.dumps([
        P("a1", "Person", name="Base Ann", position="mayor of X"),
    ]), encoding="utf-8")
    (root / "collections" / "cits.json").write_text(json.dumps([
        P("c1", "Citizen", name="Cit Carol", position="mayor of Y"),
    ]), encoding="utf-8")
    with open(root / "hydra.yaml", "a", encoding="utf-8") as f:
        f.write("collections:\n  cits:\n    wiki:\n      roles: {person: Citizen}\n"
                "      sections: {Citizen: [family, offices]}\n"
                "      badge_rules: {mayor: {label: Mayor, group: role, icon: crown, title: mayor}}\n"
                "      icons: {Citizen: crown}\n")
    build.build(root)
    w = site.Wiki(root)
    by_t = {p["title"]: p for p in w.pages.values()}
    carol, ann = by_t["Cit Carol"], by_t["Base Ann"]
    assert carol["collection"] == ["cits"] and ann["collection"] == ["people"]
    assert [m.__name__ for m in views.methods_for("Citizen", w.conf_for(carol))] == ["family", "offices"]
    assert w.reg_for(carol).roles.PERSON == "Citizen" and w.reg_for(carol).icons.token("Citizen") == "crown"
    assert "mayor" in pagectx.Ctx(w, None, carol).reg.badges.rules
    assert w.reg_for(ann).roles.PERSON == "Person" and "mayor" not in pagectx.Ctx(w, None, ann).reg.badges.rules


def test_radial_view_draws_the_tree_and_every_other_link(tmp_path):
    from hydra.wiki.views import radial
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    m = radial.model(w, Links(static=False))
    by = {n["t"]: b for b, n in m["nodes"].items()}
    assert set(m["nodes"]) == w.listed and m["page"] == "/e/{}"
    for b, n in m["nodes"].items():                       # the tree is each page's own breadcrumb parent
        assert n["pid"] == (w.pages[b]["parents"] or [None])[-1]
    assert m["nodes"][by["Old King"]]["former"] and not m["nodes"][by["Amira Two"]]["former"]
    fam = {(a, b): (va, vb) for a, b, edge, va, vb in m["edges"] if edge == "Family"}
    assert fam[(by["Amir One"], by["Old King"])] == ("father", "father of")   # each end's own verb
    assert len(m["edges"]) == len({tuple(x) for x in m["edges"]})              # one row per relationship
    assert all(a in m["nodes"] and b in m["nodes"] for a, b, *_ in m["edges"])
    assert m["conf"] == radial.CONF and m["sets"]["collection"] == ["dyn"]          # the palette's starting state
    assert all(n["c"] == [0] for n in m["nodes"].values())
    w.conf["radial"] = {"hide": ["Position"], "hub": 3}
    assert radial.model(w, Links(static=False))["conf"] == {**radial.CONF, "hide": ["Position"], "hub": 3}
    for bad in ({"depth": 5}, {"hide": "Position"}, {"colour": 1}):
        w.conf["radial"] = bad
        with pytest.raises(ValueError):
            radial.model(w, Links(static=False))
    w.conf.pop("radial")
    html = radial.render(w, Links(static=False))
    assert "id=radial-data" in html and "</" not in html.split("id=radial-data>")[1].split("</script>")[0]
    assert "href='/graph?open=1'" in html and ">Radial</a>" not in html.split("<main")[0]    # the menu's Charts group: one Graph item
    assert f"href='/graph?open=1&focus={by['Old King']}'>Graph</a>" in w.render_page(Links(static=False), by["Old King"])
    out, _ = export.site(root, tmp_path / "out")
    page = (out / "radial.html").read_text(encoding="utf-8")
    assert '"page":"e-{}.html"' in page and "href='radial.html'" in page


def test_org_chart_cards_bodies_with_their_posts_and_holders(tmp_path):
    from hydra.wiki.views import org
    root = dynasty(tmp_path)
    w = site.Wiki(root)
    L = Links(static=False)
    m = org.model(w, L)
    by = {e["t"]: b for b, e in m["ents"].items()}
    ministry = m["units"][by["Ministry of Tests"]]
    [post] = ministry["posts"]
    assert post["t"] == "Minister of Tests" and post["role"] == "b:minister" and post["n"] == 2
    assert [h["b"] for h in post["h"]] == [by["Amir One"], by["Old King"]]          # latest first
    assert post["h"][1] == {"b": by["Old King"], "from": 1940, "to": 1950, "now": False}
    assert "<svg" in m["icons"]["b:minister"]["svg"] and m["unplaced_posts"] == 0
    assert by["Old King"] not in m["units"]                  # a person with nothing under them is a chip, not a card
    assert w.on_org == set(m["ents"])
    html = org.render(w, L)
    assert "id=org-data" in html and "href='/org'" in html
    assert f"href='/org#{by['Ministry of Tests']}'>Org Chart</a>" in w.render_page(L, by["Ministry of Tests"])
    out, _ = export.site(root, tmp_path / "out")
    assert '"page":"e-{}.html"' in (out / "org.html").read_text(encoding="utf-8")


def test_age_is_one_number_when_both_days_are_stated(tmp_path):
    root = hinit.create(tmp_path / "ages", name="ages", prefix="ages")
    (root / "collections" / "ages.json").write_text(json.dumps([
        P("a", "Person", name="Day Before", birthDate="1915-10-22", deathDate="2012-10-21"),
        P("b", "Person", name="On Birthday", birthDate="1915-10-22", deathDate="2012-10-22"),
        P("c", "Person", name="Years Only", birthDate="1915", deathDate="2012")]), encoding="utf-8")
    build.build(root)
    w = site.Wiki(root)
    L = Links(static=False)
    body = {p["title"]: b for b, p in w.pages.items()}
    shown = lambda t: text(w.render_page(L, body[t]))
    assert "(aged 96)" in shown("Day Before") and "(aged 97)" in shown("On Birthday")
    assert "(aged 96–97)" in shown("Years Only")


# D19: the lead and footnote markers
def test_marked_gives_one_marker_per_run_of_the_same_sources():
    from hydra.wiki.views import methods as views

    class C:
        sup = staticmethod(lambda ns: "".join(f"<sup>[{n}]</sup>" for n in ns))

    same = views._marked(C, [("de", [1]), ("en", [1]), ("fr", [1])])
    assert same == "de<br>en<br>fr<sup>[1]</sup>"
    mixed = views._marked(C, [("a", [1]), ("b", [1]), ("c", [2])])
    assert mixed == "a<br>b<sup>[1]</sup><br>c<sup>[2]</sup>"
    assert views._marked(C, []) == ""


def test_only_a_wikidata_import_description_is_kept_off_the_lead(tmp_path):
    root = dynasty(tmp_path)
    (root / "collections" / "wikidata.json").write_text(json.dumps([
        P("w", "Person", name="Imported One", description="Prime Minister of Nowhere")]), encoding="utf-8")
    (root / "collections" / "mine.json").write_text(json.dumps([
        P("h", "Person", name="Written One", summary="A line the owner wrote")]), encoding="utf-8")
    build.build(root)
    w, L = site.Wiki(root), Links(static=False)
    body = lambda title: next(b for b, p in w.pages.items() if p["title"] == title)
    imported, written = w.render_page(L, body("Imported One")), w.render_page(L, body("Written One"))
    assert "Prime Minister of Nowhere" not in imported
    assert w.pages[body("Imported One")]["lead"] == ["Prime Minister of Nowhere"]      # kept in the record
    assert "A line the owner wrote" in written


def test_a_lead_that_is_only_a_stretch_of_the_records_own_note_is_not_a_paragraph(tmp_path):
    root = dynasty(tmp_path)
    sentence = "He was a brooding, cautious, secretive man, and he never explained himself."
    (root / "collections" / "mine.json").write_text(json.dumps([
        P("a", "Person", name="Quoted One", notes=sentence, description="a brooding, cautious, secretive man"),
        P("b", "Person", name="Real One", notes=sentence, description="A banker who never explained himself")]), encoding="utf-8")
    build.build(root)
    w, L = site.Wiki(root), Links(static=False)
    body = lambda title: next(b for b, p in w.pages.items() if p["title"] == title)
    assert "<p>a brooding" not in w.render_page(L, body("Quoted One"))
    assert w.pages[body("Quoted One")]["lead"] == ["a brooding, cautious, secretive man"]      # kept in the record
    assert "<p>A banker who never explained himself</p>" in w.render_page(L, body("Real One"))


def test_sources_page_groups_by_outlet_and_never_leaks_markup(tmp_path):
    """The Sources page (sourcespage.py): every source has an outlet and a kind; a quote cannot close the data block."""
    from hydra.wiki.pages import sourcespage
    w = site.Wiki(dynasty(tmp_path))
    L = Links(static=False)
    page = next(p for p in w.pages.values() if p["citations"])
    page["citations"][0]["quote"] = "</script><img src=x onerror=alert(1)>"
    m = sourcespage.model(w, L)
    assert m["docs"] and all(d["outlet"] and d["cls"] in {k for k, _, _ in sourcespage.KINDS} for d in m["docs"])
    assert all(not d["url"].startswith("javascript:") for d in m["docs"])
    assert all(h.startswith("/") for rows in m["gaps"].values() for _, h, _b in rows)
    html = sourcespage.render(w, L)
    assert "</script><img" not in html and "id=sp-rail" in html
    assert "data-right-rail" in html and "data-tab=page" in html and '"nodes":{' in html  # the shared rail: an entity picked here shows its card
    assert all(b in w.pages for rows in m["gaps"].values() for _, _h, b in rows)
