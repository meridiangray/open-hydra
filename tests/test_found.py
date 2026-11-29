"""history/found.py and categories.py: what a kept source gave the archive, placed in the document (plans/trace.md §10).

Small archives built here cover the placing rules and the cache; the Draft's Tarbell book and mapsaud's Al Waleed and
Kingdom Holding sources (copies in C:/b78, or HYDRA_FOUND_DATA) are read when the copies are there."""
import json
import os
import shutil
from pathlib import Path

import pytest

from _template import copy_template  # noqa: E402
from hydra.api.sources import text_of, verbatim  # noqa: E402
from hydra.archive import layout  # noqa: E402
from hydra.archive.history import categories, found as foundmod  # noqa: E402
from hydra.schema import loader as schema  # noqa: E402

TEXT = ("Intro words that name nobody in particular. Mr. Rockefeller said \u201cwe sold at a sacrifice, and we were "
        "obliged to\u201d in 1868.\n\nLater the Atlantic and Great Western road, then under the Erie management, "
        "was complained to by Alexander, Scofield and Company in 1869.")
Q1 = "we sold at a sacrifice, and we were obliged to"
Q2 = "the Atlantic and Great Western road, then under the Erie management"
URL = "https://example.org/book"


def _write(root, name, rows):
    d = root / layout.COLLECTIONS_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(json.dumps(rows), encoding="utf-8")


@pytest.fixture
def arch(tmp_path):
    root = copy_template(tmp_path / "a")
    ent = root / layout.SOURCE_ENTRIES
    ent.mkdir(parents=True, exist_ok=True)
    (ent / "s.json").write_text(json.dumps([
        {"id": "doc-book", "schema": "Document",
         "properties": {"title": ["The Book"], "bodyText": [TEXT], "sourceUrl": [URL]}}]), encoding="utf-8")
    _write(root, "c.json", [
        {"id": "per-rock", "schema": "Person", "properties": {"name": ["Mr. Rockefeller"], "sources": ["doc-book"],
                                                               "notes": [Q1]}},
        {"id": "evt-late", "schema": "Event", "properties": {"name": ["The complaint"], "sources": ["doc-book"],
                                                              "notes": [Q2, Q1]}},
        {"id": "evt-gone", "schema": "Event", "properties": {"name": ["Not in the text"], "sources": ["doc-book"], "date": ["1871-05"],
                                                              "notes": ["A sentence that the kept text never says at all."]}},
        {"id": "own-url", "schema": "Ownership", "properties": {"owner": ["per-rock"], "asset": ["ves-1"],
                                                                  "sourceUrl": [URL], "notes": ["Nothing here is quoted."]}},
        {"id": "ves-1", "schema": "Vessel", "properties": {"name": ["Maid of Erie"], "sources": ["doc-other"]}},
        {"id": "per-page", "schema": "Person", "properties": {"name": ["Mr. Page"], "sources": ["doc-book"]}},
        {"id": "per-other", "schema": "Person", "properties": {"name": ["Other"], "sources": ["doc-other"]}}])
    (root / layout.SOURCES_DIR / "citations.jsonl").write_text(json.dumps(
        {"record": "a:per-page", "source": "a:doc-book", "pdfPages": "7"}) + "\n", encoding="utf-8")
    return root


def rows_of(root):
    return {r["record"]: r for r in foundmod.found(root, "doc-book")["rows"]}


def test_a_quote_is_placed_where_the_text_has_it_curly_quotes_and_all(arch):
    r = rows_of(arch)["per-rock"]
    assert (r["placed"], r["by"], r["cat"], r["field"]) == ("quote", "id", "ent", "notes")
    assert TEXT[slice(*r["at"])].replace("\u201c", "").replace("\u201d", "") == r["quote"]
    assert r["at"][0] == TEXT.index(Q1)


def test_a_link_sits_at_its_first_quote_in_the_record_and_keeps_the_others(arch):
    r = rows_of(arch)["evt-late"]
    assert (r["cat"], r["placed"], r["at"][0]) == ("event", "quote", TEXT.index(Q2))
    assert [m["at"][0] for m in r["more"]] == [TEXT.index(Q1)]


def test_a_quote_not_in_the_text_is_unplaced_not_dropped(arch):
    r = rows_of(arch)["evt-gone"]
    assert (r["placed"], r["at"], r["quote"]) == (None, None, None)
    assert r["claimed"].startswith("A sentence")


def test_records_are_found_by_id_or_by_url_and_only_those(arch):
    r = rows_of(arch)
    assert {k: v["by"] for k, v in r.items()} == {"per-rock": "id", "evt-late": "id", "evt-gone": "id",
                                                  "own-url": "url", "per-page": "id"}


def test_a_record_citing_a_page_is_placed_by_page_after_the_quoted_ones_and_before_the_unplaced(arch):
    out = foundmod.found(arch, "doc-book")
    assert [(r["record"], r["placed"]) for r in out["rows"]] == [
        ("per-rock", "quote"), ("evt-late", "quote"), ("per-page", "page"), ("evt-gone", None), ("own-url", None)]
    assert out["counts"] == {"quote": 2, "page": 1, "name": 0, "unplaced": 2}


def test_ownership_goes_to_holdings_when_the_asset_is_one(arch):
    assert rows_of(arch)["own-url"]["cat"] == "hold"


def test_the_time_order_lists_every_row(arch):
    out = foundmod.found(arch, "doc-book")
    assert sorted(out["by_time"]) == sorted(r["record"] for r in out["rows"])


def test_the_second_call_reads_the_cache(arch, monkeypatch):
    first = foundmod.found(arch, "doc-book")
    monkeypatch.setattr(foundmod, "_compute", lambda *a: pytest.fail("computed again"))
    assert foundmod.found(arch, "doc-book") == first
    assert (arch / layout.CACHE_DIR / "found" / "doc-book.json").is_file()


def test_a_changed_record_or_text_invalidates_the_cache(arch):
    foundmod.found(arch, "doc-book")
    p = arch / layout.COLLECTIONS_DIR / "c.json"
    rows = json.loads(p.read_text(encoding="utf-8"))
    rows[2]["properties"]["notes"] = ["Intro words that name nobody in particular."]
    p.write_text(json.dumps(rows), encoding="utf-8")
    assert rows_of(arch)["evt-gone"]["placed"] == "quote"
    e = arch / layout.SOURCE_ENTRIES / "s.json"
    doc = json.loads(e.read_text(encoding="utf-8"))
    doc[0]["properties"]["bodyText"] = [TEXT.replace("Intro words", "Opening words")]
    e.write_text(json.dumps(doc), encoding="utf-8")
    assert rows_of(arch)["evt-gone"]["placed"] is None


def test_the_categories_cover_the_draft_table():
    schema.load()
    assert [c[0] for c in categories.CATEGORIES] == ["src", "ent", "org", "kin", "post", "geo", "event", "hold", "key",
                                                     "cite", "img", "rev"]
    got = {n: categories.category(n) for n in ["Person", "Company", "Directorship", "Family", "Occupancy", "GeoLink",
                                               "Place", "Event", "Debt", "Vessel", "Article"]}
    assert got == {"Person": "ent", "Company": "ent", "Directorship": "org", "Family": "kin", "Occupancy": "post",
                   "GeoLink": "geo", "Place": "geo", "Event": "event", "Debt": "event", "Vessel": "hold",
                   "Article": None}
    assert categories.category("Ownership", "Company") == "org" and categories.category("Ownership", "Vessel") == "hold"


# ---- real data: copies of the Draft and mapsaud --------------------------------------------------------------------

DATA = Path(os.environ.get("HYDRA_FOUND_DATA", "C:/b78"))
real = pytest.mark.skipif(not (DATA / "draft").is_dir() or not (DATA / "mapsaud").is_dir(), reason="no data copies")


@pytest.fixture(scope="module")
def draft(tmp_path_factory):
    dst = tmp_path_factory.mktemp("d") / "draft"
    shutil.copytree(DATA / "draft", dst, ignore=shutil.ignore_patterns("found"))
    return dst


@pytest.fixture(scope="module")
def mapsaud(tmp_path_factory):
    dst = tmp_path_factory.mktemp("m") / "mapsaud"
    shutil.copytree(DATA / "mapsaud", dst, ignore=shutil.ignore_patterns("found"))
    return dst


@real
def test_tarbells_records_come_in_page_order_with_each_quote_where_the_text_has_it(draft):
    out = foundmod.found(draft, "doc-dffqhbabmm")
    text = text_of(draft, "doc-dffqhbabmm")
    placed = [r for r in out["rows"] if r["at"]]
    assert len(out["rows"]) >= 112 and len(placed) == len(out["rows"]) - out["counts"]["unplaced"]
    assert [r["at"][0] for r in placed] == sorted(r["at"][0] for r in placed)
    assert all(verbatim(r["quote"], [text[slice(*r["at"])]]) and len(" ".join(text[slice(*r["at"])].split())) == len(" ".join(r["quote"].split()))
               for r in placed if r["placed"] == "quote")
    assert out["counts"]["quote"] > 100


@real
def test_the_al_waleed_article_gives_the_drafts_rows(mapsaud):
    out = foundmod.found(mapsaud, "doc-gn2vem43t2")
    assert out["counts"]["quote"] >= 17 and out["counts"]["name"] >= 11 and out["counts"]["unplaced"] >= 3
    assert any(r["cat"] == "org" and r["schema"] == "Ownership" and r["by"] == "url" and r["placed"] == "quote"
               for r in out["rows"])
    assert all(r["saved"] for r in out["rows"])


@real
def test_kingdom_holding_places_its_holdings_list(mapsaud):
    out = foundmod.found(mapsaud, "doc-pz0psam74m")
    assert out["counts"]["quote"] >= 8 and out["counts"]["unplaced"] >= 1
    assert [r["at"][0] for r in out["rows"] if r["at"]] == sorted(r["at"][0] for r in out["rows"] if r["at"])
