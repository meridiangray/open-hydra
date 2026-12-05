"""operations/sources.py — keep the sources an import proposed (plans/operations.md §6, the Folder, Zotero and Calibre
connectors).

An item is a plain dict `{key, action, data, label}` (scribble-zero's Item as data). `data` carries the file (`file`, the
full path; or `folder` + `path`), `csl` (the metadata, CSL-JSON), optionally `identifiers` (`namespace:value` strings: `doi:10.1/x`, `isbn:...`), `tags` and `notes` (lists of text) and
`collection` (the Hydra collection this item goes to; else the call's).

    keep    a new source: the file is kept as `.hydra/sources/files/<collection>/<name>`, the entry in
            `.hydra/sources/entries/<collection>.json`; the key is the entry's `importKey` (a list: one source can be
            known to several importers). A file hydra cannot read yet (a scan with no text layer, an image) is kept the
            same way, its text left for a Read run. A file already kept under another key only gains the key.
    amend   the source the key names gets the metadata it lacks; a field that has a value is never changed
    skip    nothing

The write is `import_sources`, a pipeline operation: a preview writes nothing, the apply's message is named by
the operation (`import.folder: 2 kept`), and the pipeline asks for the archive rebuild (`rebuild`) when files changed."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from hydra.api import files, hooks, mint
from hydra.api.ctx import Ctx
from hydra.api.errors import IngestError
from hydra.api.pipeline import Plan
from hydra.api.recordcheck import VALID_NAME
from hydra.api.registry import Registry, operation
from hydra.api.sources import SOURCE_FILES, build_index, load_records, new_source, source_entries
from hydra.archive import collections_io, layout
from hydra.schema import dates

KEY_PROP = "importKey"               # the Document property (template schema, extensions/artifact.yaml) holding the keys
OPERATIONS = Registry()              # this package's own: nothing here is an MCP tool or a CLI word
# What an import can state about a source: the item's field (CSL names, plus tags and notes) -> the Hydra property.
# `amend` fills these when empty and never changes one that has a value.
PROPS = {"author": "author", "issued": "publishedAt", "language": "language", "publisher": "publisher",
         "abstract": "summary", "URL": "sourceUrl", "identifiers": "identifiers", "tags": "keywords",
         "notes": "notes"}
NOT_READ = "text not extracted yet; a Read run (OCR for a scan) makes it"


def known_keys(root) -> set[str]:
    """Every import key (`sha256:<hash>`, `zotero:KEY`, `calibre:<uuid>/<id>`, `archivebox:<timestamp>`) of the kept sources."""
    return {str(k) for r in source_entries(Path(root)) for k in (r.get("properties") or {}).get(KEY_PROP) or ()}


def kept_state(root) -> dict[str, list[str]]:
    """{key: the item fields (names of PROPS) its source already has a value for}: what an importer compares a changed
    item against, to propose an amend only when the item says something the source lacks."""
    out: dict[str, list[str]] = {}
    for r in source_entries(Path(root)):
        props = r.get("properties") or {}
        have = [name for name, prop in PROPS.items() if props.get(prop)]
        for k in props.get(KEY_PROP) or ():
            out[str(k)] = have
    return out


def _name(person) -> str:
    if isinstance(person, str):
        return person.strip()
    given, family = str(person.get("given") or "").strip(), str(person.get("family") or "").strip()
    return " ".join(x for x in (given, family) if x) or str(person.get("literal") or "").strip()


def _stated(data: dict) -> dict[str, list]:
    """What the item says, by PROPS name: {name: [values]}; only what has a value."""
    csl = data.get("csl") or {}
    out = {}
    authors = [n for n in (_name(p) for p in csl.get("author") or []) if n]
    if authors:
        out["author"] = authors
    parts = ((csl.get("issued") or {}).get("date-parts") or [[]])[0]
    if parts:
        when = "-".join([f"{int(parts[0]):04d}", *(f"{int(p):02d}" for p in parts[1:3])])
        if dates.bounds(when):
            out["issued"] = [when]
    for name in ("language", "publisher", "abstract", "URL"):
        if str(csl.get(name) or "").strip():
            out[name] = [str(csl[name]).strip()]
    for name in ("identifiers", "tags", "notes"):
        vals = [str(v).strip() for v in data.get(name) or [] if str(v).strip()]
        if vals:
            out[name] = vals
    return out


def _file_of(data: dict) -> Path:
    given = data.get("file") or (Path(str(data.get("folder") or "")) / str(data.get("path") or ""))
    return Path(str(given))


class ImportArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[dict] = Field(description="the proposed items: {key, action, data, label}")
    operation: str = Field("import.folder", description="the operation that proposed them; it names the change")
    collection: str = Field("import", description="the collection the new sources are kept in")


class ImportResult(BaseModel):
    kept: int
    amended: int
    skipped: int
    ids: list[str]
    problems: list[str] = []


def _stored_source(path: Path, sha1: str, title: str | None) -> dict:
    """The source document of a file hydra cannot read yet: stored whole, its text to be made by a Read run."""
    mime = files.TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    props = {"title": [title or path.stem], "retrievedAt": [datetime.now(timezone.utc).date().isoformat()],
             "fileName": [path.name], "mimeType": [mime], "contentHash": [sha1], "fileSize": [str(path.stat().st_size)],
             "processingStatus": [NOT_READ]}
    return {"id": mint.document_id(sha1), "schema": "Document", "properties": props}


def _readable(path: Path) -> bool:
    try:
        files.read(path)
    except IngestError:
        return False
    return True


def _plan_import(ctx: Ctx, args: ImportArgs, extra: dict):
    """-> (new [(collection, doc, file, dest)], amended entries, ids, problems, skipped): reads, writes nothing.
    `extra`: {copies: [(file, dest)] to copy at apply, tmp: the folder holding text files made from `data.text`}."""
    root = ctx.root
    entries = {r["id"]: r for r in source_entries(root)}
    by_key = {k: i for i, r in entries.items() for k in (r.get("properties") or {}).get(KEY_PROP) or ()}
    by_hash = {h: i for i, r in entries.items() for h in (r.get("properties") or {}).get("contentHash") or ()}
    stored: dict[str, set] = {}
    added, new_hash, changed, ids, problems, skipped = [], {}, set(), [], [], 0

    def fill(eid: str, key: str, stated: dict) -> bool:
        entry = entries[eid]
        props, did = {**entry["properties"]}, False
        if key not in (props.get(KEY_PROP) or []):
            props[KEY_PROP], did = [*(props.get(KEY_PROP) or []), key], True
        for name, vals in stated.items():
            if not props.get(PROPS[name]):
                props[PROPS[name]], did = vals, True
        if did:
            entries[eid] = {**entry, "properties": props}
            changed.add(eid)
        return did

    seen = set()
    for item in args.items:
        key, action, data = str(item.get("key") or ""), item.get("action") or "keep", item.get("data") or {}
        label = str(item.get("label") or data.get("path") or key)
        if action == "skip" or key in seen:
            skipped += 1
            continue
        seen.add(key)
        stated = _stated(data)
        if action == "amend":
            eid = by_key.get(key)
            if eid is None:
                problems.append(f"{label}: nothing kept under {key} to amend")
            elif fill(eid, key, stated):
                ids.append(eid)
            else:
                skipped += 1
            continue
        if action != "keep":
            problems.append(f"{label}: unknown action '{action}'")
            continue
        if key in by_key:
            skipped += 1
            continue
        coll = str(data.get("collection") or args.collection)
        if not VALID_NAME.match(coll):
            raise IngestError(f"'{coll}' cannot name a collection (letters, digits, - and _)")
        if str(data.get("text") or "").strip() and not data.get("file"):   # text with no file (subtitles): its own .txt
            tmp = extra.setdefault("tmp", tempfile.TemporaryDirectory(prefix="hydra-import-"))
            stem = re.sub(r"[^\w.-]+", "-", str((data.get("csl") or {}).get("title") or key)).strip("-.")[:80] or "text"
            path = Path(tmp.name) / f"{stem}.txt"
            path.write_text(str(data["text"]).strip() + "\n", encoding="utf-8")
        else:
            path = _file_of(data)
        if not path.is_file():
            problems.append(f"{label}: {path} is not a file")
            continue
        sha1 = hashlib.sha1(path.read_bytes()).hexdigest()
        if sha1 in new_hash:                               # the same file twice in one run: one source, both keys
            props = new_hash[sha1]["properties"]
            props[KEY_PROP] = [*props[KEY_PROP], key]
            by_key[key] = new_hash[sha1]["id"]
            skipped += 1
            continue
        if sha1 in by_hash:                                # kept already, under another key: it only gains this one
            eid = by_hash[sha1]
            by_key[key] = eid
            if fill(eid, key, stated):
                ids.append(eid)
            else:
                skipped += 1
            continue
        title = (data.get("csl") or {}).get("title") or None
        if _readable(path):
            given = {"file": str(path), "title": title, **{k: stated[n][0] for k, n in (
                ("published", "issued"), ("language", "language"), ("publisher", "publisher"),
                ("summary", "abstract")) if n in stated}}
            doc, src, _ = new_source(root, coll, given)
        else:
            doc, src = _stored_source(path, sha1, title), path
            for prop, name in (("publishedAt", "issued"), ("language", "language"), ("publisher", "publisher"),
                               ("summary", "abstract")):
                if name in stated:
                    doc["properties"][prop] = [stated[name][0]]
        props = doc["properties"]
        props[KEY_PROP] = [key]
        for name in ("author", "URL", "identifiers", "tags", "notes"):
            if name in stated:
                props[PROPS[name]] = stated[name]
        folder = root / SOURCE_FILES / coll
        if coll not in stored:
            stored[coll] = {f.name for f in folder.glob("*")} if folder.is_dir() else set()
        name = src.name
        if name in stored[coll]:
            name = f"{sha1[:8]}-{name}"
        stored[coll].add(name)
        props["fileName"] = [name]
        copied = {str(c) for c in data.get("copy") or ()}
        for c in sorted(copied):                          # a large file is copied only when the item asks (`copy`)
            cp = Path(c)
            if cp.is_file():
                extra.setdefault("copies", []).append((cp, folder / (cp.name if cp.name not in stored[coll] else f"{sha1[:8]}-{cp.name}")))
                stored[coll].add(extra["copies"][-1][1].name)
        refs = [str(v) for k, v in (data.get("files") or {}).items() if str(v) not in copied and str(v) != str(path) and k != "info"]
        if refs:                                          # the rest stay where they are: their paths are recorded
            props["externalFiles"] = refs
        added.append((coll, doc, src, folder / name))
        new_hash[sha1] = doc
        by_key[key] = doc["id"]
        ids.append(doc["id"])
    return added, [entries[i] for i in sorted(changed)], ids, problems, skipped


@operation(name="import_sources", writes=True, toolset="import", into=OPERATIONS, result=ImportResult)
def import_sources(ctx: Ctx, args: ImportArgs) -> Plan:
    """Keep the sources an import proposed: new files as sources, missing metadata filled; nothing else changes."""
    extra: dict = {}
    added, amended, ids, problems, skipped = _plan_import(ctx, args, extra)
    root = ctx.root
    message = f"{args.operation}: {len(added)} kept" + (f", {len(amended)} amended" if amended else "")

    def apply():
        by_coll: dict[str, list] = {}
        for coll, doc, src, dest in added:
            by_coll.setdefault(coll, []).append(doc)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.read_bytes())
        for src, dest in extra.get("copies", ()):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.read_bytes())
        for coll, docs in by_coll.items():
            f = root / layout.SOURCE_ENTRIES / f"{coll}.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            collections_io.write(f, [*load_records(f), *docs], False)
        for entry in amended:
            f = root / layout.SOURCE_ENTRIES / f"{entry['collection']}.json"
            row = {k: v for k, v in entry.items() if k != "collection"}
            rows = [row if r.get("id") == entry["id"] else r for r in load_records(f)]
            collections_io.write(f, rows, False)
        for _, doc, _, _ in added:
            try:
                build_index(root, doc["id"])          # the source index, written with the kept source
            except IngestError:
                pass                                   # a scan has no text to index (`hydra index sources` says so)
            hooks.emit("source", root, doc["id"], f"{args.operation} {doc['id']}")
        return {"kept": len(added), "amended": len(amended), "skipped": skipped, "ids": ids, "problems": problems}
    return Plan(would={"keep": [d["id"] for _, d, _, _ in added], "amend": [e["id"] for e in amended], "skip": skipped,
                       "problems": problems},
                message=message, apply=apply,
                lines=tuple([*(f"keep {d['properties']['fileName'][0]}" for _, d, _, _ in added),
                             *(f"amend {e['id']}" for e in amended)]))


def apply_sources(root, items: list[dict], actor: str = "person", operation: str = "import.folder",
                  collection: str = "import", rebuild=None) -> dict:
    """Keep, amend or skip `items` (dicts) in the archive at `root`: named by `operation`.
    `rebuild`: called once when files changed (Apollo passes the archive's Rebuilder.request), so the wiki shows the new
    sources. -> {kept, amended, skipped, ids, problems, rebuild}."""
    ctx = Ctx(Path(root), actor=actor, confirm=True, rebuild=rebuild)
    out = import_sources(ctx, {"items": items, "operation": operation, "collection": collection})
    return {**out["result"], "rebuild": out.get("rebuild")}
