"""packer.py: write an archive into a .hydra pack (split out of cli/pack.py, which re-exports it; the universe embeds members with it)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

import yaml

from hydra.machine import packages
from hydra.archive import layout, resources, secretfiles
from hydra.archive.packfile import PACK_FORMAT, PACK_INDEX, SUFFIX, _safe, _sha, unpack  # noqa: F401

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
    if not with_history:
        left_out.append(layout.HISTORY_DIR + "/")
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
         with_history: bool = True, with_packages: bool = True, with_ui: bool = False) -> tuple[Path, int, list[str]]:
    """-> (the .hydra written, files packed, symbolic links skipped)."""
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
    index = {"format": PACK_FORMAT, "name": name, "parsed": with_parsed, "files": {}}
    members_dir = layout.UNIVERSE_MEMBERS + "/"
    if (root / layout.UNIVERSE_MANIFEST).is_file():      # keys absent otherwise: older packs keep their bytes
        index["layers"] = ["archive", "universe"]
        index["members"] = {}
    if with_history and any(f.startswith(layout.HISTORY_DIR + "/") for f in files):
        index["history"] = True
    tmp = out.with_name(out.name + ".part")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            data = (root / rel).read_bytes()
            index["files"][rel] = _sha(data)
            if "members" in index and rel.startswith(members_dir) and rel.endswith(SUFFIX):
                index["members"][rel[len(members_dir):]] = index["files"][rel]
            info = zipfile.ZipInfo(rel, date_time=_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
        info = zipfile.ZipInfo(PACK_INDEX, date_time=_EPOCH)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        z.writestr(info, json.dumps(index, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    tmp.replace(out)
    return out, len(files), links

