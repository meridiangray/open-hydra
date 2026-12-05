"""Document structure (plans/doc-structure.md DS1-DS3): the infobox as fields in the kept text, the spans format and
its sidecar, and the rule adapters. Spans never change the text."""
import json

import pytest

from hydra.api import docstructure, sources, webtext
from hydra.sources import adapters, structure

WIKI = """{{short description|Saudi businessman}}
{{Infobox royalty
| name = Al Waleed bin Talal
| image = Al Waleed bin Talal 2015.jpg
| caption = Al Waleed in 2015
| birth_date = {{birth date and age|1955|3|7|df=y}}
| birth_place = [[Jeddah]], [[Saudi Arabia]]
| reign_type1 = Alma mater
| reign1 = {{plainlist|
* [[Menlo College]]
* [[Syracuse University]]
}}
| occupation = Chairman and CEO of [[Kingdom Holding Company]]<ref>Forbes</ref>
| spouses = {{plainlist|
* [[Dorrah Al Rashid]] (m. 1979; div. 1983)
* Ameera Al-Taweel (m. 2008; div. 2013)
}}
| issue = {{unbulleted list|Princess Reem|Prince Khalid}}
| father = [[Talal bin Abdulaziz Al Saud]]
| empty =
}}
'''Prince Al Waleed bin Talal''' is a Saudi billionaire businessman.

== Early life ==
Born in [[Jeddah]].

== Career ==
* First item
* Second item
"""


def test_infobox_is_one_field_per_line_with_items_kept_apart():
    text, heads = webtext.wiki_text(WIKI)
    top = text.split("\n\n")[0].splitlines()
    assert top == [
        "Infobox",
        "Name: Al Waleed bin Talal",
        "Birth date: 7 March 1955",
        "Birth place: Jeddah, Saudi Arabia",
        "Alma mater: Menlo College; Syracuse University",
        "Occupation: Chairman and CEO of Kingdom Holding Company",
        "Spouses: Dorrah Al Rashid (m. 1979; div. 1983); Ameera Al-Taweel (m. 2008; div. 2013)",
        "Issue: Princess Reem; Prince Khalid",
        "Father: Talal bin Abdulaziz Al Saud",
    ]
    assert "{{" not in text and "plainlist" not in text and "Menlo CollegeSyracuse" not in text
    assert [h["title"] for h in heads] == ["Early life", "Career"]
    for h in heads:
        assert text[h["offset"]:].startswith("#" * h["level"] + " " + h["title"])


def test_infobox_values_are_quotable_from_the_kept_text():
    text, _ = webtext.wiki_text(WIKI)
    assert sources.verbatim("Alma mater: Menlo College; Syracuse University", [text])
    assert "Caption" not in text and "Image:" not in text


def test_article_without_infobox_is_unchanged():
    text, _ = webtext.wiki_text("'''A''' is a thing.\n\n== Part ==\nWords here.\n")
    assert text == "A is a thing.\n\n## Part\n\nWords here."


# ---- DS2: the format ---------------------------------------------------------------------------------------------

TEXT = "# Title\n\nFirst paragraph of the text.\n\nSecond one."


def _spans():
    return [structure.span("heading", 2, 7, level=1), structure.span("paragraph", 9, 37),
            structure.span("paragraph", 39, 49), structure.span("link", 11, 16, href="https://example.org/")]


def test_round_trip_and_spans_never_change_the_text(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text(TEXT, encoding="utf-8")
    side = structure.sidecar_path(f)
    assert side.name == "a.txt.structure.json"
    doc = structure.make("plain@1", _spans(), TEXT)
    structure.write(side, doc)
    back = structure.read(side)
    assert back == doc and set(back) == {"version", "adapter", "built", "spans"}
    assert [s["kind"] for s in back["spans"]] == ["heading", "paragraph", "link", "paragraph"]    # text order, outer first
    assert structure.fits(back, TEXT)
    assert f.read_text(encoding="utf-8") == TEXT                           # the sidecar leaves the text alone
    assert TEXT[back["spans"][0]["start"]:back["spans"][0]["end"]] == "Title"
    assert [s["kind"] for s in structure.without(back["spans"], "link")] == ["heading", "paragraph", "paragraph"]


@pytest.mark.parametrize("bad", [
    structure.span("nonsense", 0, 3),
    structure.span("paragraph", 0, 999),
    structure.span("paragraph", 5, 5),
    {"kind": "paragraph", "start": 1},
])
def test_invalid_spans_are_named(bad):
    assert structure.problems([bad], len(TEXT))


def test_spans_must_nest():
    cross = [structure.span("paragraph", 0, 10), structure.span("link", 5, 15, href="https://x.org/")]
    assert structure.problems(cross, 20)
    assert not structure.problems([structure.span("paragraph", 0, 10), structure.span("link", 0, 10, href="https://x.org/")], 20)
    assert [s["kind"] for s in structure.nest(cross, 20)] == ["paragraph"]
    with pytest.raises(ValueError):
        structure.make("plain@1", cross, "x" * 20)


def test_a_stored_sidecar_that_does_not_fit_its_text_is_not_current():
    doc = structure.make("plain@1", _spans(), TEXT)
    assert not structure.fits(doc, TEXT[:20])
    assert not structure.fits({**doc, "version": 99}, TEXT)
    assert structure.read(__import__("pathlib").Path("no/such/file")) is None


# ---- DS3: adapters -----------------------------------------------------------------------------------------------

def _kinds(spans):
    return [s["kind"] for s in structure.order(spans)]


def _of(text, spans, kind):
    return [text[s["start"]:s["end"]] for s in structure.of_kind(spans, kind)]


def test_plain_text_gets_paragraphs_and_headings_only():
    spans = adapters.plain(TEXT)
    assert not structure.problems(spans, len(TEXT))
    assert _of(TEXT, spans, "heading") == ["Title"]
    assert _of(TEXT, spans, "paragraph") == ["First paragraph of the text.", "Second one."]
    assert set(_kinds(spans)) == {"heading", "paragraph"}


def test_kept_wikipedia_text_gets_kv_fields_headings_and_lists():
    text, _ = webtext.wiki_text(WIKI)
    spans = adapters.wikitext(text)
    assert not structure.problems(spans, len(text))
    keys = _of(text, spans, "key")
    assert keys[:2] == ["Name", "Birth date"] and "Alma mater" in keys
    assert "Menlo College; Syracuse University" in _of(text, spans, "value")
    assert _of(text, spans, "heading") == ["Early life", "Career"]
    assert _of(text, spans, "item") == ["First item", "Second item"]
    assert len(structure.of_kind(spans, "kv")) == len(keys) == 8


PAGES = [
    "MORI DocID: 1346933\nCHAPTER ONE\nThe plan failed in the first week. The staff were told.\n"
    "Nothing was said about [REDACTED] until later.\n- 3 -",
    "MORI DocID: 1346933\nThe second page continues the account in some detail here.\nMore text follows.\n- 4 -",
    "MORI DocID: 1346933\nA third page, with a [REDACTED] name in it.\nEnd of the account.\n- 5 -",
    "MORI DocID: 1346933\nThe fourth page.\nStill more.\n- 6 -",
]


def _pdf_text():
    text, ranges, pos = "", [], 0
    for n, p in enumerate(PAGES, 20):
        if text:
            text += "\n\n"
        ranges.append({"page": n, "start": len(text), "end": len(text) + len(p)})
        text += p
    return text, ranges


def test_pdf_pages_furniture_and_redactions():
    text, ranges = _pdf_text()
    spans = adapters.pdf(text, ranges)
    assert not structure.problems(spans, len(text))
    assert [s["attrs"]["page"] for s in structure.of_kind(spans, "page")] == [20, 21, 22, 23]
    furn = _of(text, spans, "furniture")
    assert furn.count("MORI DocID: 1346933") == 4
    assert {"- 3 -", "- 4 -", "- 5 -", "- 6 -"} <= set(furn)
    assert _of(text, spans, "redacted") == ["[REDACTED]", "[REDACTED]"]
    assert all("MORI" not in p for p in _of(text, spans, "paragraph"))


def test_pdf_headings_come_from_line_height():
    text, ranges = _pdf_text()
    a = text.index("CHAPTER ONE")
    sizes = []
    for r in ranges:
        sizes += [{"start": s, "end": e, "size": 10.0} for s, e in adapters._lines(text, r["start"], r["end"]) if e > s]
    sizes = [x if x["start"] != a else {**x, "size": 16.0} for x in sizes]
    spans = adapters.pdf(text, ranges, sizes)
    assert _of(text, spans, "heading") == ["CHAPTER ONE"]
    assert structure.of_kind(spans, "heading")[0]["attrs"] == {"level": 1}


def test_pdf_text_with_form_feeds_has_pages():
    text = "\f".join(PAGES)
    spans = adapters.pdf(text)
    assert len(structure.of_kind(spans, "page")) == 4


def test_no_adapter_changes_the_text():
    text, ranges = _pdf_text()
    for spans in (adapters.plain(text), adapters.pdf(text, ranges)):
        assert not structure.problems(spans, len(text))
    assert text == _pdf_text()[0]


HTML = """<!doctype html><html><head><title>Al Waleed - Wikipedia</title></head><body>
<main id="content"><h1>Al Waleed</h1>
<table class="infobox vcard"><tbody>
<tr><th colspan="2" class="infobox-above">Al Waleed bin Talal</th></tr>
<tr><td colspan="2" class="infobox-image"><a href="/wiki/File:Al.jpg"><img src="//upload.example.org/al.jpg" alt="Portrait"></a>
<div class="infobox-caption">Al Waleed in 2015</div></td></tr>
<tr><th class="infobox-label">Born</th><td class="infobox-data">7 March 1955<br>Jeddah</td></tr>
<tr><th class="infobox-label">Alma mater</th><td class="infobox-data"><ul><li><a href="/wiki/Menlo_College">Menlo College</a></li><li>Syracuse University</li></ul></td></tr>
</tbody></table>
<p>Prince <a href="/wiki/Al_Waleed">Al Waleed</a> is a Saudi billionaire businessman and investor who founded the Kingdom Holding Company in 1980, a large conglomerate.<sup class="reference"><a href="#cite_note-1">[1]</a></sup> He was educated in Riyadh, Beirut and California, and later returned to Saudi Arabia to build his business empire.</p>
<h2>Career</h2>
<p>Al Waleed began his business career in 1979. See <a href="https://example.org/x?a=1">a source</a> and <a href="#top">top</a>. The company grew quickly through investments in banks, hotels and media worth many billions of dollars across the world.</p>
<ul><li>Citi stake</li><li>Four Seasons</li></ul>
<table><tr><th>Year</th><th>Rank</th></tr><tr><td>2008</td><td>19</td></tr></table>
<blockquote>A quoted passage from the press.</blockquote>
<h2>References</h2>
<ol class="references"><li id="cite_note-1">Forbes, 2017.</li></ol>
</main></body></html>"""


def test_html_adapter_spans():
    text, headline, heads, spans = webtext.html_structure(HTML, "en.wikipedia.org", base="https://en.wikipedia.org/wiki/Al_Waleed")
    assert (text, headline, heads) == webtext.html_text(HTML, "en.wikipedia.org")          # same text as ever
    assert not structure.problems(spans, len(text))
    assert [(s["attrs"]["level"], text[s["start"]:s["end"]]) for s in structure.of_kind(spans, "heading")] == [
        (1, "Al Waleed"), (2, "Career"), (2, "References")]
    kv = [text[s["start"]:s["end"]] for s in structure.of_kind(spans, "kv")]
    assert kv == ["Born: 7 March 1955; Jeddah", "Alma mater: Menlo College; Syracuse University"]
    assert _of(text, spans, "key") == ["Born", "Alma mater"]
    assert _of(text, spans, "value") == ["7 March 1955; Jeddah", "Menlo College; Syracuse University"]
    fig = structure.of_kind(spans, "figure")[0]
    assert text[fig["start"]:fig["end"]] == "Al Waleed in 2015" and fig["attrs"]["src"] == "https://upload.example.org/al.jpg"
    assert "Al Waleed in 2015" in _of(text, spans, "caption")
    hrefs = {text[s["start"]:s["end"]]: s["attrs"]["href"] for s in structure.of_kind(spans, "link")}
    assert hrefs == {"Menlo College": "https://en.wikipedia.org/wiki/Menlo_College",
                     "Al Waleed": "https://en.wikipedia.org/wiki/Al_Waleed", "a source": "https://example.org/x?a=1"}
    assert _of(text, spans, "ref") == ["[1]"]
    assert structure.of_kind(spans, "ref")[0]["attrs"]["target"] == "cite_note-1"
    assert _of(text, spans, "note") == ["Forbes, 2017."]
    assert _of(text, spans, "item") == ["Citi stake", "Four Seasons"]
    assert [s["attrs"]["ordered"] for s in structure.of_kind(spans, "list")] == [False, True]    # the infobox items are no list: they stay on their line
    assert len(structure.of_kind(spans, "table")) == 2 and "Year" in _of(text, spans, "cell")
    assert [s["attrs"]["header"] for s in structure.of_kind(spans, "cell")][:2] == [True, True]
    assert _of(text, spans, "quote") == ["A quoted passage from the press."]
    assert "Rank" in text and "cite_note" not in text


def test_html_without_a_known_address_keeps_only_absolute_links():
    text, _, _, spans = webtext.html_structure('<main><p>See <a href="/x">here</a> and <a href="https://a.org/">there</a>. '
                                               + "More words follow here to make this a real paragraph of text. " * 6 + "</p></main>")
    assert _of(text, spans, "link") == ["there"]


# ---- the kept source's sidecar -----------------------------------------------------------------------------------

def _keep(root, text, name="a.txt", url=None):
    f = root / name
    f.write_text(text, encoding="utf-8")
    doc, path, _ = sources.new_source(root, "src-a", {"file": str(f), **({"url": url} if url else {})})
    dst = root / sources.SOURCE_FILES / "src-a" / path.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(path.read_bytes())
    ent = root / ".hydra" / "sources" / "entries" / "src-a.json"
    ent.parent.mkdir(parents=True, exist_ok=True)
    ent.write_text(json.dumps([doc]), encoding="utf-8")
    sources.build_index(root, doc["id"])
    return doc["id"], dst


def test_build_structure_writes_a_sidecar_beside_the_file_and_is_idempotent(tmp_path):
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    sid, dst = _keep(root, TEXT)
    doc = sources.build_structure(root, sid)
    side = structure.sidecar_path(dst)
    assert structure.read(side) == doc and doc["adapter"] == docstructure.tag("plain")
    assert sources.structure_of(root, sid) == doc
    assert sources.build_structure(root, sid)["built"] == doc["built"]            # current: not built again
    assert dst.read_text(encoding="utf-8") == TEXT
    # the text changes: the stored spans no longer fit (offsets past the end), so they are rebuilt
    dst.write_text("# T\n\nShort.", encoding="utf-8")
    sources.build_index(root, sid)                                          # the kept text is read again where it is kept
    assert sources.structure_of(root, sid) is None
    assert [s["kind"] for s in sources.build_structure(root, sid)["spans"]] == ["heading", "paragraph"]


def test_a_kept_wikipedia_text_is_read_by_the_wikitext_adapter(tmp_path):
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    text, _ = webtext.wiki_text(WIKI)
    sid, _ = _keep(root, text, "al.txt", "https://en.wikipedia.org/wiki/Al_Waleed")
    doc = sources.build_structure(root, sid)
    assert doc["adapter"] == docstructure.tag("wikitext") and any(s["kind"] == "kv" for s in doc["spans"])


def test_an_html_sidecar_is_kept_while_it_fits(tmp_path):
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    text, _, _, spans = webtext.html_structure(HTML, "en.wikipedia.org", base="https://en.wikipedia.org/wiki/Al_Waleed")
    sid, dst = _keep(root, text)
    doc = sources.keep_structure(root, sid, spans, text)
    assert doc["adapter"] == docstructure.tag("html")
    assert sources.build_structure(root, sid, rebuild=True)["adapter"] == docstructure.tag("html")
    assert any(s["kind"] == "link" for s in sources.structure_of(root, sid)["spans"])
    dst.write_text("# T\n\nShort.", encoding="utf-8")                       # the text changes: the page spans no longer fit
    sources.build_index(root, sid)                                          # the kept text is read again where it is kept
    assert sources.build_structure(root, sid)["adapter"] == docstructure.tag("plain")


def test_the_ctl_subcommand_builds_and_reports(tmp_path, capsys):
    from hydra.sources import catalog
    root = tmp_path / "arch"
    (root / ".hydra").mkdir(parents=True)
    (root / "hydra.yaml").write_text("name: t\n", encoding="utf-8")
    sid, dst = _keep(root, TEXT)
    assert catalog.main([str(root), "structure", sid, "--rebuild"]) == 0
    assert "plain@1, 3 spans: heading 1, paragraph 2" in capsys.readouterr().out
    assert structure.sidecar_path(dst).is_file()
