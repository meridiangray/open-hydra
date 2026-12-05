"""packer.py: write an archive into a .hydra pack (split out of cli/pack.py, which re-exports it; the universe embeds members with it)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import yaml

from hydra.machine import packages
from hydra.archive import layout, resources, secretfiles, vcs, vcsread
from hydra.archive.packfile import (BUNDLE, MIMETYPE, MIMETYPE_ENTRY, PACK_FORMAT, PACK_INDEX, STORED_SUFFIXES, SUFFIX, _safe, _sha, root_hash, unpack)  # noqa: F401

_EPOCH = (1980, 1, 1, 0, 0, 0)                 # zip's earliest date: packs do not depend on mtimes
_SKIP_DIRS = {"__pycache__"}
_SKIP_FILES = re.compile(r"(\.bak$|^write\.lock$|^\.hydra-activate$|^\.DS_Store$)")


def _files(root: Path, with_parsed: bool, with_history: bool = True, with_ui: bool = False) -> tuple[list[str], list[str]]:
    """-> (archive-relative posix paths to pack, sorted; symbolic links skipped)."""
    out, links = [], []
    left_out = [f"{layout.CACHE_DIR}/"]
    if not with_parsed:
        left_out += [layout.PARSED_DIR + "/", layout.UNIVERSE_PARSED]
    else:
        stray = tuple(layout.UNIVERSE_PARSED + s for s in (".old-", ".new-"))   # a killed pages swap's leftovers
        left_out += list(stray)
    left_out += [layout.HISTORY_DIR + "/", ".git/"]              # history travels as history.bundle; the old store is not packed
    if not with_ui:
        left_out.append(layout.UI_DIR + "/")
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        parts = rel.parts
        if any(x in _SKIP_DIRS for x in parts) or rel.as_posix().startswith(tuple(left_out)):
            continue
        if p.is_symlink():
            links.append(rel.as_posix())
            continue
        if p.is_file() and not _SKIP_FILES.search(p.name):
            out.append(rel.as_posix())
    return out, links


def _name(root: Path) -> str:
    m = root / layout.MANIFEST
    doc = (yaml.safe_load(m.read_text(encoding="utf-8")) or {}) if m.is_file() else {}
    return str(doc.get("name") or root.resolve().name)


def pack(root, out=None, with_parsed: bool = True, force: bool = False,
         with_history: bool = True, with_packages: bool = True, with_ui: bool = False,
         compress: bool = False) -> tuple[Path, int, list[str]]:
    """-> (the .hydra written, files packed, symbolic links skipped). Files are stored uncompressed (plain bytes,
    greppable, range-readable); `compress` deflates the text ones; media always stay stored."""
    root = Path(root)
    if not resources.is_archive(root):
        raise SystemExit(f"hydra: {root} is not an archive (no {layout.MANIFEST})")
    name = _name(root)
    if with_packages:
        try:
            packages.vendor(root)
        except packages.PackageError as exc:
            raise SystemExit(f"hydra: {exc} (or pack with --without-packages)")
    out = Path(out) if out else Path.cwd() / (re.sub(r"[^\w.-]+", "-", name).strip("-.") + SUFFIX)
    if out.suffix != SUFFIX:
        out = out.with_name(out.name + SUFFIX)
    if out.exists() and not force:
        raise SystemExit(f"hydra: {out} exists; --force replaces it")
    out_abs = out.resolve()
    with_parsed = with_parsed and (root / layout.BUILD_YAML).is_file()     # never built: nothing to carry
    files, links = _files(root, with_parsed, with_history, with_ui)
    secretfiles.refuse(files, "a pack")
    files = [f for f in files if (root / f).resolve() != out_abs]       # never pack the pack itself
    with tempfile.TemporaryDirectory() as scratch:
        bundle = _bundle(root, Path(scratch)) if with_history else None
        return _write(root, out, tmp_name=name, files=files, links=links, bundle=bundle, with_parsed=with_parsed,
                      compress=compress)


def _bundle(root: Path, scratch: Path) -> Path | None:
    """The archive's git history as one bundle file in `scratch`; None when it is not a repository or has no commit."""
    if not vcsread.is_repo(root):
        return None
    path = scratch / BUNDLE
    try:
        vcs.run(root, "bundle", "create", str(path), "--all")
    except RuntimeError:                                 # no commit yet: nothing to carry
        return None
    return path


def _write(root: Path, out: Path, tmp_name: str, files: list[str], links: list[str], bundle: Path | None,
           with_parsed: bool, compress: bool) -> tuple[Path, int, list[str]]:
    name = tmp_name
    where = {rel: root / rel for rel in files}
    if bundle:
        where[BUNDLE] = bundle
        files = sorted(files + [BUNDLE])
    index = {"format": PACK_FORMAT, "name": name, "parsed": with_parsed, "files": {}}
    for rel in files:                                    # sizes and hashes first: the manifest is written before the files
        h, n = hashlib.sha256(), 0
        with open(where[rel], "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
                n += len(chunk)
        index["files"][rel] = {"size": n, "sha256": h.hexdigest()}
    index["root"] = root_hash(index["files"])
    members_dir = layout.UNIVERSE_MEMBERS + "/"
    if (root / layout.UNIVERSE_MANIFEST).is_file():      # keys absent otherwise: older packs keep their bytes
        index["layers"] = ["archive", "universe"]
        index["members"] = {rel[len(members_dir):]: index["files"][rel]["sha256"]
                            for rel in files if rel.startswith(members_dir) and rel.endswith(SUFFIX)}
    if bundle:
        index["history"] = True
    tmp = out.with_name(out.name + ".part")
    with zipfile.ZipFile(tmp, "w") as z:
        _put(z, MIMETYPE_ENTRY, MIMETYPE.encode("ascii"), zipfile.ZIP_STORED)
        _put(z, PACK_INDEX, (json.dumps(index, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"),
             zipfile.ZIP_STORED)
        for rel in files:
            info = _info(rel, zipfile.ZIP_DEFLATED if compress and Path(rel).suffix.lower() not in STORED_SUFFIXES
                         else zipfile.ZIP_STORED)
            info.file_size = index["files"][rel]["size"]
            with open(where[rel], "rb") as src, z.open(info, "w") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    tmp.replace(out)
    return out, len(files), links


def _info(name: str, method: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=_EPOCH)
    info.compress_type = method
    info.create_system = 3                              # the same bytes on every OS
    info.external_attr = 0o644 << 16
    return info


def _put(z: zipfile.ZipFile, name: str, data: bytes, method: int) -> None:
    z.writestr(_info(name, method), data)
