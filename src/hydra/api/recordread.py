"""api/recordread.py — what a check reads from the archive: `look(root, recs, collection, source)` gathers it into one
`Seen` (the ids in use, the declared nodes, the universe rows, the kept sources and their texts, the citation rows).

Split from `api/records.py` (plans/modularization.md R2). The declared nodes are read once per build and kept in
`_FILE_CACHE` until the file changes; the canon rows come from the entity layer (`entities.built`), once per build."""
from __future__ import annotations

from pathlib import Path

import yaml

from hydra.records import entities, query
from hydra.sources import citations as hcite
from hydra.schema import standards, vocab
from hydra.archive import layout, recordindex, resources
from hydra.schema import keys as hkeys
from hydra.schema import props as hprops
from hydra.api.recordcheck import (Seen, _is_relationship, _relationship_sources, _source_ids, canon_row_of,
                                   existing_names, facts_of)
from hydra.api import files as _files
from hydra.api.errors import IngestError
from hydra.api.sources import index as source_index, load_records, resolve_file, source_entries, text_of
from hydra.shape import rules
from hydra.universe import layer


def _yaml(path: Path) -> dict:
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}


def _built(root: Path) -> bool:
    return (root / layout.BUILD_YAML).is_file()


_FILE_CACHE: dict[str, tuple] = {}


def _cached(path: Path, load, tag: str = ""):
    """`load()` of a derived file, kept until the file changes (a build rewrites it): a batch check asks for
    the same nodes and canon rows once per record, and reading them each time took half a minute on 1,000 records."""
    try:
        st = path.stat()
    except OSError:
        return load()
    key, name = (st.st_mtime_ns, st.st_size), str(path) + tag
    hit = _FILE_CACHE.get(name)
    if hit and hit[0] == key:
        return hit[1]
    val = load()
    _FILE_CACHE[name] = (key, val)
    return val


def _declared(root: Path) -> dict:
    """resources.declared_nodes, read once per build. Callers must not change what they get."""
    return _cached(Path(root) / layout.READS["declared"], lambda: resources.declared_nodes(root))


def _canon_rows(root: Path) -> list[dict]:
    return entities.built(root).rows


_BY_MEMBER: dict[str, tuple] = {}


def _canon_by_member(root: Path) -> dict[str, tuple[int, dict]]:
    """record id (a member of `self`) -> (position, the first non-redirect canon row holding it), once per build."""
    built = entities.built(root)
    hit = _BY_MEMBER.get(str(root))
    if hit and hit[0] is built:
        return hit[1]
    out: dict[str, tuple[int, dict]] = {}
    for n, row in enumerate(built.rows):
        if row.get("redirect"):
            continue
        for m in row.get("members") or []:
            if m.startswith(layer.SELF + "/"):
                out.setdefault(m.split("/", 1)[1], (n, row))
    _BY_MEMBER[str(root)] = (built, out)
    return out


def _universe_layer(root: Path) -> bool:
    return layer.is_universe(root)


def _canon_row(root: Path, node_id: str) -> dict | None:
    """A node's row in the last universe build: its H (with state and flags), its keys..."""
    if not layer.is_universe(root):
        return None
    return canon_row_of(_declared(root), _canon_by_member(root), node_id)


def _h_of(root: Path, node_id: str) -> str | None:
    """The canonical id (H) of a node, with its state and flags, from the last universe build."""
    return (_canon_row(root, node_id) or {}).get("h")


def _keyed(root: Path) -> dict[str, dict]:
    """`ns:key` (as compared) -> the canon row of the entity holding it, from the last universe build."""
    if not layer.is_universe(root):
        return {}
    return {k: row for row in _canon_rows(root)
            if not row.get("redirect") for k in row.get("keys") or ()}


def _facts(root: Path, node_id: str) -> dict:
    """What tells an existing entity apart from its namesakes (facts_of), read from the last build."""
    return facts_of(_declared(root), _canon_row(root, node_id), node_id)


def _existing_names(root: Path) -> dict[str, list[dict]]:
    """normalized name -> the existing nodes carrying it (caption, names, aliases)."""
    return existing_names(_declared(root))


def _ids_in(root: Path, skip: str | None = None) -> dict[str, str]:
    """id -> the collection (or source entry) file holding it, as the files write them (the record index)."""
    return recordindex.index(root).ids(skip)


def _batch_source_text(root: Path, source: dict | None) -> str | None:
    """The text of the source a batch is saved with (a file, a text, a kept source's id)."""
    if not source:
        return None
    if source.get("id"):
        return text_of(root, source["id"])
    if source.get("file"):
        return _files.read(resolve_file(root, source["file"]))["text"]
    return str(source.get("text") or "") or None


def _saved_with(root: Path, collection: str | None) -> list[str]:
    """The sources a saved collection was saved with: its own source entries, and those its records cite."""
    if not collection:
        return []
    own = [str(r["id"]) for r in load_records(root / layout.SOURCE_ENTRIES / f"{collection}.json")]
    recs = load_records(root / layout.COLLECTIONS_DIR / f"{collection}.json")
    return list(dict.fromkeys([*own, *(str(s) for r in recs for s in (r.get("properties") or {}).get("sources") or ())]))


def _citation_sources(root: Path) -> dict[str, list[str]]:
    """record id (unprefixed) -> the sources its citation rows name."""
    out: dict[str, list[str]] = {}
    try:
        rows = hcite.load(root)
    except Exception:
        return out
    for rec, sid in rows:
        out.setdefault(rec.split(":", 1)[-1], []).append(sid)
    return out


def _text_sha1(root: Path, sid: str) -> str | None:
    """The sha1 of a kept source's text (its source index); None when it has no index."""
    try:
        si = source_index(root, sid)
    except IngestError:
        return None
    return si.text_sha1 if si else None


def look(root: Path, recs: list[dict], collection: str | None = None, source: dict | None = None,
         used: dict[str, str] | None = None, context: frozenset = frozenset()) -> Seen:
    """Everything `check` reads from the archive at `root` for the records `recs`, read once. The records in `context` are
    only there for the others to link to: their sources are not read."""
    off = resources.defaults_off(root)
    compiled = rules.compile_rules(None if "generic" in off else _yaml(root / layout.DEFAULT_POSITIONS) or None,
                                   None if "hierarchy" in off else _yaml(root / layout.POSITIONS) or None)
    universe = _universe_layer(root)
    seen = Seen(used=_ids_in(root, skip=collection) if used is None else used, nodes=_declared(root),
                universe=universe, by_member=_canon_by_member(root) if universe else {}, keyed=_keyed(root),
                positions=compiled["positions"], vocabs=vocab.load(root), keyconf=hkeys.load(root),
                std=standards.load(root), batch_text=_batch_source_text(root, source), entries=source_entries(root),
                route_extras=lambda sname, props, rec, skip=(): hprops.route_extras(root, sname, props, rec, skip=skip))
    ix = recordindex.index(root)
    shas: dict[str, str | None] = {}
    sha = lambda sid: shas[sid] if sid in shas else shas.setdefault(sid, _text_sha1(root, sid))
    seen.located = lambda rid, note, sid: ix.located(collection or "", rid, note, sid, sha(sid))
    batch_ids = {r["id"] for r in recs}
    mine = [r for r in recs if r["id"] not in context]
    wanted: set[str] = set()
    for r in mine:                                # a source is read for a note of its own not found in it before
        cites = _source_ids([r]) - batch_ids
        if any(not any(seen.located(r["id"], n, sid) for sid in cites) for n in r["properties"].get("notes") or ()):
            wanted |= cites
    if any(_is_relationship(r["schema"]) and r["properties"].get("notes") for r in mine):
        seen.cited, seen.saved_with = _citation_sources(root), _saved_with(root, collection)
        for r in mine:
            if _is_relationship(r["schema"]) and r["properties"].get("notes"):
                wanted.update(_relationship_sources(seen, r["id"], r["properties"]))
    seen.texts = {sid: text_of(root, sid) for sid in sorted(wanted - batch_ids)}
    if _built(root):
        def find_name(name: str, sname: str):
            return next((h for h in query.find(root, name, sname, field="name", limit=1) if h["score"] >= 0.9), None)
        seen.find_name = find_name
    return seen

