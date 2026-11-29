"""wikipull.py (B127): a Wikipedia article's citations kept (cache format 4) and drawn: markers in the text, a References section."""
import re
from pathlib import Path

from hydra.wiki.pages import wikipull

IMAGES = (Path(__file__).parent / "fixtures" / "wikipedia_parse_images.html").read_text(encoding="utf-8")
HOST = "en.wikipedia.org"
URL = "https://en.wikipedia.org/wiki/Al_Waleed"


def test_the_markers_stay_in_the_text_and_every_note_is_kept_with_its_links():
    text, _, _, refs = wikipull.parse_all(IMAGES, HOST)
    assert "is a Saudi investor.[^cite_note-forbes-1 1]" in text
    assert "in 1979.[^cite_note-forbes-1 1][^cite_note-2 2]" in text and "the Savoy.[^cite_note-3 a]" in text
    assert [r["id"] for r in refs] == ["cite_note-3", "cite_note-forbes-1", "cite_note-2"]       # reading order, the notes group first
    by = {r["id"]: r["text"] for r in refs}
    assert by["cite_note-3"] == "Bought through Kingdom Holding; see [Kingdom Holding](https://en.wikipedia.org/wiki/Kingdom_Holding_Company)."
    assert by["cite_note-forbes-1"] == '["Alwaleed bin Talal"](https://www.forbes.com/profile/alwaleed/). *Forbes*. Retrieved 3 May 2020.'
    assert by["cite_note-2"] == "Smith, J. (2010). *The Kingdom*. ISBN 978-0-00-000000-0."       # the back-link and the Special: link go
    assert "References" not in text and "Bought through" not in text and "Notes" not in text.split("\n")      # the sections stay dropped


def test_a_marker_in_the_infobox_or_a_caption_is_not_a_mark():
    page = ('<table class="infobox"><tr><th>Type</th><td>Public<sup class="reference"><a href="#cite_note-1">[1]</a></sup></td></tr></table>'
            '<p>Text.<sup class="reference"><a href="#cite_note-1">[1]</a></sup></p>'
            '<ol class="references"><li id="cite_note-1"><span class="reference-text">One.</span></li></ol>')
    text, box, _, refs = wikipull.parse_all(page, HOST)
    assert box["rows"] == [{"label": "Type", "value": "Public"}] and text == "Text.[^cite_note-1 1]" and refs == [{"id": "cite_note-1", "text": "One."}]


def test_retrieve_keeps_format_4_with_the_notes_and_a_copy_without_them_draws_none(tmp_path):
    def get(url):
        return {"parse": {"title": "Al Waleed", "revid": 9, "text": IMAGES, "properties": {"wikibase_item": "Q2"}}}
    got = wikipull.retrieve(tmp_path, "b1", URL, get=get, fetch=lambda u: b"")
    assert got["format"] == 4 and len(got["refs"]) == 3 and wikipull.stored(tmp_path, "b1") == got
    old = {k: v for k, v in got.items() if k != "refs"}
    old["text"] = re.sub(r"\[\^[^\]]*\]", "", old["text"])
    out = wikipull.html({**old, "format": 3})
    assert "wp-ref" not in out and "wp-refs" not in out and "References" not in out


def test_the_article_links_each_marker_to_its_note_and_each_note_back_to_every_place_it_was_read(tmp_path):
    got = wikipull.retrieve(tmp_path, "b1", URL, get=lambda u: {"parse": {"title": "A", "revid": 9, "text": IMAGES}}, fetch=lambda u: b"")
    out = wikipull.html(got)
    body, refs = out.split("<h3 id=wp-references>References</h3>")
    assert body.count("<sup class='fn wp-ref'>") == 4
    assert "<a id='wpr-cite_note-forbes-1-1' href='#wpn-cite_note-forbes-1' title='Reference'>[1]</a>" in body
    assert "<a id='wpr-cite_note-forbes-1-2' href='#wpn-cite_note-forbes-1'" in body
    assert refs.index("id='wpn-cite_note-3'") < refs.index("id='wpn-cite_note-forbes-1'") < refs.index("id='wpn-cite_note-2'")
    two = refs.split("id='wpn-cite_note-forbes-1'")[1].split("</li>")[0]
    assert "<span class=wp-lab>1</span>" in two and ">a</a><a href='#wpr-cite_note-forbes-1-2'" in two and ">b</a>" in two     # read in two places: a, b
    one = refs.split("id='wpn-cite_note-2'")[1].split("</li>")[0]
    assert "<a href='#wpr-cite_note-2-1' aria-label='Back to the text'>^</a>" in one and "<em>The Kingdom</em>" in one
    assert "<span class=wp-lab>a</span>" in refs.split("id='wpn-cite_note-3'")[1]
    assert "<a href='https://www.forbes.com/profile/alwaleed/' rel=noreferrer>" in refs                  # an external link: the page's off-site handling takes it
    assert "<script" not in out and "<img src='https://" not in out
