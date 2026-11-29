"""A fetched web page keeps its structure: headline, headings with levels as `#` lines, the body without furniture."""
import pytest

from hydra.api import sources, webtext

P1 = ("Arada, the Sharjah developer, said on Tuesday that it would launch three new communities in Riyadh over the "
      "next two years, as demand for family housing continues to rise across the Kingdom.")
P2 = ("The company's chief executive told reporters that the first phase, a 2,400-home project near the airport road, "
      "would break ground before the end of the year and be handed over in 2028.")
P3 = ("Analysts at a Riyadh brokerage said the move followed a wave of regional developers entering the market after "
      "changes to the foreign ownership rules earlier this year, which opened several districts to outside buyers.")
P4 = ("Arada has not disclosed the cost, but people familiar with the plans put the total investment above two "
      "billion dirhams, funded from existing cash and project-level debt from regional lenders.")

NEWS = f"""<!doctype html><html><head>
<title>New developer Arada targets Riyadh | The National</title>
<meta property="og:title" content="New developer Arada targets Riyadh">
<meta property="og:site_name" content="The National">
</head><body>
<header class="site-header"><a href="/">The National</a><nav><a href="/news">News</a><a href="/business">Business</a></nav></header>
<div class="cookie-banner">We use cookies. Accept all</div>
<main><article>
<header><h1>New developer Arada targets Riyadh</h1><p class="byline">By Dana Hale</p></header>
<div class="share-bar"><a href="#">Share on X</a></div>
<p>{P1}</p>
<h2>The first phase</h2>
<p>{P2}</p>
<h3>Why now</h3>
<p>{P3}</p>
<h2>Cost</h2>
<p>{P4}</p>
<h2>Related articles</h2>
<ul><li><a href="/a">Another developer story that is only a link</a></li><li><a href="/b">One more link</a></li></ul>
</article></main>
<aside><h2>Most read</h2><p>Sidebar teaser</p></aside>
<footer><p>Copyright The National. All rights reserved.</p></footer>
</body></html>"""


def test_a_news_article_keeps_headline_headings_and_drops_furniture():
    text, headline, heads = webtext.html_text(NEWS, "www.thenational.ae")
    assert headline == "New developer Arada targets Riyadh"
    assert [(h["level"], h["title"]) for h in heads] == [
        (1, "New developer Arada targets Riyadh"), (2, "The first phase"), (3, "Why now"), (2, "Cost")]
    assert text.startswith("# New developer Arada targets Riyadh\n\nBy Dana Hale\n\n" + P1)
    assert "## The first phase\n\n" + P2 in text and "### Why now\n\n" + P3 in text
    for junk in ("cookies", "Share on X", "Another developer", "Sidebar", "Copyright", "Most read", "Related", "Business"):
        assert junk not in text
    for h in heads:
        assert text[h["offset"]:].lstrip("#").lstrip().startswith(h["title"])


def test_quotes_still_match_the_kept_text():
    text, _, _ = webtext.html_text(NEWS, "thenational.ae")
    for p in (P1, P2, P3, P4):
        assert sources.verbatim(p, [text])
    assert sources.verbatim("said on Tuesday that it would launch three new communities in Riyadh", [text])


def test_a_headline_is_added_when_the_page_body_lacks_it():
    body = f"<html><head><meta property='og:title' content='Court rules on the case'></head><body><main><p>{P1}</p>" \
           f"<h2>Background</h2><p>{P2}</p></main></body></html>"
    text, headline, heads = webtext.html_text(body, "cbs.example")
    assert headline == "Court rules on the case"
    assert text.startswith("# Court rules on the case\n\n" + P1)
    assert [h["level"] for h in heads] == [1, 2]


def test_a_title_holding_the_site_menu_and_name_is_cut_to_the_headline():
    html = (f"<html><head><title>New developer Arada targets | The NationalMenu SearchUserUserChevron</title></head>"
            f"<body><div><p>{P1}</p><p>{P2}</p><p>{P3}</p></div></body></html>")
    _, headline, _ = webtext.html_text(html, "www.thenational.ae")
    assert headline == "New developer Arada targets"
    _, plain, _ = webtext.html_text("<title>Real | Some Paper</title><p>x</p>", "")
    assert plain == "Real | Some Paper"            # a name no one knows is left as it is
    _, named, _ = webtext.html_text("<title>Real story | Some Paper</title><p>x</p>", "www.somepaper.com")
    assert named == "Real story"


def test_a_wikipedia_like_page_keeps_its_sections():
    html = (f"<html><head><title>Riyadh - Wikipedia</title></head><body><div id='mw-content-text'>"
            f"<h1>Riyadh</h1><p>{P1}</p><h2>History</h2><p>{P2}</p><h3>Early period</h3><p>{P3}</p>"
            f"<h2>See also</h2><ul><li>Jeddah</li></ul><h2>Climate</h2><p>{P4}</p></div>"
            f"<div class='navbox'><h2>Navigation</h2></div></body></html>")
    text, headline, heads = webtext.html_text(html, "en.wikipedia.org")
    assert [(h["level"], h["title"]) for h in heads] == [(1, "Riyadh"), (2, "History"), (3, "Early period"),
                                                                 (2, "See also"), (2, "Climate")]
    assert "Navigation" not in text


def test_wikitext_sections_become_heading_lines():
    raw = "Riyadh is a city.\n\n== History ==\nOld days.\n\n=== Early period ===\nEarlier.\n\n== Climate ==\nHot."
    text, heads = webtext.wiki_text(raw)
    assert [(h["level"], h["title"]) for h in heads] == [(2, "History"), (3, "Early period"), (2, "Climate")]
    assert "\n## History\n" in text and "\n### Early period\n" in text


def test_readability_picks_the_prose_block_when_the_page_has_no_article_tag():
    html = (f"<html><body><div class='top'><a href='/'>Home</a> <a href='/x'>World</a> <a href='/y'>Sport</a></div>"
            f"<div class='story'><h2>A subhead</h2><p>{P1}</p><p>{P2}</p><p>{P3}</p></div>"
            f"<div class='links'><p><a href='/1'>{P4}</a></p></div></body></html>")
    text, _, heads = webtext.html_text(html, "")
    assert P1 in text and P3 in text and "Home" not in text
    assert P4 not in text                          # a block of links is no body
    assert heads and heads[0]["title"] == "A subhead"


def test_a_site_template_names_the_content_and_what_to_drop():
    html = (f"<html><body><div class='wrap'><div class='wsw'><p>{P1}</p><div class='promo-box'><p>Buy now, only today</p></div>"
            f"<p>{P2}</p></div><div class='comments-list'><p>Nice article, thanks for writing it up</p></div></div></body></html>")
    tpl = {"content": ["div.wsw"], "drop": [".promo-box"]}
    text, _, _ = webtext.html_text(html, "", tpl)
    assert text == f"{P1}\n\n{P2}"


def test_template_for_reads_the_archive_rules_then_the_machine_config(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "fetch-templates.yaml").write_text(
        "sites:\n- hosts: ['*.example.org']\n  content: ['div.body']\n", encoding="utf-8")
    rules = tmp_path / "arch" / ".hydra" / "rules"
    rules.mkdir(parents=True)
    (rules / "fetch-templates.yaml").write_text(
        "sites:\n- hosts: [news.example.org]\n  content: ['article']\n  drop: ['aside']\n", encoding="utf-8")
    assert webtext.template_for("news.example.org", tmp_path / "arch") == {"content": ["article"], "drop": ["aside"]}
    assert webtext.template_for("www.example.org", tmp_path / "arch") == {"content": ["div.body"], "drop": []}
    assert webtext.template_for("other.net", tmp_path / "arch") is None


def test_page_builds_from_html_through_the_fetch_path(monkeypatch):
    monkeypatch.setattr(sources, "_get", lambda url: (NEWS.encode(), "https://www.thenational.ae/business/arada"))
    got = sources.page("https://www.thenational.ae/business/arada")
    assert got["kind"] == "html" and got["title"] == "New developer Arada targets Riyadh"
    assert got["headings"][1]["title"] == "The first phase" and got["text"].startswith("# New developer")
