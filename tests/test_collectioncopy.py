"""collectioncopy: a collection copied into another archive (Apollo's drag onto an archive) with its records, the records
they point at, their sources and citations, in one history step; a record the target holds by H is linked, not copied;
the source archive never changes."""
import hashlib
import json

import pytest
import yaml

from _template import copy_template  # noqa: E402
from hydra.api import mint  # noqa: E402
from hydra.archive import collections_io, layout, manifest  # noqa: E402
from hydra.build import run as build  # noqa: E402
from hydra.records import collectioncopy as cc  # noqa: E402
from hydra.records.collectionops import OpError  # noqa: E402
from hydra.sources import citations  # noqa: E402
from hydra.universe import build as ubuild, layer  # noqa: E402

TEXT = b"Ann Lee worked for Acme Corp from 1990 to 1995, as the source says plainly here.\n"
DOC1 = mint.document_id(hashlib.sha1(TEXT).hexdigest())
DOC2 = mint.document_id(hashlib.sha1(b"Bob Ray worked for Acme Corp too.").hexdigest())


def person(i, name, **props):
    return {"id": i, "schema": "Person", "properties": {"name": [name], **props}}


def emp(i, who, where, start):
    return {"id": i, "schema": "Employment", "properties": {"employee": [who], "employer": [where], "startDate": [start]}}


def archive(root, prefix, uid, title, colls: dict, entries=None, cites=()):
    root = copy_template(root)
    (root / "universe").mkdir()
    (root / "universe" / "universe.yaml").write_text(f"title: {title}\nuid: {uid}\nmembers:\n  self: {{}}\n", encoding="utf-8")
    doc = yaml.safe_load((root / layout.MANIFEST).read_text(encoding="utf-8"))
    doc.update(name=title, prefix=prefix)
    (root / layout.MANIFEST).write_text(yaml.safe_dump(doc), encoding="utf-8")
    for n, recs in colls.items():
        collections_io.write(collections_io.path(root, n), recs, False)
    for n, recs in (entries or {}).items():
        f = root / layout.SOURCE_ENTRIES / f"{n}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(recs, indent=1), encoding="utf-8")
    if cites:
        (root / citations.PATH).write_text("".join(json.dumps(c) + "\n" for c in cites), encoding="utf-8")
    cap: dict = {}
    build.build_archive(root, capture=cap)
    ubuild.build(root, capture=cap)
    return root


@pytest.fixture
def src(tmp_path):
    entries = {"people": [
        {"id": DOC1, "schema": "Document", "properties": {"title": ["Ann's file"], "fileName": ["a.txt"],
                                                          "contentHash": [hashlib.sha1(TEXT).hexdigest()]}},
        {"id": DOC2, "schema": "Document", "properties": {"title": ["Bob's note"], "bodyText": ["Bob Ray worked for Acme Corp too."]}}]}
    root = archive(tmp_path / "src", "case", "abcdefgh", "Case", {
        "people": [person("ann", "Ann Lee", sources=[DOC1]), person("bob", "Bob Ray", sources=[DOC2]),
                   emp("e1", "ann", "acme", "1990"), emp("e2", "bob", "acme", "1991")],
        "orgs": [{"id": "acme", "schema": "Company", "properties": {"name": ["Acme Corp"]}},
                 {"id": "zeta", "schema": "Company", "properties": {"name": ["Zeta Ltd"]}}]},
        entries, [{"record": "case:ann", "source": f"case:{DOC1}", "pdfPages": "1", "quote": TEXT.decode().strip()},
                  {"record": "case:e2", "source": f"case:{DOC2}", "quote": "Bob Ray worked for Acme Corp too."}])
    files = root / layout.SOURCE_FILES_DIR / "people"
    files.mkdir(parents=True)
    (files / "a.txt").write_bytes(TEXT)
    (files / "a.txt.structure.json").write_text('{"version": 1}', encoding="utf-8")
    (root / layout.NOTES_DIR).mkdir(parents=True, exist_ok=True)
    (root / layout.NOTES_DIR / f"{DOC1}.md").write_text("Ann's file: one page.\n", encoding="utf-8")
    manifest.set_collection(root, "people", title="People", views={"timeline": True, "graph": {"focus": "H-0123456789ab"}})
    return root


@pytest.fixture
def dst(tmp_path, src):
    """A target that holds Bob already: its record is pinned to Bob's H in the source universe."""
    bob = layer.h_of_records(src)["case:bob"]
    return archive(tmp_path / "dst", "dest", "mnpqrstv", "Dest",
                   {"people": [person("cy", "Bob Ray", upstream=[f"abcdefgh:H-{bob}"])]})


DERIVED = (".hydra/parsed", ".hydra/cache", "universe/.parsed")


def snapshot(root):
    """Every authored file's bytes (a read may refresh a derived cache)."""
    return {k: p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
            and not (k := p.relative_to(root).as_posix()).startswith(DERIVED)}


def test_preview_writes_nothing_and_counts(src, dst):
    before_s, before_d = snapshot(src), snapshot(dst)
    out = cc.copy(src, "people", dst)
    assert out["changed"] is False and "next" in out
    assert out["to"] == "people-2"                              # the target has a `people` of its own
    assert (out["records"], out["brought"], out["linked"], out["sources"], out["citations"]) == (4, 1, 1, 2, 2)
    assert snapshot(src) == before_s and snapshot(dst) == before_d


def test_copy_carries_records_sources_and_citations(src, dst):
    before_s = snapshot(src)
    ann_h = layer.h_of_records(src)["case:ann"]
    out = cc.copy(src, "people", dst, confirm=True, who="t")
    assert out["changed"] and out["snapshot"] and out["to"] == "people-2"
    assert snapshot(src) == before_s                             # the source never changes
    recs = {r["properties"]["name"][0] if "name" in r["properties"] else r["id"]: r
            for r in collections_io.read(collections_io.path(dst, "people-2"))[0]}
    ann, acme = recs["Ann Lee"], recs["Acme Corp"]
    assert ann["id"] != "ann" and mint.is_minted(ann["id"])
    assert ann["properties"]["upstream"] == [f"abcdefgh:H-{ann_h}"] and ann["properties"]["sources"] == [DOC1]
    assert "Bob Ray" not in recs and "Zeta Ltd" not in recs     # Bob is linked; Zeta nobody points at
    emps = sorted((r for r in recs.values() if r["schema"] == "Employment"), key=lambda r: r["properties"]["startDate"])
    assert emps[0]["properties"]["employee"] == [ann["id"]] and emps[0]["properties"]["employer"] == [acme["id"]]
    assert emps[1]["properties"]["employee"] == ["dest:cy"]      # the target's own Bob
    assert "upstream" not in emps[0]["properties"]                # a relationship carries none
    doc = manifest.read(dst)["collections"]["people-2"]
    assert doc["title"] == "People" and doc["views"] == {"timeline": True, "graph": True} and doc["prefix"] == "dest"
    kept = json.loads((dst / layout.SOURCE_ENTRIES / "people-2.json").read_text(encoding="utf-8"))
    assert sorted(e["id"] for e in kept) == sorted([DOC1, DOC2])
    files = dst / layout.SOURCE_FILES_DIR / "people-2"
    assert (files / "a.txt").read_bytes() == TEXT and (files / "a.txt.structure.json").is_file()
    assert (dst / layout.NOTES_DIR / f"{DOC1}.md").is_file()
    got = citations.load(dst)
    assert got[(f"dest:{ann['id']}", f"dest:{DOC1}")]["pdfPages"] == "1"
    assert (f"dest:{emps[1]['id']}", f"dest:{DOC2}") in got
    assert "manifest" not in collections_io.names(dst) and f"dest:{ann['id']}" in layer.h_of_records(dst)


def test_a_second_copy_links_everything(src, dst):
    cc.copy(src, "people", dst, confirm=True)
    before = snapshot(dst)
    out = cc.copy(src, "people", dst, confirm=True)
    assert out["changed"] is False and out["records"] == 0 and out["linked"] == 5
    assert snapshot(dst) == before


def test_a_source_the_target_keeps_is_not_copied_again(src, dst, tmp_path):
    cc.copy(src, "people", dst, confirm=True)
    manifest.set_collection(src, "orgs", title="Orgs")
    out = cc.copy(src, "orgs", dst)
    assert out["sources"] == 0 and out["records"] == 1         # acme is linked by its H; zeta has no source


def test_refusals(src, dst):
    for args, why in (((src, "people", src), "same archive"), ((src, "nope", dst), "no such collection")):
        with pytest.raises(OpError) as e:
            cc.copy(*args)
        assert e.value.error == why and e.value.do


def test_a_failed_rebuild_puts_everything_back(src, dst, monkeypatch):
    before = snapshot(dst)
    real = cc._rebuild
    calls = []

    def boom(root):
        calls.append(root)
        if len(calls) == 1:
            raise RuntimeError("boom")
        real(root)
    monkeypatch.setattr(cc, "_rebuild", boom)
    with pytest.raises(OpError, match="failed"):
        cc.copy(src, "people", dst, confirm=True)
    assert snapshot(dst) == before
