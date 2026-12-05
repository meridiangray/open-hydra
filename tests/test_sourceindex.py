"""hydra.sources.sourceindex and hydra.api.sources.index: a kept source's text and pages, extracted once when it is kept."""
import json

import pytest

from hydra.api import sources as hs
from hydra.api.errors import IngestError
from hydra.archive import layout, vcs
from hydra.operations import apply_sources
from hydra.cli import init as hinit
from hydra.sources import sourceindex

from test_operations_apply import item, pdf

PAGES = ["First page words here.\n\n1", "Second page: “the quick brown fox jumped\nover the lazy dog” and more\n\n2",
         "Third page ends it.\n\n3"]


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    vcs.commit(root, "start", kind="edits")
    return root


def _entry(root, sid):
    return hs.existing_source(root, sid)


def test_keeping_a_text_file_writes_its_index_beside_it(arch, tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    (d / "a.txt").write_text("Alpha beta gamma delta.\n\nEpsilon zeta eta theta iota kappa.\n", encoding="utf-8")
    out = apply_sources(arch, [item(d, "a.txt")])
    sid = out["ids"][0]
    folder = arch / layout.SOURCE_FILES_DIR / "import"
    assert (folder / "a.txt.text.txt").is_file() and (folder / "a.txt.index.json").is_file()
    got = hs.index(arch, sid)
    assert got.kind == "parts" and got.pages == 1 and got.text == hs.text_of(arch, sid)
    assert got.page(1) == got.text and got.page(2) is None and got.ranges == [] and got.sections == []
    hit = got.locate("epsilon  ZETA".replace("ZETA", "zeta"))
    assert hit is None                                       # folding keeps case
    hit = got.locate("Epsilon zeta eta theta")
    assert got.text[hit["start"]:hit["end"]] == "Epsilon zeta eta theta" and hit["page"] == 1 and hit["span"] == "1"


def test_a_pdf_is_read_once_and_answers_pages_labels_and_quotes(arch, tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    (d / "p.pdf").write_bytes(pdf("only page"))
    sid = apply_sources(arch, [item(d, "p.pdf")])["ids"][0]
    got = hs.index(arch, sid)
    assert got.kind == "pages" and got.pages == 1 and got.page(1) == "only page" and got.ranges[0]["page"] == 1
    assert got.locate("only page")["span"] == "1"
    (arch / layout.SOURCE_FILES_DIR / "import" / "p.pdf").unlink()           # the file is not read again
    assert hs.text_of(arch, sid) == "only page" and hs.page_ranges_of(arch, sid) == got.ranges


def test_pages_labels_quotes_over_a_page_break_and_sections(arch):
    text = "\n\n".join(PAGES)
    ranges, pos = [], 0
    for n, p in enumerate(PAGES, 1):
        ranges.append({"page": n, "start": pos, "end": pos + len(p)})
        pos += len(p) + 2
    entry = {"id": "doc-x", "collection": "c", "properties": {"fileName": ["x.pdf"]}}
    sourceindex.write(arch, entry, text, ranges, "test", 3)
    got = sourceindex.read(arch, entry)
    assert got.pages == 3 and got.page(2) == PAGES[1] and got.page(4) is None and got.words[1] == 5
    assert got.locate('"the quick brown fox jumped over the lazy dog"')["span"] == "2"
    assert got.locate('Second page: "the quick')["page"] == 2
    cross = got.locate("and more 2 Third page")
    assert cross["span"] == "2-3" and cross["page"] == 2
    assert got.locate("not anywhere in this text") is None
    spans = [{"kind": "heading", "start": 0, "end": 10, "attrs": {"level": 1}},
             {"kind": "heading", "start": ranges[1]["start"], "end": ranges[1]["start"] + 11, "attrs": {"level": 1}}]
    assert sourceindex.build_sections(text, ranges, spans) == [{"title": "First page", "a": 1, "b": 1},
                                                                {"title": "Second page", "a": 2, "b": 3}]


def test_a_changed_or_missing_index_is_not_read(arch):
    entry = {"id": "doc-y", "collection": "c", "properties": {"fileName": ["y.txt"]}}
    assert sourceindex.read(arch, entry) is None
    sourceindex.write(arch, entry, "Some words in a text.", [], "test")
    assert sourceindex.read(arch, entry).text == "Some words in a text."
    (arch / layout.SOURCE_FILES_DIR / "c" / "y.txt.text.txt").write_bytes(b"other")
    assert sourceindex.read(arch, entry) is None


def test_a_source_kept_before_the_index_asks_for_the_backfill_and_the_backfill_writes_it(arch, tmp_path):
    folder = arch / layout.SOURCE_FILES_DIR / "old"
    folder.mkdir(parents=True)
    (folder / "o.txt").write_text("Old words kept long ago in a file.", encoding="utf-8")
    (arch / layout.SOURCE_ENTRIES).mkdir(parents=True, exist_ok=True)
    (arch / layout.SOURCE_ENTRIES / "old.json").write_text(json.dumps([
        {"id": "doc-old", "schema": "Document", "properties": {"title": ["Old"], "fileName": ["o.txt"]}},
        {"id": "doc-body", "schema": "Document", "properties": {"title": ["B"], "bodyText": ["Words only in the entry."]}}]),
        encoding="utf-8")
    with pytest.raises(IngestError, match="hydra index sources"):
        hs.text_of(arch, "doc-old")
    assert hs.text_of(arch, "doc-body") == "Words only in the entry."        # no file to extract: the entry is the text
    got = hs.backfill(arch)
    assert got["built"] == 2 and got["failed"] == []
    assert hs.text_of(arch, "doc-old") == "Old words kept long ago in a file."
    assert hs.backfill(arch)["kept"] == 2
    assert hs.verbatim("old WORDS kept", [hs.text_of(arch, "doc-old")]) is False
    assert hs.verbatim("Old words kept", [hs.text_of(arch, "doc-old")]) is True
