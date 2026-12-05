"""hydra.sources.pagesplit and `read_pages`: the one page split, and the MCP-facing read of pages by number."""
import pytest

from hydra.api import sources as hsources
from hydra.api.errors import IngestError
from hydra.sources import pagesplit, sourceindex

TEXT = "\n\n".join(f"Paragraph {i} " + "word " * 120 for i in range(1, 30))


def test_pdf_pages_come_from_page_ranges_and_text_from_parts():
    read = {"text": "aaa\fbbb", "page_ranges": [{"page": 3, "start": 0, "end": 3}, {"page": 4, "start": 4, "end": 7}]}
    assert pagesplit.split_pages(read) == ({3: "aaa", 4: "bbb"}, False)
    parts, parted = pagesplit.split_pages({"text": TEXT}, 1000)
    assert parted and list(parts) == list(range(1, len(parts) + 1)) and "".join(parts.values()) == TEXT
    assert pagesplit.split_pages({"text": TEXT})[0] == pagesplit.parts_of({"text": TEXT}, pagesplit.PART_CHARS)


def test_api_sources_reexports_the_same_functions():
    assert hsources.split_pages is pagesplit.split_pages and hsources.parts_of is pagesplit.parts_of


def test_parse_pages():
    assert hsources.parse_pages("36-38") == [36, 37, 38]
    assert hsources.parse_pages("2, 5-6,2") == [2, 5, 6]
    for bad in ("x", "5-3", "", "1-"):
        with pytest.raises(IngestError):
            hsources.parse_pages(bad)


@pytest.fixture
def kept(monkeypatch):
    monkeypatch.setattr(hsources, "index", lambda root, sid: sourceindex.of_body_text({"id": sid}, TEXT) if sid == "doc-a" else None)


def test_read_pages_labels_pages_and_matches_the_split(kept, monkeypatch):
    split, parted = pagesplit.split_pages({"text": TEXT})
    assert parted and len(split) >= 5
    out = hsources.read_pages(None, "doc-a", pages="2-3", reach=0)
    assert out["pages"] == [2, 3] and out["parted"] and out["page_count"] == len(split)
    assert out["text"] == f"=== part 2 ===\n{split[2]}\n\n=== part 3 ===\n{split[3]}"
    one = hsources.read_pages(None, "doc-a", page=4, reach=1)
    assert one["pages"] == [3, 4, 5] and "=== part 3 (context) ===" in one["text"] and "=== part 4 ===" in one["text"]
    monkeypatch.setenv("HYDRA_PAGE_REACH", "2")
    assert hsources.read_pages(None, "doc-a", page=4)["pages"] == [2, 3, 4, 5, 6]
    monkeypatch.delenv("HYDRA_PAGE_REACH")
    assert hsources.read_pages(None, "doc-a", page=4)["pages"] == [3, 4, 5]          # default reach 1


def test_read_pages_errors(kept):
    with pytest.raises(IngestError, match="no kept source"):
        hsources.read_pages(None, "doc-none", page=1)
    with pytest.raises(IngestError, match="has parts 1-"):
        hsources.read_pages(None, "doc-a", page=999)
    with pytest.raises(IngestError):
        hsources.read_pages(None, "doc-a")
