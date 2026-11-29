"""media/migrate.py — move an archive's existing media onto the store.

Before, a picture lived under a name the person or an import chose (`portraits/x.jpg`, `logos/y.png`, `media/face.png`)
with its `<image>.credit.json` beside it. Now it lives at `media/<sha256>.<ext>` and the rules that name it say so.
The format 3 -> 4 upgrade calls `migrate_media` once; it is safe to run again (a file already named by its hash stays)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from hydra.archive import io as hio, layout
from hydra.media.index import write as write_index
from hydra.media.store import CREDIT, archive_store, key_of_name

FOLDERS = ("portraits", "logos", "thumbs", "media")          # icons, brand and layers keep their names: they are named, not content
RULE_FILES = f"{layout.RULES_DIR}/**/*.yaml"


def migrate_media(root: Path | str) -> dict:
    """Put every picture under `resources/{portraits,logos,thumbs,media}/` into the archive's store, point the rules that
    name it at the new path, and rebuild `.hydra/parsed/media.jsonl`. Returns {"moved": n, "kept": n, "rewrote":
    [files], "paths": {old: new}} (paths inside resources/)."""
    root = Path(root)
    base = root / layout.RESOURCES_DIR
    store = archive_store(root)
    paths: dict[str, str] = {}
    kept = 0
    for f, move in _found(root):
        if not move:
            kept += 1
            continue
        side = f.with_name(f.name + CREDIT)
        meta = store.put(f, credit=_credit(side))
        if f != store.path(meta.key):
            f.unlink()
        side.unlink(missing_ok=True)
        paths[f.relative_to(base).as_posix()] = f"media/{meta.name}"
    for folder in FOLDERS:
        d = base / folder
        for sub in sorted((x for x in d.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)) if d.is_dir() else ():
            if not any(sub.iterdir()):
                sub.rmdir()
        if d.is_dir() and folder != "media" and not any(d.iterdir()):
            d.rmdir()
    rewrote = _rewrite_rules(root, paths) if paths else []
    _rekey_uploads(root, store)
    write_index(root)
    return {"moved": len(paths), "kept": kept, "rewrote": rewrote, "paths": paths}


def _found(root: Path) -> list[tuple[Path, bool]]:
    """[(picture, whether it moves)]: every picture under FOLDERS; one already named by its hash in media/ stays."""
    base = root / layout.RESOURCES_DIR
    return [(f, not (folder == "media" and f.parent == base / "media" and key_of_name(f.name) and len(f.stem) == 64))
            for folder in FOLDERS for f in _pictures(root, base / folder)]


def pending(root: Path | str) -> list[str]:
    """The pictures `migrate_media` would move (paths inside resources/), moving nothing: what an upgrade previews."""
    root = Path(root)
    return [f.relative_to(root / layout.RESOURCES_DIR).as_posix() for f, move in _found(root) if move]


def _credit(side: Path) -> dict | None:
    try:
        d = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else None
    except ValueError:
        return None
    return d if isinstance(d, dict) and d else None


def _rewrite_rules(root: Path, paths: dict[str, str]) -> list[str]:
    """Each rule file's mentions of an old path become the new one (whole paths only, longest first)."""
    pat = re.compile(r"(?<![\w./-])(" + "|".join(re.escape(p) for p in sorted(paths, key=len, reverse=True)) + r")(?![\w./-])")
    out = []
    for f in sorted((root).glob(RULE_FILES)):
        text = f.read_text(encoding="utf-8")
        new = pat.sub(lambda m: paths[m.group(1)], text)
        if new != text:
            hio.write_atomic(f, new)
            out.append(f.relative_to(root).as_posix())
    return out


def _rekey_uploads(root: Path, store) -> None:
    """uploads.yaml was keyed by the first 16 characters of a hash; it is keyed by the whole key now."""
    f = root / layout.MEDIA_UPLOADS
    if not f.is_file():
        return
    seen = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    full = {m.key: m for m in store.list()}
    out = {}
    for k, v in seen.items():
        out[next((x for x in full if x.startswith(str(k))), str(k))] = v
    if out != seen:
        hio.write_atomic(f, yaml.safe_dump(out, allow_unicode=True, sort_keys=True))


def _pictures(root: Path, folder: Path) -> list[Path]:
    """The files under `folder` that are pictures (not a credit file, not the uploads list)."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.endswith(CREDIT) and p != root / layout.MEDIA_UPLOADS)
