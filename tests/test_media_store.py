"""media: the S3-shaped store (put, get, head, list, delete by sha256), its folder backend, the derived index
(`.hydra/parsed/media.jsonl`), the move of an older archive's pictures onto it, and the wiki serving one through it."""
import base64
import hashlib
import json
import threading
import urllib.error
import urllib.request

import pytest

from hydra import media
from hydra.archive import layout
from hydra.media import index, migrate
from hydra.wiki import export, site
from hydra.wiki.pages import archiveconf as ac

from test_wiki import dynasty

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
SVG = b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 4 1'><rect width='4' height='1' fill='#c96'/></svg>"
CREDIT = {"artist": "A. Photographer", "licence": "CC BY 4.0", "commons": "https://example.org/x"}


def test_put_get_head_list_delete_round_trip(tmp_path):
    store = media.FolderStore(tmp_path / "m")
    assert list(store.list()) == [] and store.head("0" * 64) is None
    a = store.put(PNG, name="face.PNG")
    b = store.put(SVG, name="mark.svg")
    assert a.key == hashlib.sha256(PNG).hexdigest() and a.name == f"{a.key}.png"
    assert (a.size, a.type) == (len(PNG), "image/png") and b.type == "image/svg+xml"
    assert store.put(PNG, name="again.png") == a                       # the same bytes are one object
    assert store.get(a.key) == PNG and store.get(a.name) == PNG        # by key, or by the name a page carries
    assert store.get(a.key, 1, 4) == PNG[1:4]                          # a byte range, like an S3 range read
    assert store.head(a.key) == a
    assert [m.key for m in store.list()] == sorted([a.key, b.key])
    assert [m.key for m in store.list(prefix=a.key[:6])] == [a.key]
    with pytest.raises(KeyError):
        store.get("f" * 64)
    assert store.delete(a.key) and not store.delete(a.key)
    assert store.head(a.key) is None and [m.key for m in store.list()] == [b.key]


def test_put_keeps_a_credit_beside_the_object_and_a_path_is_put_by_name(tmp_path):
    src = tmp_path / "ann.jpg"
    src.write_bytes(b"\xff\xd8\xff" + b"0" * 30)
    store = media.FolderStore(tmp_path / "m")
    m = store.put(src, credit=CREDIT)
    assert m.name.endswith(".jpg") and m.type == "image/jpeg" and store.credit(m.key) == CREDIT
    store.put(src, credit={"licence": "CC0"})                          # a later credit adds to the first
    assert store.credit(m.key) == {**CREDIT, "licence": "CC0"}
    assert [x.key for x in store.list()] == [m.key]                    # the credit file is not an object
    store.delete(m.key)
    assert list((tmp_path / "m").iterdir()) == []


def test_index_is_derived_and_rebuilds_from_the_files(tmp_path):
    root = tmp_path / "arc"
    store = media.archive_store(root)
    face = store.put(PNG, name="x.png", credit=CREDIT)
    store.put(SVG, name="x.svg")
    (root / layout.SOURCE_FILES_DIR / "coll").mkdir(parents=True)
    (root / layout.SOURCE_FILES_DIR / "coll" / "scan.pdf").write_bytes(b"%PDF-1.4 x")
    rows = index.write(root)
    assert (root / layout.MEDIA_JSONL).is_file()
    by = {r["path"]: r for r in rows}
    row = by[f"{layout.MEDIA_DIR}/{face.name}"]
    assert row["sha256"] == face.key and row["bytes"] == len(PNG) and row["role"] == "image" and row["licence"] == "CC BY 4.0"
    assert row["credit"].endswith(".credit.json") and by[f"{layout.SOURCE_FILES_DIR}/coll/scan.pdf"]["role"] == "source"
    assert by[f"{layout.SOURCE_FILES_DIR}/coll/scan.pdf"]["sha256"] == hashlib.sha256(b"%PDF-1.4 x").hexdigest()
    assert "licence" not in by[f"{layout.MEDIA_DIR}/{media.sha256_of(SVG)}.svg"]
    (root / layout.MEDIA_JSONL).unlink()                               # lost: the files say it all again
    assert index.write(root) == rows and index.read(root) == rows
    store.delete(face.key)
    assert face.key not in {r["sha256"] for r in index.write(root)}


def _old_archive(tmp_path):
    """A copy of the dynasty archive in the older layout: named pictures, a credit file, rules naming them."""
    root = dynasty(tmp_path)
    res = root / layout.RESOURCES_DIR
    (res / "portraits").mkdir(parents=True, exist_ok=True)
    (res / "logos").mkdir(parents=True, exist_ok=True)
    (res / "portraits" / "king.png").write_bytes(PNG)
    (res / "portraits" / "king.png.credit.json").write_text(json.dumps(CREDIT), encoding="utf-8")
    (res / "logos" / "crest.svg").write_bytes(SVG)
    (root / layout.HINTS).write_text(
        "hints:\n  - match: {name: Old King}\n    set:   {portrait: portraits/king.png}\n"
        "  - match: {name: Ministry of Tests}\n    set:   {logo: logos/crest.svg}\n", encoding="utf-8")
    return root


def test_an_archive_copys_media_moves_onto_the_store_and_reads_back(tmp_path):
    root = _old_archive(tmp_path)
    out = migrate.migrate_media(root)
    sha_png, sha_svg = hashlib.sha256(PNG).hexdigest(), hashlib.sha256(SVG).hexdigest()
    assert out["moved"] == 2 and out["paths"] == {"portraits/king.png": f"media/{sha_png}.png",
                                                  "logos/crest.svg": f"media/{sha_svg}.svg"}
    res = root / layout.RESOURCES_DIR
    assert not (res / "portraits").exists() and not (res / "logos").exists()          # nothing left under the old names
    store = media.archive_store(root)
    assert store.get(sha_png) == PNG and store.credit(sha_png) == CREDIT and store.get(sha_svg) == SVG
    hints = (root / layout.HINTS).read_text(encoding="utf-8")
    assert f"portrait: media/{sha_png}.png" in hints and f"logo: media/{sha_svg}.svg" in hints and "king.png" not in hints
    assert out["rewrote"] == [layout.HINTS]
    assert {sha_png, sha_svg} <= {r["sha256"] for r in index.read(root) if r["role"] == "image"}
    assert migrate.migrate_media(root)["moved"] == 0                                  # again: nothing to do
    ac.rebuild(root)                                                                  # and the build reads it back
    w = site.Wiki(root)
    king = next(b for b, p in w.pages.items() if p["title"] == "Old King")
    (m,) = w.pages[king]["media"]
    assert m["path"] == f"media/{sha_png}.png" and m["credit"]["licence"] == "CC BY 4.0"


def test_the_wiki_serves_an_image_through_the_store_and_the_export_copies_it(tmp_path):
    root = _old_archive(tmp_path)
    migrate.migrate_media(root)
    ac.rebuild(root)
    sha = hashlib.sha256(PNG).hexdigest()
    assert [m.key for m in media.derived_store(root).list()] == sorted([sha, hashlib.sha256(SVG).hexdigest()])
    httpd, _ = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        r = urllib.request.urlopen(f"{url}/media/{sha}.png")
        assert r.read() == PNG and r.headers["Content-Type"] == "image/png" and r.headers["ETag"] == f'"{sha}"'
        again = urllib.request.Request(f"{url}/media/{sha}.png", headers={"If-None-Match": f'"{sha}"'})
        with pytest.raises(urllib.error.HTTPError) as e:                             # the tag matches: not sent twice
            urllib.request.urlopen(again)
        assert e.value.code == 304
        for bad in (f"/media/{sha}.jpg", "/media/nothing.png", "/media/x/y.png", f"/media/{sha}"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url + bad)
            assert e.value.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
    out, _ = export.site(root, tmp_path / "site")                                     # the static site gets the same objects
    assert (out / "media" / f"{sha}.png").read_bytes() == PNG
