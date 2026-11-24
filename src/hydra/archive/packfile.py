"""packfile.py — opening a `.hydra` pack: the one-file form of an archive (a zip).

Moved down from cli/pack.py so `resources` can open a pack to read it; writing a pack (which vendors the locked
packages first) and the `pack` / `unpack` commands stay in cli/pack.py. The format is described there."""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from hydra.archive import layout

PACK_INDEX = "hydra-pack.json"
PACK_FORMAT = 1
SUFFIX = ".hydra"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()



def _safe(rel: str) -> bool:
    p = PurePosixPath(rel)
    return bool(rel) and not p.is_absolute() and ".." not in p.parts and "\\" not in rel and ":" not in p.parts[0]


def unpack(pack_file, dest=None) -> tuple[Path, dict]:
    """-> (the archive folder written, the pack's index)."""
    src = Path(pack_file)
    if not src.is_file():
        raise SystemExit(f"hydra: {src} not found")
    dest = Path(dest) if dest else src.parent / (src.name[:-len(SUFFIX)] if src.name.endswith(SUFFIX) else src.stem)
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"hydra: {dest} exists and is not empty")
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise SystemExit(f"hydra: {src} is not a .hydra pack (not a zip)")
    with z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        bad = [n for n in names if not _safe(n)]
        if bad:
            raise SystemExit(f"hydra: {src} has paths outside the archive ({bad[0]}); nothing written")
        if PACK_INDEX not in names:
            raise SystemExit(f"hydra: {src} has no {PACK_INDEX}; not a .hydra pack")
        index = json.loads(z.read(PACK_INDEX))
        if index.get("format") != PACK_FORMAT:
            raise SystemExit(f"hydra: {src} is pack format {index.get('format')}; this hydra reads {PACK_FORMAT}")
        listed = index.get("files") or {}
        if layout.MANIFEST not in listed:
            raise SystemExit(f"hydra: {src} holds no {layout.MANIFEST}; not an archive")
        extra = sorted(set(names) - set(listed) - {PACK_INDEX})
        missing = sorted(set(listed) - set(names))
        if extra or missing:
            raise SystemExit(f"hydra: {src} does not match its {PACK_INDEX} "
                             f"({'unlisted ' + extra[0] if extra else 'missing ' + missing[0]}); nothing written")
        created = not dest.exists()
        try:
            for rel in sorted(listed):
                data = z.read(rel)
                if _sha(data) != listed[rel]:
                    raise SystemExit(f"hydra: {rel} in {src} is damaged (checksum differs); nothing written")
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (dest / layout.PARSED_DIR).mkdir(exist_ok=True)
        except BaseException:
            if created:
                shutil.rmtree(dest, ignore_errors=True)
            else:                                   # it was an empty folder: empty it again
                for child in dest.iterdir():
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
            raise
    return dest, index

