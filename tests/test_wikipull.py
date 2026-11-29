"""wikipull.py (B76): Wikipedia's parsed article as the wiki's markdown, and its infobox as card rows."""
import json
from pathlib import Path

import pytest

from hydra.api.errors import IngestError
from hydra.wiki.pages import wikipull
from hydra.wiki.views import articleview

HTML = (Path(__file__).parent / "fixtures" / "wikipedia_parse.html").read_text(encoding="utf-8")
HOST = "en.wikipedia.org"


def converted():
    return wikipull.convert(HTML, HOST)


def test_the_text_keeps_links_bold_italic_lists_and_quotes_and_makes_links_absolute():
    md, _ = converted()
    assert "known as **SABIC**" in md
    assert "[Saudi Aramco](https://en.wikipedia.org/wiki/Saudi_Aramco)" in md
    assert "*[Fortune Global 500](https://en.wikipedia.org/wiki/Fortune_Global_500)*" in md
    assert "[Foo (bar)](https://en.wikipedia.org/wiki/Foo_%28bar%29)" in md             # a bracket in the address would end the link
    assert "**_1976_**" in md and "_chair **sat** down_" in md                           # nested marks the wiki's markdown can read
    assert "- 2007: [GE Plastics](" in md and "> A quoted line.\n>\n> Another quoted line." in md
    assert "# History" in md and "## Acquisitions" in md and "# See also" in md


def test_the_text_drops_what_the_wiki_does_not_show():
    md, _ = converted()
    for gone in ("citation needed", "[1]", "A reference.", "References", "External links", "Official website", "Navigation",
                 "redirects here", "Year", "headquarters", "upload.wikimedia", "Missing page](", "edit", "<", "Saudi chemical company"):
        assert gone not in md, gone
    assert "Missing page" in md                                                          # a red link keeps its words


def test_the_drawn_article_loads_nothing_from_outside_and_never_shows_raw_html():
    md, _ = converted()
    out = articleview.markdown(md + "\n\n<img src='https://upload.wikimedia.org/x.png'> <script>alert(1)</script>")
    assert "<img" not in out and "<script" not in out
    assert "<a href='https://en.wikipedia.org/wiki/Saudi_Aramco' rel=noreferrer>Saudi Aramco</a>" in out
    assert "<strong>SABIC</strong>" in out and "<em>" in out


def test_the_infobox_becomes_rows_with_inline_markdown_and_no_images():
    _, box = converted()
    assert box["title"] == "Saudi Basic Industries Corporation"
    rows = {r["label"]: r["value"] for r in box["rows"]}
    assert list(rows) == ["Native name", "Type", "Traded as", "Founded", "Headquarters", "Key people", "Revenue"]   # image and header rows go
    assert rows["Type"] == "[Public](https://en.wikipedia.org/wiki/Public_company)"      # the reference mark goes
    assert rows["Headquarters"].count("\n") == 1 and "24.7" not in rows["Headquarters"]
    assert rows["Key people"].split("\n")[0].endswith("(*Chairman*)") and rows["Key people"].split("\n")[1].endswith("(**CEO**)")
    assert rows["Founded"] == "1976" and rows["Revenue"] == "US$ 38 billion (2023)"
    assert "Logo" not in json.dumps(box)


def fake(seen, qid="Q1"):
    def get(url):
        seen.append(url)
        return {"parse": {"title": "SABIC", "revid": 1234, "text": HTML, "properties": {"wikibase_item": qid}}}
    return get


def test_retrieve_asks_for_the_parsed_page_and_keeps_format_4(tmp_path):
    seen = []
    got = wikipull.retrieve(tmp_path, "b1", "https://en.wikipedia.org/wiki/SABIC", get=fake(seen))
    assert len(seen) == 2 and "commons.wikimedia.org" in seen[1] and "action=parse" in seen[0] and "page=SABIC" in seen[0] and "disableeditsection=1" in seen[0] and "redirects=1" in seen[0]
    assert got["format"] == 4 and got["revision"] == 1234 and got["wikidata"] == "Q1" and got["infobox"]["rows"]
    assert wikipull.stored(tmp_path, "b1") == got


def test_html_draws_the_article_the_attribution_and_the_card_and_a_version_1_copy_still_draws():
    content = {"format": 2, "title": "SABIC", "url": "https://en.wikipedia.org/wiki/SABIC", "revision": 5, "retrieved": "2026-11-27",
               "text": "A **bold** word.", "infobox": {"title": "SABIC", "rows": [{"label": "Type", "value": "[Public](https://en.wikipedia.org/wiki/P)\nx"}]}}
    out = wikipull.html(content)
    assert "<strong>bold</strong>" in out and "revision 5" in out and "CC BY-SA 4.0" in out
    assert "src-card" in out and "<dt>Type</dt>" in out and "<br>x" in out and "wpc-local" not in out
    both = wikipull.html(content, "<table class=infobox></table>")
    assert "wpc-sw" not in both and "wpc-local" in both
    old = wikipull.html({"title": "SABIC", "url": content["url"], "revision": 5, "retrieved": "2026-11-27", "text": "Plain."})
    assert "Plain." in old and "wpc" not in old


def test_a_missing_article_and_a_failed_fetch_say_why():
    with pytest.raises(wikipull.Error, match="no article"):
        wikipull.retrieve("x", "b", "https://en.wikipedia.org/wiki/Nope", get=lambda u: {"error": {"code": "missingtitle"}})
    with pytest.raises(wikipull.Error, match="Could not reach"):
        wikipull.retrieve("x", "b", "https://en.wikipedia.org/wiki/Nope", get=lambda u: {"error": {"code": "internal_api_error"}})


def test_a_mark_after_a_break_joins_the_line_before():
    assert wikipull._value("[A](https://x.org/a)\n,\nB") == "<a href='https://x.org/a' rel=noreferrer>A</a>,<br>B"


def test_the_article_item_reads_from_either_property_shape_and_invisible_spacers_go():
    assert wikipull._qid({"properties": {"wikibase_item": "Q7"}}) == "Q7" == wikipull._qid({"properties": [{"name": "wikibase_item", "*": "Q7"}]})
    assert wikipull._qid({}) == ""
    assert wikipull._value("A\n\u200b\n\u200b\n(m. 1976)\u200b\nB") == "A<br>(m. 1976)<br>B"


# ---- B117: the pictures ------------------------------------------------------------------------------------------------

IMAGES = (Path(__file__).parent / "fixtures" / "wikipedia_parse_images.html").read_text(encoding="utf-8")
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


def _meta(licence="CC BY-SA 4.0", nonfree=None):
    m = {"LicenseShortName": {"value": licence}, "Artist": {"value": "<a href='x'>A. Photographer</a>"},
         "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"}}
    return {**m, **({"NonFree": {"value": nonfree}} if nonfree else {})}


def pictures_get(seen):
    free = {"Alwaleed bin Talal portrait.jpg": _meta(), "Kingdom Centre Riyadh.jpg": _meta(), "Savoy Hotel.jpg": _meta("CC0"),
            "Fairmont Monte Carlo.jpg": _meta("Public domain"), "Non free logo.png": _meta("Fair use", "true")}

    def get(url):
        seen.append(url)
        if "commons.wikimedia.org" in url:
            return {"query": {"pages": [{"title": "File:" + n, "imageinfo": [{"extmetadata": m}]} for n, m in free.items()]}}
        return {"parse": {"title": "Al Waleed", "revid": 9, "text": IMAGES, "properties": {"wikibase_item": "Q2"}}}
    return get


def test_parse_finds_each_figure_with_its_place_side_width_and_caption_and_skips_icons():
    text, _, figs = wikipull.parse(IMAGES, HOST)
    assert [(f["file"], f["role"]) for f in figs] == [
        ("Alwaleed bin Talal portrait.jpg", "lead"), ("Kingdom Centre Riyadh.jpg", "figure"), ("Savoy Hotel.jpg", "figure"),
        ("Fairmont Monte Carlo.jpg", "gallery"), ("Non free logo.png", "gallery")]            # the 23 px flag is no figure
    lead, kc, savoy, gal, _ = figs
    assert lead["caption"] == "Al Waleed in 2012" and lead["side"] == "" and lead["w"] == 220
    assert (kc["side"], kc["w"], kc["section"], kc["para"]) == ("right", 220, "Career", 0)
    assert kc["caption"] == "The [Kingdom Centre](https://en.wikipedia.org/wiki/Kingdom_Centre), Riyadh"
    assert (savoy["side"], savoy["section"], savoy["para"], savoy["caption"]) == ("left", "Career", 1, "The Savoy")   # the magnify icon is no caption
    assert gal["side"] == "" and gal["section"] == "Gallery"
    assert text[kc["at"]:].startswith("He built the Kingdom Centre") and text[savoy["at"]:].startswith("He bought hotels")


def test_retrieve_keeps_only_free_pictures_with_credit_beside_each_and_records_why_not(tmp_path):
    seen, fetched = [], []

    def fetch(url):
        fetched.append(url)
        return PNG + url.encode()                       # a different body per file
    got = wikipull.retrieve(tmp_path, "b1", "https://en.wikipedia.org/wiki/Al_Waleed", get=pictures_get(seen), fetch=fetch)
    assert got["format"] == 4 and [i["file"] for i in got["images"]] == [
        "Alwaleed bin Talal portrait.jpg", "Kingdom Centre Riyadh.jpg", "Savoy Hotel.jpg", "Fairmont Monte Carlo.jpg"]
    assert got["skipped"] == [{"file": "Non free logo.png", "why": "Not a free licence."}]
    assert len(fetched) == 4 and all("Special:FilePath/" in u and u.endswith("?width=640") for u in fetched)
    assert sum("commons.wikimedia.org" in u for u in seen) == 1                                # one licence request for the lot
    store = wikipull.media_store(tmp_path)
    im = got["images"][1]
    assert im["key"].endswith(".png") and store.head(im["key"]).name == im["key"]
    assert im["credit"] == {"artist": "A. Photographer", "licence": "CC BY-SA 4.0",
                            "licence_url": "https://creativecommons.org/licenses/by-sa/4.0",
                            "commons": "https://commons.wikimedia.org/wiki/File:Kingdom_Centre_Riyadh.jpg"}
    assert store.credit(im["key"]) == im["credit"]                                                # the record beside the file
    assert wikipull.stored(tmp_path, "b1") == got


def test_a_picture_that_will_not_download_is_skipped_and_the_article_still_comes(tmp_path):
    def fetch(url):
        raise IngestError("down")
    got = wikipull.retrieve(tmp_path, "b2", "https://en.wikipedia.org/wiki/Al_Waleed", get=pictures_get([]), fetch=fetch)
    assert got["images"] == [] and {s["why"] for s in got["skipped"]} == {"Could not download.", "Not a free licence."}
    assert "Prince Al Waleed" in got["text"]


def test_the_article_draws_each_picture_before_its_block_and_the_card_has_the_lead_and_a_strip(tmp_path):
    got = wikipull.retrieve(tmp_path, "b1", "https://en.wikipedia.org/wiki/Al_Waleed", get=pictures_get([]), fetch=lambda u: PNG + u.encode())
    out = wikipull.html(got)
    body = out.split("<p class=dc-attr>")[0]
    k, s = (i for i in got["images"] if i["role"] == "figure")
    assert body.index(f"/media/{k['key']}") < body.index("He built the Kingdom Centre") < body.index(f"/media/{s['key']}") < body.index("He bought hotels")
    assert "wp-fig wp-right" in body and "wp-fig wp-left" in body and "wp-gal" in body and "title='A. Photographer · CC BY-SA 4.0'" in body
    assert "Kingdom Centre</a>, Riyadh</figcaption>" in body
    lead = got["images"][0]
    card = out.split("<div class=wpc")[1]
    assert f"<figure class=wp-lead><img src='/media/{lead['key']}'" in card and card.count("wp-strip") == 1 and card.count("<img") == 4


def test_the_place_follows_section_and_paragraph_when_the_offset_no_longer_fits():
    text = "Intro.\n\n# Career\n\nOne.\n\nTwo.\n\n# Later\n\nThree."
    assert wikipull._place(text, {"at": text.index("Two."), "section": "Career", "para": 1}) == text.index("Two.")
    assert wikipull._place(text, {"at": 3, "section": "Career", "para": 1}) == text.index("Two.")        # the offset is mid-word: look it up
    assert wikipull._place(text, {"at": 999, "section": "Gone", "para": 0}) is None


def test_a_format_2_copy_has_no_pictures_and_still_draws():
    content = {"format": 2, "title": "X", "url": "https://en.wikipedia.org/wiki/X", "revision": 5, "retrieved": "2026-11-27",
               "text": "A word.", "infobox": {"title": "X", "rows": [{"label": "Type", "value": "v"}]}}
    out = wikipull.html(content)
    assert "wp-fig" not in out and "wp-strip" not in out and "wp-lead" not in out and "<dt>Type</dt>" in out


# ---- B126: a kept Wikipedia picture is served from /media/, and a picture that fails to load never shows a broken box ---------

def test_a_kept_wikipedia_picture_is_served_from_media(tmp_path):
    import http.client
    import threading
    from hydra import media
    from hydra.wiki import site
    from test_wiki import dynasty
    root = dynasty(tmp_path)
    meta = wikipull.media_store(root).put(PNG, "kept.png", "image/png")
    httpd, _ = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1])
        c.request("GET", "/media/" + meta.name)
        r = c.getresponse()
        assert (r.status, r.read(), r.getheader("Content-Type")) == (200, PNG, "image/png")
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1])
        c.request("GET", "/media/" + "0" * 64 + ".png")
        assert c.getresponse().status == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert isinstance(wikipull.media_store(root), media.FolderStore)


def test_the_always_loaded_script_hides_a_picture_that_fails_to_load():
    from hydra.wiki.look import assets
    js = assets.text("mode.js")
    assert "addEventListener('error'" in js and "i.hidden=true" in js and "/media/" in js and "figcaption" in js
