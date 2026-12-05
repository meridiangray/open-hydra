"""Pack format 2: the `.hydra` file type (mimetype first, stored manifest, sizes and hashes, a root hash)."""
import json
import zipfile

import pytest

from hydra.archive import packfile
from hydra.cli import pack as hpack


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HYDRA_REGISTER_DIR", str(tmp_path / "reg"))
    r = tmp_path / "arch"
    (r / ".hydra").mkdir(parents=True)
    (r / "collections").mkdir()
    (r / "hydra.yaml").write_text("name: Demo\nformat: 4\n", encoding="utf-8")
    (r / "collections" / "c.json").write_text(json.dumps([{"id": "a"}] * 50), encoding="utf-8")
    (r / "pic.png").write_bytes(b"\x89PNG" + bytes(range(256)) * 4)
    return r


def _pack(root, tmp_path, name="a.hydra", **kw):
    return hpack.pack(root, tmp_path / name, with_packages=False, **kw)[0]


def test_round_trip_and_identical_bytes(root, tmp_path):
    a, b = _pack(root, tmp_path, "a.hydra"), _pack(root, tmp_path, "b.hydra")
    assert a.read_bytes() == b.read_bytes()
    dest, idx = packfile.unpack(a, tmp_path / "out")
    assert idx["format"] == 2
    for rel in ("hydra.yaml", "collections/c.json", "pic.png"):
        assert (dest / rel).read_bytes() == (root / rel).read_bytes()


def test_mimetype_is_sniffable_at_the_start(root, tmp_path):
    raw = _pack(root, tmp_path).read_bytes()
    assert raw[:4] == b"PK\x03\x04" and raw[30:38] == b"mimetype"
    assert raw[38:38 + len(packfile.MIMETYPE)] == packfile.MIMETYPE.encode()
    z = zipfile.ZipFile(tmp_path / "a.hydra")
    first, second = z.infolist()[:2]
    assert (first.filename, first.compress_type) == ("mimetype", zipfile.ZIP_STORED)
    assert (second.filename, second.compress_type) == ("hydra-pack.json", zipfile.ZIP_STORED)
    assert b'"format": 2' in raw[:2000]                       # plain text near the start


def test_manifest_shape_and_compress_option(root, tmp_path):
    a = _pack(root, tmp_path)
    idx = json.loads(zipfile.ZipFile(a).read("hydra-pack.json"))
    assert set(idx["files"]["hydra.yaml"]) == {"size", "sha256"}
    assert idx["root"] == packfile.root_hash(idx["files"])
    assert {e["method"] for e in packfile.list_pack(a)["entries"]} == {"stored"}
    c = _pack(root, tmp_path, "c.hydra", compress=True)
    methods = {e["name"]: e["method"] for e in packfile.list_pack(c)["entries"]}
    assert methods["collections/c.json"] == "deflate" and methods["pic.png"] == "stored" and methods["mimetype"] == "stored"
    assert packfile.verify(c) == []


def test_verify_catches_a_changed_byte_and_quick_catches_size_only(root, tmp_path):
    a = _pack(root, tmp_path)
    assert packfile.verify(a) == [] and packfile.verify(a, deep=False) == []
    raw = bytearray(a.read_bytes())
    at = raw.index(b'"id"')                                    # inside collections/c.json, same length edit
    raw[at + 2] ^= 1
    bad = tmp_path / "bad.hydra"
    bad.write_bytes(bytes(raw))
    assert any("c.json" in p for p in packfile.verify(bad))
    assert packfile.verify(bad, deep=False) == []              # a quick check reads no file
    with pytest.raises(SystemExit, match="damaged"):
        packfile.unpack(bad, tmp_path / "o2")
    assert not (tmp_path / "o2").exists()


def test_list_reads_no_file(root, tmp_path, monkeypatch, capsys):
    a = _pack(root, tmp_path)
    reads = []
    real = zipfile.ZipFile.read
    monkeypatch.setattr(zipfile.ZipFile, "read", lambda self, n, *k: reads.append(n if isinstance(n, str) else n.filename) or real(self, n, *k))
    assert hpack.main(["list", str(a)]) == 0
    assert set(reads) <= {"mimetype", "hydra-pack.json"}
    out = capsys.readouterr().out
    assert "collections/c.json" in out and "stored" in out
    assert hpack.main(["verify", str(a), "--quick"]) == 0
    assert hpack.main(["verify", str(a)]) == 0


def test_a_pack_one_file_still_unpacks_but_a_foreign_zip_does_not(root, tmp_path):
    import hashlib
    old = tmp_path / "old.hydra"
    files = {"hydra.yaml": (root / "hydra.yaml").read_bytes()}
    with zipfile.ZipFile(old, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
        z.writestr("hydra-pack.json", json.dumps({"format": 1, "name": "x", "parsed": False,
                                                  "files": {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}}))
    dest, _ = packfile.unpack(old, tmp_path / "from1")
    assert (dest / "hydra.yaml").is_file()
    odd = tmp_path / "odd.hydra"
    with zipfile.ZipFile(odd, "w") as z:
        z.writestr("hydra-pack.json", json.dumps({"format": 2, "name": "x", "parsed": False, "files": {}}))
    with pytest.raises(SystemExit, match="mimetype"):
        packfile.unpack(odd, tmp_path / "from2")


def _repo(root):
    from hydra.archive import vcs
    vcs.run(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("/.hydra/parsed/\n", encoding="utf-8")
    vcs.run(root, "add", "-A")
    vcs.run(root, "commit", "-q", "-m", "first")
    (root / "collections" / "c.json").write_text("[1]", encoding="utf-8")
    vcs.run(root, "commit", "-q", "-am", "second")
    vcs.run(root, "branch", "lane")


def test_a_repository_packs_its_history_and_unpacks_clean(root, tmp_path, monkeypatch):
    from hydra.archive import vcs, vcsread
    refreshed = []
    monkeypatch.setattr(vcs, "init", lambda r, *a, **k: refreshed.append(r), raising=False)
    _repo(root)
    (root / ".hydra" / "history").mkdir()
    (root / ".hydra" / "history" / "old.json").write_text("{}", encoding="utf-8")
    p = _pack(root, tmp_path)
    names = zipfile.ZipFile(p).namelist()
    assert "history.bundle" in names and not any(n.startswith((".git/", ".hydra/history/")) for n in names)
    assert json.loads(zipfile.ZipFile(p).read("hydra-pack.json"))["history"] is True
    assert packfile.verify(p) == []
    dest, _ = packfile.unpack(p, tmp_path / "out")
    assert not (dest / "history.bundle").exists() and refreshed == [dest]
    assert vcsread.head(dest) == vcsread.head(root) and vcsread.branch(dest) == "main"
    assert [c["subject"] for c in vcsread.log(dest)] == ["second", "first"]
    assert vcs.run(dest, "rev-parse", "--verify", "refs/heads/lane").returncode == 0
    assert vcs.run(dest, "status", "--porcelain").stdout.strip() == ""


def test_no_history_and_no_repository_pack_no_bundle(root, tmp_path):
    assert "history.bundle" not in zipfile.ZipFile(_pack(root, tmp_path, "a.hydra")).namelist()
    _repo(root)
    p = _pack(root, tmp_path, "b.hydra", with_history=False)
    assert "history.bundle" not in zipfile.ZipFile(p).namelist()
    assert not (packfile.unpack(p, tmp_path / "out")[0] / ".git").exists()
