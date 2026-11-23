"""manifest.py — reading and writing `hydra.yaml`, the one place its keys are set.

    read(root)                           the manifest as a dict ({} when there is none)
    set_top(path, key, value, flow=False)  one top-level key of a YAML file, the rest (comments too) as written
    drop_top(path, key)                  take a top-level key out
    set_defaults_off(root, off)          `defaults_off:` (removed when empty)
    set_collection(root, name, **keys)   merge keys into `collections.<name>`; a None value removes the key
    prefix_conf(root)                    {"collections": {name: {"prefix": p}}}: the prefixes hydra.yaml chooses

Every key `hydra.yaml` takes is named in `.hydra/schema/archive/hydra.schema.yaml`; a writer here checks the
result against it before it replaces the file, so a bad value never reaches disk."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from hydra import layout


def path(root) -> Path:
    return Path(root) / layout.MANIFEST


def read(root) -> dict:
    p = path(root)
    from hydra import yamlcache                    # parsed once per distinct text (pages read it several times each)
    doc = yamlcache.parse_kept(p.read_text(encoding="utf-8")) if p.is_file() else None
    return doc if isinstance(doc, dict) else {}


def _span(lines: list[str], key: str) -> tuple[int, int] | None:
    start = next((i for i, l in enumerate(lines) if re.match(rf"{re.escape(key)}\s*:", l)), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t-"):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():      # blank lines belong to what follows
        end -= 1
    return start, end


def set_top(path_: Path, key: str, value, flow: bool = False) -> None:
    """Set one top-level key of a YAML file, leaving the rest (comments too) as written."""
    path_ = Path(path_)
    if flow:
        block = f"{key}: " + yaml.safe_dump(value, default_flow_style=True, allow_unicode=True).splitlines()[0] + "\n"
    else:
        block = yaml.safe_dump({key: value}, default_flow_style=False, allow_unicode=True, sort_keys=False)
    text = path_.read_text(encoding="utf-8") if path_.is_file() else ""
    lines = text.splitlines(keepends=True)
    span = _span(lines, key)
    if span is None:
        text = text + ("" if not text or text.endswith("\n") else "\n") + block
    else:
        text = "".join(lines[:span[0]]) + block + "".join(lines[span[1]:])
    path_.parent.mkdir(parents=True, exist_ok=True)
    path_.write_text(text, encoding="utf-8", newline="\n")


def drop_top(path_: Path, key: str) -> None:
    path_ = Path(path_)
    if not path_.is_file():
        return
    lines = path_.read_text(encoding="utf-8").splitlines(keepends=True)
    span = _span(lines, key)
    if span:
        path_.write_text("".join(lines[:span[0]] + lines[span[1]:]), encoding="utf-8", newline="\n")


def _checked(root, key: str, value) -> None:
    """Refuse a value the spec does not allow for `key` (raises SystemExit with what is wrong)."""
    from hydra import archivespec
    bad = archivespec.validate({**read(root), key: value}, "hydra")
    if bad:
        raise SystemExit(f"hydra: {layout.MANIFEST} {key}: {bad[0].message}; file left unchanged")


def set_defaults_off(root, off) -> None:
    """Write `defaults_off:` (a flow list in the order the defaults are named; removed when empty)."""
    from hydra import resources
    names = [n for n in resources.SWITCHABLE if n in off]
    if names:
        _checked(root, resources.OFF_KEY, names)
        set_top(path(root), resources.OFF_KEY, names, flow=True)
    else:
        drop_top(path(root), resources.OFF_KEY)


def set_collection(root, name: str, **keys) -> None:
    """Merge `keys` into `collections.<name>` (None removes a key); an entry left empty is dropped."""
    doc = read(root)
    colls = doc.get("collections") if isinstance(doc.get("collections"), dict) else {}
    entry = dict(colls.get(name) if isinstance(colls.get(name), dict) else {})
    for k, v in keys.items():
        if v is None:
            entry.pop(k, None)
        else:
            entry[k] = v
    colls = {**colls, name: entry}
    if not entry:
        colls.pop(name)
    _checked(root, "collections", colls)
    if colls:
        set_top(path(root), "collections", colls)
    else:
        drop_top(path(root), "collections")


def prefix_conf(root) -> dict:
    """The shape `ingest.resolve_prefixes` reads: only the prefixes hydra.yaml chooses."""
    colls = read(root).get("collections")
    out = {"collections": {n: {"prefix": e["prefix"]} for n, e in (colls or {}).items()
                           if isinstance(e, dict) and isinstance(e.get("prefix"), str)}}
    old = Path(root) / layout.OLD_COLLECTIONS_MANIFEST      # format 2: what a read-only open still reads
    fmt = read(root).get("format")
    if old.is_file() and not (isinstance(fmt, int) and fmt >= 3):
        import json
        try:
            legacy = (json.loads(old.read_text(encoding="utf-8")) or {}).get("collections") or {}
        except ValueError:
            legacy = {}
        for n, e in legacy.items():
            if isinstance(e, dict) and isinstance(e.get("prefix"), str):
                out["collections"].setdefault(n, {"prefix": e["prefix"]})
    return out


def pin_prefix(root, name: str) -> str | None:
    """Pin `collections.<name>.prefix` in hydra.yaml when it is not set yet, to the prefix the collection would get
    today (the archive's `prefix:`, else one made from its name). Every path that makes a collection calls this as
    part of the same write, so a collection's ids never change because the archive's prefix or name does later.
    A format-2 archive is left alone (its prefixes are in collections/manifest.json until `upgrade`).
    -> the prefix pinned, or None when there was nothing to do."""
    from hydra import resources
    from hydra.ingest import resolve_prefixes
    root = Path(root)
    fmt = read(root).get("format") if path(root).is_file() else None
    if not path(root).is_file() or (isinstance(fmt, int) and fmt < 3) or name in prefix_conf(root)["collections"]:
        return None
    got = resolve_prefixes([name], prefix_conf(root), resources.archive_prefix(root))[name]
    set_collection(root, name, prefix=got)
    return got
