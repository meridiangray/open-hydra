"""One short list of source kinds (.hydra/rules/sourcekinds.yaml): a saved `sourceKind` is held to it, a document without
one gets a kind from its hints, and the Sources page groups by family, else by the kind's label."""
import json

import pytest
from _checks_archive import P, make

from hydra.archive import layout
from hydra.checks import rules
from hydra.cli import init as hinit
from hydra.build import run as hbuild
from hydra.sources import kinds
from hydra.universe import build
from hydra.wiki import site
from hydra.wiki.pages import sourcebrowser


def test_the_list_is_short_and_has_one_fallback():
    got = kinds.load(None)
    assert list(got)[:3] == ["wiki", "book", "report"] and got["document"]["fallback"]
    assert sum(v["fallback"] for v in got.values()) == 1 and all(v["icon"] and v["label"] for v in got.values())
    assert kinds.fallback(None) == "document" and kinds.label(None, "nonsense") == "Document"


@pytest.mark.parametrize("doc,want", [
    ({}, "document"),
    ({"identifiers": ["isbn:9780000000002"]}, "book"),
    ({"identifiers": ["doi:10.1000/182"]}, "article"),
    ({"sourceUrl": ["https://en.wikipedia.org/wiki/X"]}, "wiki"),
    ({"publisher": ["English Wikipedia"]}, "wiki"),
    ({"title": ["Damage Assessment of the plant"]}, "report"),
    ({"title": ["A reporter's diary"]}, "document"),
    ({"mimeType": ["video/mp4"]}, "video"),
    ({"mimeType": ["audio/mpeg"]}, "audio"),
    ({"fileName": ["table.csv"]}, "dataset"),
    ({"schema": "Image"}, "image"),
    ({"schema": "Article"}, "web"),
    ({"author": ["Ida M. Tarbell"], "publisher": ["McClure, Phillips & CO."], "publishedAt": ["1904-11"]}, "book"),
    ({"author": ["A"], "publisher": ["B"], "publishedAt": ["2020"], "sourceUrl": ["https://b.com/x"]}, "document"),
    ({"author": ["A"], "publisher": ["B"]}, "document"),
    ({"sourceKind": ["letter"], "identifiers": ["isbn:1"]}, "letter"),     # a saved kind wins over a hint
    ({"sourceKind": ["sourcebook"]}, "document"),                       # an unlisted one is ignored
])
def test_a_kind_from_the_saved_value_or_the_hints(doc, want):
    assert kinds.of(None, doc) == want


def test_the_archives_own_file_replaces_the_shipped_one(tmp_path):
    (tmp_path / ".hydra" / "rules").mkdir(parents=True)
    (tmp_path / kinds.OWN).write_text("memo: {label: Memo, icon: file}\nother: {label: Other, icon: file, fallback: true}\n")
    assert kinds.keys(tmp_path) == ["memo", "other"] and kinds.of(tmp_path, {}) == "other"


def test_a_saved_kind_outside_the_list_is_an_error(tmp_path):
    recs = [P("d1", "Document", title="A", fileName="a.txt", sourceKind="Sourcebook"),
            P("d2", "Document", title="B", fileName="b.txt", sourceKind="book")]
    got = rules.rule_check(make(tmp_path, recs))["findings"]
    bad = [f for f in got if f["rule"] == "vocabularies.yaml: value"]
    assert [f["records"] for f in bad] == [["d1"]] and bad[0]["severity"] == "error"


def test_the_rule_file_is_checked_for_keys_the_loader_does_not_read():
    from hydra.archive import rulekeys
    assert rulekeys.unread({"x": {"label": "X", "colour": "red", "when": {"isbn": []}}}, kinds.READS) == [
        ("x.colour", "colour", tuple(kinds.READS["*"])), ("x.when.isbn", "isbn", kinds.HINTS)]


DOCS = [{"id": "tar", "schema": "Document", "properties": {"title": ["The History of the Standard Oil Company"],
                                                         "fileName": ["tarbell.txt"], "mimeType": ["text/plain"]}},
        {"id": "bk", "schema": "Document", "properties": {"title": ["Titan"], "fileName": ["titan.txt"], "sourceKind": ["book"]}},
        {"id": "pub", "schema": "Document", "properties": {"title": ["Gazette piece"], "fileName": ["g.txt"], "publisher": ["The Gazette"]}}]
ROWS = [{"id": "co", "schema": "Person", "properties": {"name": ["John Rockefeller"], "birthDate": ["1839"], "notes": ["Standard Oil was founded in 1870."], "sources": ["tar", "bk", "pub"]}}]


def test_the_sources_page_groups_by_family_else_by_kind(tmp_path):
    root = hinit.create(tmp_path / "a", name="kinds", prefix="kinds")
    (root / layout.SOURCE_ENTRIES).mkdir(parents=True, exist_ok=True)
    for d in DOCS:
        (root / layout.SOURCE_ENTRIES / f"{d['id']}.json").write_text(json.dumps([d]), encoding="utf-8")
    (root / layout.COLLECTIONS_DIR / "c.json").write_text(json.dumps(ROWS), encoding="utf-8")
    (root / layout.SOURCES_DIR / "citations.jsonl").write_text("".join(
        json.dumps({"record": "kinds:co", "source": f"kinds:{d['id']}", "quote": "Standard Oil was founded in 1870."}) + "\n" for d in DOCS), encoding="utf-8")
    hbuild.build_archive(root)
    build.build(root)
    groups = {d["title"]: d["group"] for d in sourcebrowser.catalog(site.Wiki(root))["documents"]}
    assert groups == {"The History of the Standard Oil Company": "Document", "Titan": "Book", "Gazette piece": "The Gazette"}
