"""hydra.operations: the applier keeps the sources an import proposed, through the api pipeline, as one history step."""
import hashlib
import json

import pytest

from hydra.api.sources import source_entries
from hydra.archive import layout
from hydra.archive.history import store as history
from hydra.cli import init as hinit
from hydra.operations import apply_sources, kept_state, known_keys


def pdf(text):
    """A one-page PDF with a text layer."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 5 0 R "
            "/Resources << /Font << /F1 4 0 R >> >> >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "case", name="case", prefix="c")
    history.snapshot(root, "start", force=True)
    return root


def item(folder, name, csl=None, action="keep"):
    data = (folder / name).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    return {"key": f"sha256:{digest}", "action": action, "label": name,
            "data": {"path": name, "folder": str(folder), "size": len(data), "sha256": digest,
                     "csl": csl or {"type": "document", "title": name[:-4]}}}


@pytest.fixture
def files(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "one.pdf").write_bytes(pdf("first document text"))
    (d / "two.pdf").write_bytes(pdf("second document text"))
    return d


def steps(root):
    return history.log(root, limit=50)


def test_keep_makes_sources_with_their_files_and_one_history_step(arch, files):
    before = len(steps(arch))
    items = [item(files, "one.pdf"), item(files, "two.pdf")]
    out = apply_sources(arch, items, "person")
    assert (out["kept"], out["amended"], out["skipped"], out["problems"]) == (2, 0, 0, [])
    assert len(steps(arch)) == before + 1 and out["step"] == steps(arch)[0]["id"]
    assert steps(arch)[0]["message"] == "import.folder: 2 kept" and steps(arch)[0]["author"] == "person"
    entries = {r["id"]: r for r in source_entries(arch)}
    assert sorted(entries) == sorted(out["ids"]) and len(entries) == 2
    one = next(r for r in entries.values() if r["properties"]["fileName"] == ["one.pdf"])
    assert one["properties"]["importKey"] == [items[0]["key"]] and one["properties"]["title"] == ["one"]
    kept = arch / layout.SOURCE_FILES_DIR / "import" / "one.pdf"
    assert kept.read_bytes() == (files / "one.pdf").read_bytes()
    assert known_keys(arch) == {items[0]["key"], items[1]["key"]}


def test_the_same_items_again_keep_nothing_new(arch, files):
    items = [item(files, "one.pdf"), item(files, "two.pdf")]
    apply_sources(arch, items)
    top = steps(arch)
    again = apply_sources(arch, items)
    assert (again["kept"], again["skipped"], again["ids"], again["step"]) == (0, 2, [], None)
    assert steps(arch) == top and len(source_entries(arch)) == 2
    assert apply_sources(arch, [item(files, "one.pdf", action="skip")])["skipped"] == 1


def test_amend_fills_only_empty_metadata(arch, files):
    keep = item(files, "one.pdf")
    apply_sources(arch, [keep])
    csl = {"type": "document", "title": "A Different Title", "author": [{"family": "Doe", "given": "Jane"}],
           "issued": {"date-parts": [[2024, 1, 31]]}}
    out = apply_sources(arch, [{**keep, "action": "amend", "data": {**keep["data"], "csl": csl}}])
    assert (out["kept"], out["amended"]) == (0, 1) and steps(arch)[0]["message"] == "import.folder: 0 kept, 1 amended"
    [src] = source_entries(arch)
    assert src["properties"]["author"] == ["Jane Doe"] and src["properties"]["publishedAt"] == ["2024-01-31"]
    assert src["properties"]["title"] == ["one"]                       # a value that is there stays
    other = {**csl, "author": [{"literal": "Someone Else"}], "issued": {"date-parts": [[1999]]}}
    top = steps(arch)
    again = apply_sources(arch, [{**keep, "action": "amend", "data": {**keep["data"], "csl": other}}])
    assert again["amended"] == 0 and again["skipped"] == 1 and steps(arch) == top
    assert source_entries(arch)[0]["properties"]["author"] == ["Jane Doe"]


def test_a_missing_file_is_reported_not_raised(arch, files):
    bad = item(files, "one.pdf")
    (files / "one.pdf").unlink()
    out = apply_sources(arch, [bad])
    assert out["kept"] == 0 and "is not a file" in out["problems"][0] and not source_entries(arch)


def scan_pdf():
    """A PDF with no text layer: it only draws a rectangle, as a scan does."""
    return pdf("").replace(b"BT /F1 12 Tf 20 100 Td () Tj ET", b"0.5 g 10 10 150 150 re f")


def test_a_scan_and_an_image_are_kept_with_their_files_and_no_text(arch, tmp_path):
    d = tmp_path / "scans"
    d.mkdir()
    (d / "scan.pdf").write_bytes(scan_pdf())
    (d / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 40)
    out = apply_sources(arch, [item(d, "scan.pdf"), item(d, "photo.png")])
    assert (out["kept"], out["problems"]) == (2, [])
    entries = {r["properties"]["fileName"][0]: r for r in source_entries(arch)}
    scan, photo = entries["scan.pdf"], entries["photo.png"]
    assert scan["properties"]["mimeType"] == ["application/pdf"] and photo["properties"]["mimeType"] == ["image/png"]
    assert scan["properties"]["contentHash"] == [hashlib.sha1((d / "scan.pdf").read_bytes()).hexdigest()]
    assert "Read run" in scan["properties"]["processingStatus"][0] and scan["schema"] == "Document"
    assert (arch / layout.SOURCE_FILES_DIR / "import" / "photo.png").read_bytes() == (d / "photo.png").read_bytes()
    assert known_keys(arch) == {out_item["key"] for out_item in (item(d, "scan.pdf"), item(d, "photo.png"))}
    again = apply_sources(arch, [item(d, "scan.pdf")])
    assert (again["kept"], again["skipped"]) == (0, 1)


def test_metadata_tags_notes_and_the_item_collection_are_kept(arch, files):
    keep = item(files, "one.pdf", {"type": "book", "title": "Alpha Book", "author": [{"family": "Doe", "given": "Jane"}],
                                   "issued": {"date-parts": [[2019, 3]]}, "publisher": "Press One", "language": "en",
                                   "abstract": "About alpha.", "URL": "https://example.org/a"})
    keep["key"] = "zotero:AAAA1111"
    keep["data"].update({"tags": ["history", "war"], "notes": ["First note\n\nSecond"], "collection": "reading-list"})
    out = apply_sources(arch, [keep], operation="import.zotero")
    assert out["kept"] == 1 and steps(arch)[0]["message"] == "import.zotero: 1 kept"
    [src] = source_entries(arch)
    p = src["properties"]
    assert src["collection"] == "reading-list" and src["schema"] == "Document"
    assert (p["title"], p["author"], p["publishedAt"], p["publisher"]) == (["Alpha Book"], ["Jane Doe"], ["2019-03"], ["Press One"])
    assert (p["keywords"], p["notes"], p["sourceUrl"], p["summary"]) == (
        ["history", "war"], ["First note\n\nSecond"], ["https://example.org/a"], ["About alpha."])
    assert p["importKey"] == ["zotero:AAAA1111"] and (arch / layout.SOURCE_FILES_DIR / "reading-list" / "one.pdf").is_file()
    assert kept_state(arch) == {"zotero:AAAA1111": ["author", "issued", "language", "publisher", "abstract", "URL",
                                                    "tags", "notes"]}


def test_identifiers_are_kept_on_the_source_and_amend_fills_them_once(arch, files):
    keep = item(files, "one.pdf", {"type": "book", "title": "Delta", "DOI": "10.2/delta"})
    keep["key"] = "calibre:uuid-1234/1"
    keep["data"]["identifiers"] = ["doi:10.2/delta", "isbn:9780000000002", "goodreads:55"]
    out = apply_sources(arch, [{**keep, "data": {**keep["data"], "identifiers": []}}], operation="import.calibre")
    assert out["kept"] == 1 and "identifiers" not in source_entries(arch)[0]["properties"]
    more = {**keep, "action": "amend"}
    assert apply_sources(arch, [more], operation="import.calibre")["amended"] == 1
    assert source_entries(arch)[0]["properties"]["identifiers"] == ["doi:10.2/delta", "isbn:9780000000002", "goodreads:55"]
    assert "identifiers" in kept_state(arch)["calibre:uuid-1234/1"]
    assert apply_sources(arch, [{**more, "data": {**more["data"], "identifiers": ["isbn:1"]}}])["amended"] == 0


def video_item(tmp_path, copy=False):
    media = tmp_path / "vid" / "Alpha [abc].mp4"
    media.parent.mkdir(exist_ok=True)
    media.write_bytes(b"not really a video")
    data = {"text": "Hello and welcome\nto the talk.", "csl": {"type": "motion_picture", "title": "Alpha Talk"},
            "media": str(media), "files": {"media": str(media), "info": str(media.parent / "x.info.json")},
            "identifiers": ["youtube:abc"], "collection": "video"}
    return media, {"key": "video:youtube:abc", "action": "keep", "label": "Alpha Talk",
                   "data": {**data, **({"copy": [str(media)]} if copy else {})}}


def test_text_with_no_file_is_kept_as_a_text_source_and_the_media_is_only_referenced(arch, tmp_path):
    media, it = video_item(tmp_path)
    out = apply_sources(arch, [it], operation="import.video")
    assert out["kept"] == 1 and out["problems"] == []
    [src] = source_entries(arch)
    p = src["properties"]
    assert src["collection"] == "video" and p["fileName"] == ["Alpha-Talk.txt"] and p["identifiers"] == ["youtube:abc"]
    assert p["externalFiles"] == [str(media)] and p["importKey"] == ["video:youtube:abc"]
    folder = arch / layout.SOURCE_FILES_DIR / "video"
    assert (folder / "Alpha-Talk.txt").read_text(encoding="utf-8").startswith("Hello and welcome")
    assert not (folder / media.name).exists()                     # a large file is not copied


def test_copy_puts_the_media_file_in_the_archive_and_records_no_path(arch, tmp_path):
    media, it = video_item(tmp_path, copy=True)
    apply_sources(arch, [it], operation="import.video")
    assert (arch / layout.SOURCE_FILES_DIR / "video" / media.name).read_bytes() == media.read_bytes()
    assert "externalFiles" not in source_entries(arch)[0]["properties"]


def test_a_file_kept_under_another_key_only_gains_the_key_and_what_it_lacked(arch, files):
    apply_sources(arch, [item(files, "one.pdf")])
    other = item(files, "one.pdf", {"type": "book", "title": "Other Title", "publisher": "Press"})
    other["key"] = "calibre:7"
    out = apply_sources(arch, [other], operation="import.calibre")
    assert (out["kept"], out["amended"]) == (0, 1) and len(source_entries(arch)) == 1
    [src] = source_entries(arch)
    assert src["properties"]["importKey"] == [item(files, "one.pdf")["key"], "calibre:7"]
    assert src["properties"]["publisher"] == ["Press"] and src["properties"]["title"] == ["one"]
    assert known_keys(arch) >= {"calibre:7"}


def test_amend_by_key_fills_tags_and_notes_when_empty(arch, files):
    keep = item(files, "one.pdf")
    apply_sources(arch, [keep])
    more = {**keep, "action": "amend", "data": {**keep["data"], "tags": ["a"], "notes": ["n"]}}
    assert apply_sources(arch, [more])["amended"] == 1
    p = source_entries(arch)[0]["properties"]
    assert (p["keywords"], p["notes"]) == (["a"], ["n"])
    assert apply_sources(arch, [{**more, "data": {**more["data"], "tags": ["b"]}}])["amended"] == 0


def test_a_change_asks_for_one_rebuild_and_nothing_changed_asks_for_none(arch, files):
    asked = []
    keep = item(files, "one.pdf")
    out = apply_sources(arch, [keep], rebuild=lambda: asked.append(1))
    assert out["rebuild"] == "requested" and asked == [1]
    again = apply_sources(arch, [keep], rebuild=lambda: asked.append(2))
    assert again["rebuild"] == "not_needed" and asked == [1]
