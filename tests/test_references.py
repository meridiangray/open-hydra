"""D3: an entry's References (Notes / Direct / Indirect, one cite template each) and a source's own page."""
import json
import re

import pytest

from hydra.build import run as hbuild  # noqa: E402
from hydra.archive import layout  # noqa: E402
from hydra.cli import init as hinit  # noqa: E402
from hydra.universe import build  # noqa: E402
from hydra.wiki import site  # noqa: E402
from hydra.wiki.links import Links
from hydra.wiki.pages import sourcebrowser  # noqa: E402

SOURCE = {"id": "gaz", "schema": "Document", "properties": {
    "title": ["The Fairbank Papers"], "author": ["Ada Quill"], "publisher": ["The Gazette"], "publishedAt": ["1987-10-30"],
    "sourceUrl": ["https://example.org/papers.pdf"], "summary": ["A study of the Fairbank trading houses."],
    "retrievedAt": ["2026-10-23"], "mimeType": ["application/pdf"], "fileName": ["scan-0042.pdf"],
    "contentHash": ["e5acaf72330a527a867c71615f220e61cb4f148e"], "fileSize": ["5712289"],
    "processingAgent": ["hydra-mcp files.read"], "processingStatus": ["text extracted; sha1 of the text fc6bd273"]}}
ROWS = [{"id": "gid", "schema": "Person", "properties": {"name": ["Gideon Fairbank"], "birthDate": ["1801"], "sources": ["gaz"],
                                                         "notes": ["Born in Salem to a merchant family."]}},
        {"id": "lph", "schema": "Company", "properties": {"name": ["Loyal Provisions"]}},
        {"id": "own", "schema": "Ownership", "properties": {"owner": ["gid"], "asset": ["lph"], "sources": ["gaz"]}}]


@pytest.fixture(scope="module")
def wiki(tmp_path_factory):
    root = hinit.create(tmp_path_factory.mktemp("r") / "a", name="refs", prefix="refs")
    (root / layout.SOURCE_ENTRIES).mkdir(parents=True, exist_ok=True)
    (root / layout.SOURCE_ENTRIES / "gaz.json").write_text(json.dumps([SOURCE]), encoding="utf-8")
    (root / layout.COLLECTIONS_DIR / "c.json").write_text(json.dumps(ROWS), encoding="utf-8")
    (root / layout.SOURCES_DIR / "citations.jsonl").write_text(json.dumps(
        {"record": "refs:gid", "source": "refs:gaz", "pages": "23", "quote": "Born in Salem to a merchant family."}) + "\n",
        encoding="utf-8")
    hbuild.build_archive(root)                            # the claims the machine fields are read from
    build.build(root)
    return site.Wiki(root)


def render(w, title):
    body = next(b for b, p in w.pages.items() if p["title"] == title)
    return w.render_page(Links(static=False), body), body


def test_a_reference_reads_like_a_cite_template(wiki):
    html, _ = render(wiki, "Gideon Fairbank")
    refs = re.search(r"<ol class=refs.*?</ol>", html, re.S).group(0)
    text = re.sub(r"<[^>]+>", "", refs)
    assert "Ada Quill. “The Fairbank Papers.” The Gazette, 30 Oct 1987." in text
    assert "Retrieved 23 Oct 2026." in text
    assert "<i>The Gazette</i>" in refs and "href='https://example.org/papers.pdf'" in refs
    assert "Cited from" not in html


def test_three_toggles_and_the_footnote_anchors(wiki):
    html, _ = render(wiki, "Gideon Fairbank")
    assert "data-on='direct'" in html and "role=group" in html
    assert re.findall(r"data-g=(notes|direct|indirect) aria-pressed", html) == ["notes", "direct", "indirect"]
    for n in re.findall(r"href='#cite-(\d+)'", html):
        assert f"id='cite-{n}'" in html                   # every footnote mark has its target
    li = re.search(r"<li id='cite-1'[^>]*>", html).group(0)
    assert "data-g='notes direct'" in li and "hidden" not in li      # Direct is on: a quote that cites a source shows
    assert "<q>Born in Salem to a merchant family.</q>" in html       # the quote is there for Notes
    assert "data-g='indirect'" in html and re.search(r"data-g='indirect' hidden", html)


def test_the_source_page_is_a_card_not_a_record_dump(wiki):
    html, body = render(wiki, "The Fairbank Papers")
    text = re.sub(r"<[^>]+>", " ", html)
    for want in ("Ada Quill", "The Gazette", "30 Oct 1987", "example.org", "A study of the Fairbank trading houses.", "Cited by",
                 "Gideon Fairbank", "p. 23"):
        assert want in text
    assert "<b>Summary</b>" in html                                     # the agent's words are labelled, never quoted
    assert "sc-sum" in html and "<q>A study" not in html
    file = re.search(r"<details class='src-file m-only'>.*?</details>", html, re.S).group(0)   # the Editor view's block
    assert "e5acaf72330a527a867c71615f220e61cb4f148e" in file and "text extracted" in file
    outside = html.replace(file, "")
    for machine in ("e5acaf72330a527a867c71615f220e61cb4f148e", "5712289", "scan-0042.pdf", "application/pdf"):
        assert machine not in outside


def test_the_day_reads_as_a_date():
    assert sourcebrowser.day("1987-10-30") == "30 Oct 1987"
    assert sourcebrowser.day("1987-10") == "Oct 1987" and sourcebrowser.day("1987") == "1987"
    assert sourcebrowser.day("c. 1748") == "c. 1748"


def test_a_source_that_nobody_kept_shows_no_id(wiki):
    from hydra.wiki.views import methods as views, pagectx
    ci = {"docs": [{"title": "doc-abc123xyz", "h": None}], "urls": []}
    assert views._sources_of(ci, pagectx.Ctx(wiki, Links(static=False), next(iter(wiki.pages.values())))) == []
