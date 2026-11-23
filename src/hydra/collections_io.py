"""collections_io.py — reading and writing one collection file (collections/<name>.json) as it is kept.

A collection is a JSON array (as `save` writes it) or one record per line (as `import` writes it);
a file is written back in the form it was read in.

    path(root, name)               -> collections/<name>.json
    read(f)                        -> (records, one_per_line); (None, False) when there is no such file
    write(f, records, one_per_line)
    upsert(root, name, records)    -> {"added": [ids], "replaced": [ids]}: a record whose id is already
                                      there replaces it whole; the rest are added at the end
    find(root, record_id)          -> [(name, record)]: every collection record with that id, given as
                                      kept (`s1`) or as the build prefixes it (`g:s1`)
    remove(root, name, ids)        -> the ids removed
"""
from __future__ import annotations

import json
from pathlib import Path

from hydra import layout


def path(root, name: str) -> Path:
    return Path(root) / layout.COLLECTIONS_DIR / f"{name}.json"


def read(f: Path) -> tuple[list | None, bool]:
    f = Path(f)
    if not f.is_file():
        return None, False
    text = f.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
        return (data if isinstance(data, list) else [data]), False
    except ValueError:
        return [json.loads(line) for line in text.splitlines() if line.strip()], True


def write(f: Path, records: list, lines: bool) -> None:
    f = Path(f)
    new = not f.exists()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records) if lines
                 else json.dumps(records, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if new and f.parent.name == layout.COLLECTIONS_DIR:      # a new collection: its prefix is pinned with its first write
        from hydra import manifest
        manifest.pin_prefix(f.parent.parent, f.stem)


def upsert(root, name: str, records: list[dict]) -> dict:
    f = path(root, name)
    stored, lines = read(f)
    stored = list(stored or [])
    at = {r.get("id"): i for i, r in enumerate(stored)}
    added, replaced = [], []
    for r in records:
        if r.get("id") in at:
            stored[at[r["id"]]] = r
            replaced.append(r["id"])
        else:
            at[r.get("id")] = len(stored)
            stored.append(r)
            added.append(r.get("id"))
    write(f, stored, lines)
    return {"added": added, "replaced": replaced}


def names(root) -> list[str]:
    d = Path(root) / layout.COLLECTIONS_DIR
    return sorted(p.stem for p in d.glob("*.json") if p.name != "manifest.json") if d.is_dir() else []


def find(root, record_id: str) -> list[tuple[str, dict]]:
    rid = str(record_id or "").strip()
    local = rid.split(":", 1)[1] if ":" in rid else rid
    out = []
    for name in names(root):
        for r in read(path(root, name))[0] or []:
            if isinstance(r, dict) and r.get("id") in (rid, local):
                out.append((name, r))
    return out


def remove(root, name: str, ids) -> list[str]:
    f = path(root, name)
    stored, lines = read(f)
    ids = set(ids)
    gone = [r.get("id") for r in stored or [] if r.get("id") in ids]
    if gone:
        write(f, [r for r in stored if r.get("id") not in ids], lines)
    return gone
