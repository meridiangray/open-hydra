"""packfile.py — reading a `.hydra` pack: the one-file form of an archive (a zip, pack format 2).

Layout, EPUB / OPC style: entry 1 is `mimetype`, stored (never compressed), so a `file`-style sniff finds
`PK\\x03\\x04` at offset 0, `mimetype` at offset 30 and the type string at offset 38; entry 2 is `hydra-pack.json`,
stored, so the listing is plain text near the start; then every archive file in sorted order. The manifest names each
file with its size and sha256, and a `root` hash over that listing. Writing is `packer.py`; the commands are
`cli/pack.py` (`pack`, `pack list`, `pack verify`, `unpack`).

Pack format 1 (no `mimetype`, `files` as path to sha) is read as an import path, never written."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from hydra.archive import layout

PACK_INDEX = "hydra-pack.json"
PACK_FORMAT = 2
SUFFIX = ".hydra"
MIMETYPE_ENTRY = "mimetype"
MIMETYPE = "application/vnd.hydra+zip"
BUNDLE = "history.bundle"                      # the archive's git history, a pack entry that unpacks into .git
# Entries that are already compressed or are media: always stored, so bytes stream and range-read from the pack.
# The hook for the media interface (S10): list its file suffixes here.
STORED_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".mp3", ".mp4", ".m4a", ".ogg", ".webm",
                   ".pdf", ".zip", ".gz", ".hydra"}
_CHUNK = 1 << 20


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe(rel: str) -> bool:
    p = PurePosixPath(rel)
    return bool(rel) and not p.is_absolute() and ".." not in p.parts and "\\" not in rel and ":" not in p.parts[0]


def root_hash(files: dict) -> str:
    """The hash over the whole listing: one line per file, `path<TAB>sha256<TAB>size`, sorted by path."""
    lines = "".join(f"{p}\t{e['sha256']}\t{e['size']}\n" for p, e in sorted(files.items()))
    return _sha(lines.encode("utf-8"))


def _digest(z, member, sink=None):
    """The sha256 of one entry, streamed (each chunk also handed to `sink`); None when zip's own CRC refuses it."""
    h = hashlib.sha256()
    try:
        with z.open(member) as f:
            while chunk := f.read(_CHUNK):
                h.update(chunk)
                if sink:
                    sink(chunk)
    except zipfile.BadZipFile:
        return None
    return h.hexdigest()


def _entry(v) -> dict:
    return v if isinstance(v, dict) else {"sha256": v, "size": None}           # pack 1 listed the bare sha256


def _open(src) -> tuple[zipfile.ZipFile, dict]:
    """-> (the open zip, its manifest), after the checks that need only the central directory and the manifest."""
    src = Path(src)
    if not src.is_file():
        raise SystemExit(f"hydra: {src} not found")
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise SystemExit(f"hydra: {src} is not a .hydra pack (not a zip)")
    try:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        if PACK_INDEX not in names:
            raise SystemExit(f"hydra: {src} has no {PACK_INDEX}; not a .hydra pack")
        index = json.loads(z.read(PACK_INDEX))
        fmt = index.get("format")
        if fmt not in (1, PACK_FORMAT):
            raise SystemExit(f"hydra: {src} is pack format {fmt}; this hydra reads {PACK_FORMAT}")
        if fmt == PACK_FORMAT:
            first = z.infolist()[0]
            if first.filename != MIMETYPE_ENTRY or first.compress_type != zipfile.ZIP_STORED \
                    or z.read(MIMETYPE_ENTRY).decode("ascii", "replace") != MIMETYPE:
                raise SystemExit(f"hydra: {src} does not start with {MIMETYPE_ENTRY} {MIMETYPE}; not a .hydra pack")
        index["files"] = {p: _entry(v) for p, v in (index.get("files") or {}).items()}
    except BaseException:
        z.close()
        raise
    return z, index


def list_pack(src) -> dict:
    """The manifest plus `entries` (name, size, stored size, method) from the central directory. Reads no file."""
    z, index = _open(src)
    with z:
        index["entries"] = [{"name": i.filename, "size": i.file_size, "stored": i.compress_size,
                             "method": "stored" if i.compress_type == zipfile.ZIP_STORED else "deflate"}
                            for i in z.infolist() if not i.is_dir()]
    return index


def verify(src, deep: bool = True) -> list[str]:
    """-> the problems found, empty when the pack is sound. Always: the order, the listing against the central
    directory (names and sizes), the root hash. `deep` also re-reads every file against its sha256."""
    z, index = _open(src)
    with z:
        infos = {i.filename: i for i in z.infolist() if not i.is_dir()}
        listed = index["files"]
        out = []
        if index["format"] == PACK_FORMAT:
            second = z.infolist()[1] if len(z.infolist()) > 1 else None
            if second is None or second.filename != PACK_INDEX or second.compress_type != zipfile.ZIP_STORED:
                out.append(f"{PACK_INDEX} is not the second entry, stored")
            if index.get("root") != root_hash(listed):
                out.append("the root hash does not match the listing")
        extra = sorted(set(infos) - set(listed) - {PACK_INDEX, MIMETYPE_ENTRY})
        missing = sorted(set(listed) - set(infos))
        out += [f"unlisted: {n}" for n in extra] + [f"missing: {n}" for n in missing]
        for rel, e in sorted(listed.items()):
            i = infos.get(rel)
            if i is None:
                continue
            if e["size"] is not None and e["size"] != i.file_size:
                out.append(f"size differs: {rel}")
            elif deep:
                if _digest(z, i) != e["sha256"]:
                    out.append(f"checksum differs: {rel}")
    return out


def _restore_history(dest: Path, bundle: Path) -> None:
    """The bundle's refs into a new repository at `dest`, HEAD on the bundle's HEAD branch, the index at HEAD: the files
    just written are the committed ones, so `git status` is clean. Then the ignore and attribute files are refreshed."""
    from hydra.archive import vcs                      # lazy: cycle (vcs reads the build, which reads this module through resources)
    vcs.run(dest, "init", "-q")
    heads = [ln.split(" ", 1) for ln in vcs.run(dest, "bundle", "list-heads", str(bundle)).stdout.splitlines() if " " in ln]
    sha_of = {ref: sha for sha, ref in heads}
    vcs.run(dest, "fetch", "-q", "-u", str(bundle), "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*")
    branches = [r for r in sha_of if r.startswith("refs/heads/")]
    tip = sha_of.get("HEAD")
    same = [r for r in branches if sha_of[r] == tip] or branches
    pick = next((r for r in ("refs/heads/main", "refs/heads/master") if r in same), same[0] if same else None)
    if pick:
        vcs.run(dest, "symbolic-ref", "HEAD", pick)
        vcs.run(dest, "reset", "-q")
    vcs.init(dest)


def unpack(pack_file, dest=None) -> tuple[Path, dict]:
    """-> (the archive folder written, the pack's manifest)."""
    src = Path(pack_file)
    dest = Path(dest) if dest else src.parent / (src.name[:-len(SUFFIX)] if src.name.endswith(SUFFIX) else src.stem)
    if src.is_file() and dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"hydra: {dest} exists and is not empty")
    z, index = _open(src)
    with z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        bad = [n for n in names if not _safe(n)]
        if bad:
            raise SystemExit(f"hydra: {src} has paths outside the archive ({bad[0]}); nothing written")
        listed = index["files"]
        if layout.MANIFEST not in listed:
            raise SystemExit(f"hydra: {src} holds no {layout.MANIFEST}; not an archive")
        extra = sorted(set(names) - set(listed) - {PACK_INDEX, MIMETYPE_ENTRY})
        missing = sorted(set(listed) - set(names))
        if extra or missing:
            raise SystemExit(f"hydra: {src} does not match its {PACK_INDEX} "
                             f"({'unlisted ' + extra[0] if extra else 'missing ' + missing[0]}); nothing written")
        created = not dest.exists()
        try:
            with tempfile.TemporaryDirectory() as scratch:
                for rel in sorted(listed):
                    target = Path(scratch) / rel if rel == BUNDLE else dest / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with open(target, "wb") as g:
                        got = _digest(z, rel, g.write)
                    if got != listed[rel]["sha256"]:
                        raise SystemExit(f"hydra: {rel} in {src} is damaged (checksum differs); nothing written")
                (dest / layout.PARSED_DIR).mkdir(parents=True, exist_ok=True)
                if BUNDLE in listed:
                    _restore_history(dest, Path(scratch) / BUNDLE)
        except BaseException:
            if created:
                shutil.rmtree(dest, ignore_errors=True)
            else:                                   # it was an empty folder: empty it again
                for child in dest.iterdir():
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
            raise
    return dest, index
