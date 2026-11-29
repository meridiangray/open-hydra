"""media/index.py — `.hydra/parsed/media.jsonl`, one row per media file, derived from the files and rebuildable at will.

Row: {path, sha256, bytes, type, role, of?, credit?, licence?}. `path` is the file's path in the archive; `role`
comes from its folder; `of` is the records a hints.yaml rule gives it to, or the collection a source file belongs to;
`credit` is its `<image>.credit.json`, and `licence` copied from it, so `check` and the Sources page can list media
with none."""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from hydra.archive import io as hio, layout
from hydra.media.store import CREDIT, key_of_name, sha256_of, type_of

ROLES = {"portraits": "portrait", "logos": "logo", "icons": "icon", "brand": "brand", "layers": "layer", "media": "image"}


def read(root: Path | str) -> list[dict]:
    f = Path(root) / layout.MEDIA_JSONL
    if not f.is_file():
        return []
    rows = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _given(root: Path) -> dict[str, list[str]]:
    """{path inside resources/: [record ids of the hints rules that name it]}."""
    try:
        doc = yaml.safe_load((root / layout.HINTS).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    out: dict[str, list[str]] = {}
    for h in doc.get("hints") or [] if isinstance(doc, dict) else []:
        if not isinstance(h, dict):
            continue
        rec = (h.get("match") or {}).get("record") if isinstance(h.get("match"), dict) else None
        for v in (h.get("set") or {}).values() if isinstance(h.get("set"), dict) else ():
            for path in v if isinstance(v, list) else [v]:
                for r in rec if isinstance(rec, list) else [rec] if rec else []:
                    out.setdefault(str(path), []).append(str(r))
    return out


def _walk(root: Path):
    """(file, role, of) for every media file under resources/ and the captured source files."""
    base = root / layout.RESOURCES_DIR
    given = _given(root)
    if base.is_dir():
        for f in sorted((p for p in base.rglob("*") if p.is_file() and not p.name.endswith(CREDIT) and p != root / layout.MEDIA_UPLOADS),
                        key=lambda p: p.relative_to(base).parts):   # by text: Path order folds case on Windows
            rel = f.relative_to(base).as_posix()
            yield f, ROLES.get(rel.split("/", 1)[0], "image"), given.get(rel, [])
    files = root / layout.SOURCE_FILES_DIR
    if files.is_dir():
        for f in sorted((p for p in files.rglob("*") if p.is_file()), key=lambda p: p.relative_to(files).parts):
            yield f, "source", [f.relative_to(files).parts[0]] if len(f.relative_to(files).parts) > 1 else []


def build(root: Path | str) -> list[dict]:
    root = Path(root)
    rows = []
    for f, role, of in _walk(root):
        rel = f.relative_to(root).as_posix()
        st = f.stat()
        named = key_of_name(f.name) if f.parent == root / layout.MEDIA_DIR else None     # an object in the store is named by its hash
        row = {"path": rel, "sha256": named or sha256_of(f), "bytes": st.st_size, "type": type_of(f.suffix), "role": role}
        if of:
            row["of"] = of
        side = f.with_name(f.name + CREDIT)
        if side.is_file():
            try:
                c = json.loads(side.read_text(encoding="utf-8"))
            except ValueError:
                c = {}
            row["credit"] = side.relative_to(root).as_posix()
            if isinstance(c, dict) and c.get("licence"):
                row["licence"] = c["licence"]
        rows.append(row)
    return rows


def write(root: Path | str) -> list[dict]:
    """Rebuild `.hydra/parsed/media.jsonl` from the files; nothing is written for an archive with no media and no old
    index. The rows hold nothing but what the files say, so the same files give the same bytes (a pack reproduces)."""
    root = Path(root)
    rows = build(root)
    if rows or (root / layout.MEDIA_JSONL).is_file():
        hio.write_atomic(root / layout.MEDIA_JSONL, "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))
    return rows
