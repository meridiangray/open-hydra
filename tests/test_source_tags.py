"""The Sources page: type tags from what we know of a source, and the extraction note never shown as a quote."""
from hydra.sources import citations
from hydra.wiki.pages import sourcebrowser


def keys(**d):
    return [t["key"] for t in sourcebrowser.tags({"url": "", **d})]


def test_wikipedia_article():
    assert keys(schema="Article", url="https://en.wikipedia.org/wiki/X", kind="saved") == ["wikipedia"]


def test_pdf_document():
    assert keys(schema="Document", mime="application/pdf", file="a.pdf") == ["pdf", "document"]


def test_pdf_by_extension_only():
    assert keys(url="https://x.org/files/a.pdf", kind="link") == ["pdf"]


def test_media_and_data():
    assert keys(mime="image/png") == ["image"]
    assert keys(file="c.mp4") == ["video"]
    assert keys(schema="Audio") == ["audio"]
    assert keys(file="t.csv") == ["dataset"]


def test_web_page():
    assert keys(url="https://example.com/story", kind="link") == ["web"]


def test_extraction_note_hidden():
    note = "sha1 of the text extracted from this file: fc6bd273776287a8ad83e4de808502e683475cfa"
    assert citations.shown_quote(note) == ""
    assert citations.shown_quote(f"{note}\nReal words.") == "Real words."
    assert citations.shown_quote("A quote") == "A quote"
