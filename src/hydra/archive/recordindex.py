"""recordindex.py — what the archive's records are, kept beside them so no reader opens a collection to find out.

    .hydra/cache/records.jsonl         one row per record (a collection's, and each source entry as `sources/<file>`):
        {id, bare, collection, schema, name, sources: [ids], hid, notes: [{quote, source, page, printed, start, end, text_sha1}],
         ends: [two record ids of a tie], alias: [names], props: {property: [values]}}
    .hydra/cache/records.meta.json   {collection: {file, v, count, schemas: {schema: n}, sources: [ids]}}: written last by every
                                     write, and the one file a reader looks at (its stamp). Both live in the cache, not in parsed/: an H
                                     is minted at random and a row follows its file's order, and two builds of one archive write the
                                     same parsed/ bytes

`id` is the id as the build prefixes it (`g:s1`), `bare` as the file keeps it (`s1`). `ends` are the first values of the first two
of TIE_ENDS the record holds (a tie's two ends, as the file writes their ids: `names()` says the tie "A → B"), `alias` its `alias`
values, `props` every property but those kept as rows of their own (`notes`, `sources`): what a reader
of links, dates, roles or a source entry's kind hints needs, so it opens no collection file. A note's `page` is the PDF page its
quote starts on ("14", "14-15" over a page break), `printed` the number printed on it; `source` and `text_sha1` are
set only for a note found word for word in a source whose text then had that sha1: such a note is not checked again
until the source changes. `page`, `start` and `end` come from the source index's `locate` (the citation rows' pages when the quote
is not found in the text).

The writes that change records keep it in the same call (`update`: collections_io.write, so upsert / remove / amend /
save / rebase / collectioncopy / upgrade; a citation write calls `update` for the collections of the records it cites);
the build rewrites it whole (`rebuild`, which also sets each `hid`); `hydra index records` makes it for an archive that has
none. `index` never reads a collection file and never rebuilds: an archive with none, or one of an older row format,
raises an error naming that command.

    index(root)   -> RecordIndex: .record(id) .records(collection=, schema=, group=) .home(id) .homes(id) .name(id) .names()
                     .where(id) .pages(id) .page(collection, offset, limit) .counts() .source_titles() .ids(skip=)
                     .located(collection, bare, quote, source, sha)
    update(root, name)    the rows of one collection (or `sources/<file>`) from its file, after a write
    rebuild(root)         every row again, with each record's H from the last universe build
"""
from __future__ import annotations

import json
from pathlib import Path

from hydra.archive import layout, manifest, resources
from hydra.archive.io import write_atomic
from hydra.archive import collmeta
from hydra.records import recparse
from hydra.schema.prefixes import resolve_prefixes
from hydra.sources import citations, sourceindex, sourcetitle
from hydra.universe import layer

VERSION = 2                                               # the row format: a collection kept at an older one is read again
TIE_ENDS = ("member", "employee", "person", "subject", "agent", "owner", "holder", "director", "payer", "source",
            "organization", "employer", "relative", "associate", "object", "client", "asset", "post", "beneficiary", "target",
            "entity", "location")                         # a GeoLink: the entity, then the place
OWN_ROWS = ("notes", "sources")                          # kept as rows of their own: not in `props`
_MEM: dict[str, tuple] = {}


def _stamp(f: Path):
    try:
        st = Path(f).stat()
    except OSError:
        return None
    return [st.st_mtime_ns, st.st_size]


def files(root) -> dict[str, Path]:
    """{collection: file} of every collection and source entry file; an entry file is `sources/<file>`."""
    cols, entries = resources.record_files(root)
    return {**{f.stem: f for f in cols}, **{f"{layout.SOURCE_COLLECTION}{f.stem}": f for f in entries}}


def written(f) -> None:
    """A collection or source entry file was just written: keep its rows (any other file, or one outside an archive, is left)."""
    f = Path(f).absolute()
    for root, name, folder in ((f.parent.parent, f.stem, layout.COLLECTIONS_DIR),
                               (f.parents[3] if len(f.parents) > 3 else None, f"{layout.SOURCE_COLLECTION}{f.stem}", layout.SOURCE_ENTRIES)):
        if root is not None and f.parent == root / folder and (root / layout.MANIFEST).is_file():
            return update(root, name)


def _first(props: dict, *keys) -> str:
    for k in keys:
        for v in props.get(k) or ():
            if str(v).strip():
                return str(v).strip()
    return ""


def _ends(props: dict) -> list[str]:
    return [v[0] for k in TIE_ENDS for v in [props.get(k)] if isinstance(v, list) and v and isinstance(v[0], str)][:2]


def _load_file(f: Path) -> list[dict]:
    """The records of one collection file; a file that does not read raises ValueError naming it."""
    try:
        return recparse.raw_records(Path(f).read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        raise ValueError(f"{Path(f).name}: the collection file does not read ({e})") from None


def _cites(root) -> dict[tuple[str, str], dict]:
    return {(r.split(":", 1)[-1], s.split(":", 1)[-1]): d for (r, s), d in citations.load(root).items()}


def _kept(root):
    """(source id -> its source index, None when it has none), read at most once each."""
    entries: dict[str, dict] = {}
    for n, f in files(root).items():
        if n.startswith(layout.SOURCE_COLLECTION):
            entries.update({str(r["id"]): {**r, "collection": f.stem} for r in _load_file(f)})

    def of(sid):
        e = entries.get(str(sid)) or entries.get(str(sid).split(":", 1)[-1])
        return sourceindex.read(root, e) if e else None
    return of


def _notes(rec: dict, prior: dict | None, cites: dict, kept) -> list[dict]:
    props = rec.get("properties") or {}
    quotes = [str(n) for n in props.get("notes") or () if str(n).strip()]
    if not quotes:
        return []
    bare = str(rec["id"]).split(":", 1)[-1]
    sources = [str(s) for s in props.get("sources") or ()]
    have = {(n["quote"], n["source"]): n for n in (prior or {}).get("notes") or ()}
    out = []
    for q in quotes:
        hit = None
        for sid in sources:
            si = kept(sid)
            old = have.get((q, sid))
            if old and si and old.get("text_sha1") == si.text_sha1 and old.get("start") is not None:
                hit = old
                break
            at = si.locate(q) if si else None
            if at:
                hit = {"quote": q, "source": sid, "text_sha1": si.text_sha1, "page": at["span"], "start": at["start"],
                       "end": at["end"], "printed": si.label(at["page"]) if at["page"] == at["span"] and at["page"] else None}
                break
        cite = next((c for sid in ([hit["source"]] if hit else sources)
                     for c in [cites.get((bare, str(sid).split(":", 1)[-1]))] if c and (c.get("pdfPages") or c.get("pages"))), None)
        if hit is None:
            hit = {"quote": q, "source": sources[0] if sources else None, "text_sha1": None, "start": None, "end": None,
                   "page": (cite or {}).get("pdfPages") or (cite or {}).get("pages") or None,
                   "printed": (cite or {}).get("pages") if (cite or {}).get("pdfPages") else None}
        out.append(hit)
    return out


def _rows(name: str, f: Path, prefix: str, prior: dict, cites: dict, kept) -> list[dict]:
    out = []
    for r in _load_file(f):
        bare = str(r["id"])
        props = r.get("properties") or {}
        row = {"id": f"{prefix}:{bare}", "bare": bare, "collection": name, "schema": r.get("schema") or "",
               "name": _first(props, "name", "title", "fileName"),
               "sources": [str(s) for s in props.get("sources") or ()],
               "hid": (prior.get(bare) or {}).get("hid"),
               "notes": _notes(r, prior.get(bare), cites, kept),
               "ends": _ends(props), "alias": [str(a) for a in props.get("alias") or () if str(a).strip()],
               "props": {k: v for k, v in props.items() if k not in OWN_ROWS}}
        out.append(row)
    return out


def _meta_of(f: Path, rows: list[dict], root) -> dict:
    schemas: dict[str, int] = {}
    sources: dict[str, None] = {}
    for r in rows:
        schemas[r["schema"] or "Other"] = schemas.get(r["schema"] or "Other", 0) + 1
        sources.update(dict.fromkeys(r["sources"]))
    return {"file": Path(f).relative_to(root).as_posix(), "v": VERSION, "count": len(rows),
            "schemas": schemas, "sources": list(sources)}


def _read(root: Path, strict: bool = False):
    """(meta, {collection: [rows]}) as kept, in file order; ({}, {}) when there is none. Files that are there but do
    not read give ({}, {}) too, or raise ValueError when `strict`."""
    jf, mf = root / layout.RECORDS_JSONL, root / layout.RECORDS_META
    meta, by = {}, {}
    if jf.is_file() and mf.is_file():
        try:
            meta = json.loads(mf.read_text(encoding="utf-8"))
            for line in jf.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    by.setdefault(row["collection"], []).append(row)
        except (ValueError, KeyError, OSError) as e:
            if strict:
                raise ValueError(f"{root}: the record index does not read ({e})") from None
            meta, by = {}, {}
    return meta, by


def _save(root: Path, meta: dict, by: dict) -> None:
    """The rows, then the meta file last: its stamp is what every reader checks."""
    rows = [r for n in files(root) for r in by.get(n, ())]
    write_atomic(root / layout.RECORDS_JSONL, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    write_atomic(root / layout.RECORDS_META, json.dumps(dict(sorted(meta.items())), ensure_ascii=False, indent=1) + "\n")
    _MEM.pop(str(root), None)


def _sync(root: Path, names, meta: dict, by: dict, hids: dict | None = None):
    """Read the files of `names` again into rows (entries first: their sha1 says which notes are located)."""
    current = files(root)
    meta = {n: m for n, m in meta.items() if n in current}
    by = {n: rows for n, rows in by.items() if n in current}
    pre = resolve_prefixes(list(current), manifest.prefix_conf(root), resources.archive_prefix(root))
    cites, kept = _cites(root), _kept(root)
    for n in sorted((n for n in names if n in current), key=lambda n: (not n.startswith(layout.SOURCE_COLLECTION), n)):
        by[n] = _rows(n, current[n], pre[n], {r["bare"]: r for r in by.get(n, ())}, cites, kept)
        meta[n] = _meta_of(current[n], by[n], root)
    if hids:
        for rows in by.values():
            for r in rows:
                r["hid"] = hids.get(r["id"], r["hid"])
    return meta, by


def update(root, name: str) -> None:
    """The rows of one collection (or `sources/<file>`) from its file, kept in the same call as the write that changed it."""
    root = Path(root)
    if not (root / layout.RECORDS_META).is_file():
        return rebuild(root)                              # the first write of an archive that has none
    try:
        meta, by = _read(root, strict=True)
    except ValueError:
        return rebuild(root)                              # a damaged index: every collection again, not this one alone
    meta, by = _sync(root, {name}, dict(meta), dict(by))   # a name with no file any more is dropped by the sync
    _save(root, meta, by)


def rebuild(root, hids: dict | None = None) -> None:
    """Every row again from the files, with each record's H (`hids`: record id -> H, from the last universe build: records.entities.record_hs)."""
    root = Path(root)
    meta, by = _read(root)
    meta, by = _sync(root, set(files(root)), dict(meta), dict(by), hids)
    _save(root, meta, by)


def index(root) -> "RecordIndex":
    """The index of the archive at `root`: one stat of its meta file (every write of it ends with that file), then the
    object kept in this process. A reader never looks at the collection files."""
    key = str(root)
    stamp = _stamp(Path(root) / layout.RECORDS_META)
    hit = _MEM.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    root = Path(root)
    meta, by = _read(root)
    if stamp is None or any(m.get("v") != VERSION for m in meta.values()):
        raise ValueError(f"{root} has no record index of this row format: run `hydra index records` on it")
    got = RecordIndex(root, meta, by, stamp)
    _MEM[key] = (stamp, got)
    return got


class RecordIndex:
    def __init__(self, root: Path, meta: dict, by: dict, key=None):
        self.root, self.meta, self.by, self._key = root, meta, by, key
        self.rows = [r for rows in by.values() for r in rows]
        self._id: dict[str, list[dict]] = {}
        self._bare: dict[str, list[dict]] = {}
        for r in self.rows:
            self._id.setdefault(r["id"], []).append(r)
            self._bare.setdefault(r["bare"], []).append(r)
        self._ids: dict = {}
        self._names: dict | None = None
        self._by_name: dict | None = None

    def stamp(self) -> tuple:
        """What the meta file was when the rows were read: equal while no write has changed a record."""
        return tuple(self._key or ())

    def _hits(self, rid) -> list[dict]:
        rid = str(rid or "").strip()
        return self._id.get(rid) or self._bare.get(rid) or self._bare.get(rid.split(":", 1)[-1], [])

    def holders(self, rid) -> list[dict]:
        """The rows whose id as kept is `rid` or `rid` without its prefix, whatever collection they are in."""
        rid = str(rid or "").strip()
        local = rid.split(":", 1)[-1]
        return [*self._bare.get(rid, ()), *(self._bare.get(local, ()) if local != rid else ())]

    def record(self, rid) -> dict | None:
        hits = self._hits(rid)
        return hits[0] if hits else None

    def homes(self, rid) -> list[str]:
        """Every collection holding a record with this id (as kept `s1` or as the build prefixes it `g:s1`)."""
        return [r["collection"] for r in self._hits(rid)]

    def home(self, rid) -> str | None:
        return next(iter(self.homes(rid)), None)

    def name(self, rid) -> str:
        return (self.record(rid) or {}).get("name") or ""

    def names(self) -> dict[str, str]:
        """{record id: what to call it} for every record of the collections: its name, else (a tie) its two ends' names as
        "A → B"; by the id as the file keeps it and as the build prefixes it."""
        if self._names is None:
            rows = self.records()
            names = {r["bare"]: r["name"] for r in rows if r["name"]}
            say = lambda i: names.get(i) or names.get(i.split(":", 1)[-1]) or i
            for r in rows:
                if not r["name"] and len(r["ends"]) == 2:
                    names[r["bare"]] = f"{say(r['ends'][0])} → {say(r['ends'][1])}"
            for r in rows:
                if r["bare"] in names:
                    names.setdefault(r["id"], names[r["bare"]])
            self._names = names
        return self._names

    def by_name(self, schema: str, name: str) -> list[dict]:
        """The rows of the collections' records of this schema called `name` (case aside; a tie by "A → B"), in file order."""
        if self._by_name is None:
            names = self.names()
            self._by_name = {}
            for r in self.records():
                if names.get(r["bare"]):
                    self._by_name.setdefault((r["schema"], names[r["bare"]].lower()), []).append(r)
        return self._by_name.get((schema, str(name).lower()), [])

    @staticmethod
    def properties(row: dict) -> dict:
        """The record's properties as its file keeps them: `props`, with its `sources` and `notes` put back."""
        return {**row["props"], **({"sources": row["sources"]} if row["sources"] else {}),
                **({"notes": [n["quote"] for n in row["notes"]]} if row["notes"] else {})}

    def entries(self) -> list[dict]:
        """The rows of the kept source documents (every `sources/<file>` collection)."""
        return [r for n, rows in self.by.items() if n.startswith(layout.SOURCE_COLLECTION) for r in rows]

    def records(self, collection: str | None = None, schema: str | None = None, group: str | None = None) -> list[dict]:
        names = None
        if group is not None:
            names = list(dict.fromkeys(collmeta.groups(manifest.read(self.root)).get(group, {}).get("collections") or ()))
        rows = [r for n in (names if names is not None else [collection] if collection else
                            [n for n in self.by if not n.startswith(layout.SOURCE_COLLECTION)])
                for r in self.by.get(n, ())]
        return [r for r in rows if schema is None or r["schema"] == schema]

    def page(self, collection: str, offset: int = 0, limit: int = 200) -> tuple[int, list[dict]]:
        rows = self.by.get(collection, [])
        return len(rows), rows[max(0, offset):max(0, offset) + max(1, limit)]

    def counts(self) -> dict[str, dict]:
        return {n: {"count": m["count"], "schemas": m["schemas"], "sources": m["sources"]} for n, m in self.meta.items()}

    def where(self, rid) -> list[dict]:
        """Where each of the record's notes stands: [{source, page, printed, quote, start, end}]."""
        row = self.record(rid)
        return [{k: n.get(k) for k in ("source", "page", "printed", "quote", "start", "end")}
                for n in (row or {}).get("notes") or ()]

    def pages(self, rid) -> list[str]:
        return list(dict.fromkeys(n["page"] for n in self.where(rid) if n["page"]))

    def source_titles(self) -> dict[str, str]:
        """{source id: title}, as the source entries name it (by the id the entry is kept under and as the build prefixes it)."""
        out = {}
        for r in self.rows:
            if r["collection"].startswith(layout.SOURCE_COLLECTION):
                title = sourcetitle.scrub(r["name"]) if r["name"] else r["bare"]
                out[r["bare"]] = out[r["id"]] = title
        return out

    def ids(self, skip: str | None = None) -> dict[str, str]:
        """{record id as kept: the file holding it (relative to the archive)}, the first holder winning; the files
        named `skip` (a collection being replaced, and the entry file of that name) are left out."""
        if skip not in self._ids:
            out = {}
            for r in self.rows:
                if r["collection"].rpartition("/")[2] != skip:
                    out.setdefault(r["bare"], self.meta[r["collection"]]["file"])
            self._ids[skip] = out
        return self._ids[skip]

    def located(self, collection: str, bare: str, quote: str, source: str, sha: str | None) -> bool:
        """Is this note of this record already found word for word in `source`, whose text (sha1 `sha`) is the one it was found in?"""
        return bool(sha) and any(r["bare"] == bare and any(n["quote"] == quote and n["source"] == source and n["text_sha1"] == sha
                                                          for n in r["notes"]) for r in self.by.get(collection, ()))
