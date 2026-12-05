"""api/records.py — checking records, saving them with their source, and amending a saved collection.

Moved from hydra-mcp's `core` (check_records, ingest, storable) and `agent` (amend_records), plans/imports.md I2b;
`hydra_mcp.core` and `hydra_mcp.agent` keep every name as a re-export.

    check_records(root, records, collection=None, link_by="id", source=None) -> report   (writes nothing)
    ingest(root, records, source, collection=None, replace=False, ...)        -> what was saved (`save`)
    amend_records(root, collection, records=None, remove=None, ...)           -> preview, or what was changed
    registry operations: `check_records` (a read) and `amend_records` (a write, through the pipeline)

**Functional core, imperative shell** (imports.md §2b item 2). The check itself is `check(recs, seen, link_by)`: data
in, data out, no file read. Everything it needs from the archive is read first, by `look(root, recs, collection,
source)`, into one `Seen` (the ids in use, the declared nodes, the universe rows, the kept sources and their texts,
the citation rows...), plus two lookups it asks per record (`route_extras`, the name search for possible duplicates).
`amended(...)` is the pure part of an amend: which records change, which are added, what basis and qualifiers each
keeps. The functions that read and write files sit below them.

What an ingestion writes, and so what undoing it means:
  collections/<collection>.json                   the records
  .hydra/sources/entries/<collection>.json        the source: one document naming the evidence
      (a pasted text keeps it in bodyText; a file keeps fileName/mimeType/contentHash plus
      what extracted the text and the sha1 of that extraction, so re-extraction can be compared)
  .hydra/sources/files/<collection>/<file>        the original file, when the source is one
Every entity cites that document in `sources`, so each value traces back to the
text it came from (`hydra-ctl claims`, `hydra-ctl sources`). An entity already in
the archive that the text names is cited too, by a record with its exact name and
type, which hydra recognizes as the same entity. Relationships have no `sources`
field in FtM: they trace back through their collection, their `sourceUrl` and their citation rows (a relationship's
`notes` are checked against those sources' text). Delete what it wrote and
rebuild to undo it. A later ingestion can cite an earlier source by its id
(`source: {"id": ...}`) and then writes only its collection.

**Basis** (`_meta.basis`, {property: state}): a record gives it as `basis` or `_meta.basis`. On an amend, a value given
again keeps the state it had; `basis: {"birthDate": null}` removes that property's state (a state is never removed
by leaving it out). After a save or an amend, the `source` and `log` hooks are told (hydra.api.hooks).

**Reading** (`_meta.reading`, {"notes": text}): the quote with its OCR damage fixed, kept beside `notes`, which stays
as the source's text reads it and is still checked word for word. A reading that changes more than OCR damage is
refused (hydra.records.reading). On an amend a reading stays while its `notes` are given again unchanged;
`_meta.reading: {"notes": null}` removes it."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from hydra.build import run as build
from hydra.records import collectionops
from hydra.schema import loader as schema
from hydra.archive import collections_io, layout, manifest, recordindex
from hydra.api import hooks
from hydra.api.ctx import Ctx
from hydra.api.errors import ApiError, IngestError
from hydra.api.pipeline import Plan
from hydra.api.recordcheck import VALID_NAME, _about, _diff, _slug, amended, check, normalize, storable
from hydra.api.recordread import _h_of, _ids_in, look
from hydra.api.registry import operation
from hydra.api.sources import AGENT, SOURCE_FILES, build_index, load_records, new_source
from hydra.api.sources import existing_source as _existing_source
from hydra.universe import review as ureview


def check_records(root: Path, records: list[dict], collection: str | None = None, link_by: str = "id",
                  source: dict | None = None, context: frozenset = frozenset()) -> dict:
    """Everything wrong or worth knowing about a proposed batch, without writing.
    `errors` block an ingestion; `warnings` and the rest are for the reader.
    `collection`: the one being replaced, whose ids are free to reuse.
    `link_by="id"` (the default): a link written as a name that names exactly one
    record (in this batch or the archive) is written as that record's id, so it
    can never land on a namesake later; a name that names several is kept and
    listed in `ambiguous_links` with each candidate's distinguishing facts, for the
    model to answer with an id. `link_by="name"` keeps every link as written.
    A link must name the kind of entity its field takes (an Event's `involved` a
    legal entity, an Ownership's `asset` an asset). A record's `notes` must be in
    the text of its sources, word for word: the batch's `source` and the kept
    sources the record cites in `sources` (`fetch_source` keeps one); a relationship's
    also those it is cited with (citation rows, `sourceUrl`) or its collection was saved with. A note the record index
    already holds as found in its source (the source unchanged) is not looked for again.
    `context`: ids of records of the batch that are only there for the others to link to (an amend lists the records it
    leaves alone): they are not checked."""
    used = _ids_in(root, skip=collection)
    recs = normalize(records, used)
    return check(recs, look(root, recs, collection, source, used=used, context=context), link_by, context)


# ---- writing -----------------------------------------------------------------------------------------------------

def _publish_pinned(root: Path, recs: list[dict]) -> int:
    """An `upstream` pin is a promise that the H holds: a computed H pinned becomes published."""
    return ureview.publish_pinned(root, recs, by=AGENT)


def _rebuild(root: Path) -> str:
    return build.report(root, build.build_archive(root), verb="Rebuilt")


def ingest(root: Path, records: list[dict], source: dict, collection: str | None = None,
           replace: bool = False, rebuild: bool = True, link_by: str = "id", mode: str = "new") -> dict:
    """Check the batch; if it has no errors, write it as a new collection citing its
    source (a file, a text, or an earlier source by id), then rebuild and report
    what changed. Refuses an existing collection unless `replace`. `mode="add"` appends the
    records to the existing `collection` instead, and refuses an id it already holds."""
    source = source or {}
    if mode not in ("new", "add"):
        raise IngestError("mode is `new` (a new collection) or `add` (more records for an existing one)")
    adding = mode == "add"
    if adding and replace:
        raise IngestError("`mode=\"add\"` keeps the records already there; `replace` would drop them: use one")
    if adding and not collection:
        raise IngestError("say which `collection` to add to")
    per_record = not (source.get("id") or source.get("file") or source.get("text"))   # each record cites its own
    old_src = _existing_source(root, source["id"]) if source.get("id") else None
    stem = (Path(str(source["file"])).stem if source.get("file") else
            old_src["collection"] if old_src else str(source.get("title") or ("batch" if per_record else "text")))
    collection = collection or f"{_slug(str(source.get('title') or stem))}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    if not VALID_NAME.match(collection):
        raise IngestError(f"'{collection}' cannot name a collection (letters, digits, - and _)")
    cfile = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    if adding and not cfile.is_file():
        raise IngestError(f"no collection '{collection}' to add to; leave `mode` out to make it")
    if not adding and not replace and cfile.is_file() and not load_records(cfile):
        adding = True                     # an empty collection (collection_create made it): fill it
    report = check_records(root, records, collection if replace else None, link_by=link_by,
                           source=None if per_record else source)
    if per_record and report["ok"]:
        bare = [r["id"] for r in report["records"] if "sources" in schema.resolve(r["schema"])["props"]
                and not r["properties"].get("sources")]
        if bare:
            report["ok"] = False
            report["errors"].append(f"no `source` for the batch, and {len(bare)} records cite none of their own "
                                    f"({', '.join(bare[:5])}): give `source`, or `sources` on each record")
    if not report["ok"]:
        return {"saved": False, "errors": report["errors"], "warnings": report["warnings"],
                **({"ambiguous_links": report["ambiguous_links"]} if report["ambiguous_links"] else {})}
    sfile = root / layout.SOURCE_ENTRIES / f"{collection}.json"
    if not adding and (cfile.exists() or (sfile.exists() and not old_src)) and not replace:
        raise IngestError(f"collection '{collection}' exists; pass replace=true or another name")
    storable(report["records"])
    if per_record:
        doc, fpath, notes, sid = None, None, [], None
    elif old_src:
        doc, fpath, notes, sid = None, None, [], old_src["id"]
    else:
        doc, fpath, notes = new_source(root, collection, source)
        sid = doc["id"]
    # an existing entity the text names gets a record citing it, pinned to that entity's H (so it
    # is that entity, not a namesake): hydra-mcp made it from the entity, so the identity is certain
    pins = {a["existing_id"]: _h_of(root, a["existing_id"]) for a in report["will_also_cite"]}
    extra = normalize([{"schema": a["schema"], "properties": {"name": [a["name"]],
                                                              **({"upstream": [pins[a["existing_id"]]]}
                                                                 if pins[a["existing_id"]] else {})}}
                       for a in report["will_also_cite"]],
                      set(_ids_in(root, skip=collection if replace else None)) | {r["id"] for r in report["records"]})
    _publish_pinned(root, [*report["records"], *extra])
    cites = lambda r: "sources" in schema.resolve(r["schema"])["props"]
    recs = [{**r, "properties": {**r["properties"],
                                 "sources": list(dict.fromkeys((r["properties"].get("sources") or []) + [sid]))}}
            if cites(r) and sid else r for r in report["records"] + extra]
    ffile = root / SOURCE_FILES / collection / fpath.name if fpath else None
    written = [cfile] + ([sfile] if doc else []) + ([ffile] if ffile else [])
    old = {f: f.read_bytes() for f in written if f.exists()}
    for f in written:
        f.parent.mkdir(parents=True, exist_ok=True)
    if ffile:
        ffile.write_bytes(fpath.read_bytes())
    if doc:
        kept = [x for x in load_records(sfile) if x.get("id") != doc["id"]] if adding and sfile.exists() else []
        collections_io.write(sfile, [*kept, doc], False)
        build_index(root, doc["id"])                    # the source index: its text and pages, read once, here
    if adding:                                          # the records last: the record index locates their notes in the source
        have, lines = collections_io.read(cfile)
        collections_io.write(cfile, [*have, *recs], lines)
    else:
        collections_io.write(cfile, recs, False)
    manifest.pin_prefix(root, collection)               # ids fixed with the first write
    rel = [f.relative_to(root).as_posix() for f in written]
    out = {"saved": True, "collection": collection, "files": rel, "records": len(recs), "source_id": sid,
           **({"mode": "add", "added": len(recs)} if adding else {}),
           "evidence": ffile.relative_to(root).as_posix() if ffile else None,
           "existing_entities_cited": [c["name"] for c in report["existing_entities_cited"]]
                                      + [e["properties"]["name"][0] for e in extra],
           "warnings": report["warnings"] + notes,
           **({"extra_fields": report["extra_fields"]} if report["extra_fields"] else {}),
           "undo": f"delete {', '.join(rel)}, then `hydra-ctl build`"}
    if not rebuild:
        return out
    try:
        summary = build.build_archive(root)
    except Exception as e:                            # put the archive back as it was
        for f in written:
            if f == ffile:
                f.write_bytes(old[f]) if f in old else f.unlink(missing_ok=True)
            else:
                collections_io.restore(f, old.get(f))
        raise IngestError(f"the build failed, so nothing was kept: {e}") from None
    out.update({"build": build.report(root, summary, verb="Rebuilt"),
                "issues": [i for i in summary.get("issues") or [] if i.get("file") in set(rel)
                           or i.get("code", "").startswith("facts.")],
                "ambiguous_links": report["ambiguous_links"]})
    if sid:
        hooks.emit("source", root, sid)
    hooks.emit("log", root, f"save {collection}: {'added ' if adding else ''}{len(recs)} records")
    return out


_PLANS: dict[tuple, dict] = {}


def _plan_amend(root: Path, collection: str, records, remove, link_by: str, details: bool) -> dict:
    """Read the collection, amend it (pure), check the changed and added records: everything amend_records needs to answer
    or write. The plan of a preview is kept, and the confirm that follows with the same inputs on the same records is
    written from it: nothing is checked twice."""
    key = (str(root), collection, json.dumps([records, remove, link_by, details], sort_keys=True, default=str),
           recordindex.index(root).stamp())
    if key in _PLANS:
        return _PLANS[key]
    f = root / layout.COLLECTIONS_DIR / f"{collection}.json"
    stored, lines = collections_io.read(f)
    if stored is None:
        raise IngestError(f"no collection '{collection}'")
    by_id = {r["id"]: r for r in stored}
    try:
        pre = collectionops.prefix_of(root, collection)
    except Exception:
        pre = ""
    a = amended(stored, records, remove, pre, collection)
    report = check_records(root, [*[{k: v for k, v in x.items() if k in ("id", "schema", "properties", "_meta")}
                                    for x in a.merged], *a.added], collection, link_by=link_by,
                           context=frozenset(x["id"] for x in a.merged) - set(a.changed))
    added_ids = [x["id"] for x in report["records"] if x["id"] not in by_id]
    touched = set(a.changed) | set(added_ids)
    mine = lambda m: (_about(m) in touched) or _about(m) is None
    errors = [m for m in report["errors"] if mine(m)]
    warns = [m for m in report["warnings"] if mine(m)]
    out = {"collection": collection, "changed": a.changed, "added": len(a.added), "removed": sorted(a.removed)}
    cap = 10
    out["warnings"] = warns if details else warns[:cap]
    if len(warns) > len(out["warnings"]):
        out["warnings_more"] = len(warns) - len(out["warnings"])
    amb = [x for x in report["ambiguous_links"] if x.get("record") in touched]
    out["ambiguous_links"] = amb if details else len(amb)
    preview = {"saved": False, "preview": True, **out,
               "diff": {rid: _diff(by_id[rid], a.new_of[rid]) for rid in a.changed},
               "added_records": [{"id": x["id"], "schema": x["schema"]} for x in report["records"] if x["id"] in added_ids],
               "next": "confirm with the person, then call again with confirm=true"}
    message = f"amend {collection}: {len(a.changed)} changed, {len(a.added)} added, {len(a.removed)} removed"
    if len(_PLANS) > 8:
        _PLANS.clear()
    _PLANS[key] = {"file": f, "stored": stored, "lines": lines, "amended": a, "report": report, "added_ids": added_ids,
                   "touched": touched, "errors": errors, "out": out, "preview": preview, "message": message}
    return _PLANS[key]


def _write_amend(root: Path, p: dict) -> list[dict]:
    """Write the amended collection `p` (from _plan_amend); -> the records written."""
    a, stored = p["amended"], p["stored"]
    fixed = {x["id"]: x for x in storable(p["report"]["records"])}
    old_sources = {r["id"]: (r.get("properties") or {}).get("sources") for r in stored}
    for rid in p["added_ids"]:                                  # new records cite what the collection cites
        r = fixed[rid]
        if not r["properties"].get("sources") and old_sources:
            first = next((s for s in old_sources.values() if s), None)
            if first and "sources" in schema.resolve(r["schema"])["props"]:
                r["properties"]["sources"] = list(first)
    for rid, new in a.new_of.items():                           # FtM `referents` (the ids merged into it) stay
        if new.get("referents") and rid in fixed:
            fixed[rid]["referents"] = new["referents"]
    out_recs = [fixed[x["id"]] if x["id"] in p["touched"] else x for x in a.merged] + [fixed[i] for i in p["added_ids"]]
    collections_io.write(p["file"], out_recs, p["lines"])
    return out_recs


def amend_records(root: Path, collection: str, records: list[dict] | None = None,
                  remove: list[str] | None = None, link_by: str = "id", confirm: bool = True,
                  details: bool = False, rebuild: bool = True) -> dict:
    """Change an existing collection record by record: each of `records` with an `id`
    already in it replaces that record (the whole record: give every property it keeps);
    one with a new or no id is added; `remove` drops records by id. Checked as `save`
    checks, but only the records being changed count: what is wrong with the others is
    one summary line. Previews unless `confirm`; nothing is written if the changed
    records have errors. `details`: the full warnings and ambiguous links.
    A basis state is kept for a value given again; `basis: {"<property>": null}` removes it.
    `rebuild=False` (as `ingest`): the write only; the caller builds later (`build` is None)."""
    p = _plan_amend(root, collection, records, remove, link_by, details)
    if p["errors"]:
        return {"saved": False, "errors": p["errors"], **p["out"]}
    if not confirm:
        return p["preview"]
    f = p["file"]
    before = f.read_bytes()
    _write_amend(root, p)
    rep = None
    if rebuild:
        try:
            rep = _rebuild(root)
        except Exception as e:
            collections_io.restore(f, before)
            raise IngestError(f"the build failed, so nothing was kept: {e}") from None
    hooks.emit("log", root, p["message"])
    return {"saved": True, **p["out"], "build": rep}


# ---- the operations (hydra.api registry: one definition for every front end) --------------------------------------

LinkBy = Literal["id", "name"]


class CheckArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: list[dict] = Field(description="the proposed records: [{schema, properties, id?, basis?}]")
    collection: str | None = Field(None, description="the collection being replaced or amended (its ids are free to reuse)")
    source: dict | None = Field(None, description='the batch\'s source as `save` takes it: {"id"}, {"file"} or {"text"}')
    link_by: LinkBy = Field("id", description="id: a link naming one record is written as its id; name: links as written")


class CheckResult(BaseModel):
    ok: bool
    errors: list[str]
    warnings: list[str]
    records: list[dict]
    extra_fields: list[dict]
    links: list[dict]
    ambiguous_links: list[dict]
    roles: list[dict]
    possible_duplicates: list[dict]
    existing_entities_cited: list[dict]
    will_also_cite: list[dict]
    keyed: list[dict]
    note: str | None = None


def _archive(ctx: Ctx) -> Path:
    if not (ctx.root / layout.MANIFEST).is_file():
        raise ApiError("not_found", f"no archive at {ctx.root}", "pass the archive folder")
    schema.ensure_for(ctx.root)
    return ctx.root


@operation(name="check_records", toolset="core", cli="records check", route="POST /records/check")
def check_op(ctx: Ctx, args: CheckArgs) -> CheckResult:
    """Dry run of a save: check proposed records and write nothing.

    Returns `errors` (they would block a save), `warnings`, how each link resolves (this batch, the archive, or a bare
    name), the position each role ranks as, and possible duplicates. A link to the wrong kind of entity is refused, and
    so is a note that is not, word for word, in the record's sources (the batch `source`, the kept sources it cites;
    for a relationship also its citation rows and the sources its collection was saved with)."""
    root = _archive(ctx)
    return CheckResult.model_validate(check_records(root, args.records, args.collection, link_by=args.link_by,
                                                    source=args.source))


class AmendArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collection: str = Field(description="the saved collection to change")
    records: list[dict] = Field([], description="records to replace (an id the collection holds: the whole record) "
                                                "or add (a new or no id); `basis: {property: null}` removes a state")
    remove: list[str] = Field([], description="ids of records to drop")
    link_by: LinkBy = "id"
    details: bool = Field(False, description="the full warnings and ambiguous links, and the other records' errors")


class AmendResult(BaseModel):
    collection: str
    changed: list[str]
    added: list[str]
    removed: list[str]
    warnings: list[str]


@operation(name="amend_records", writes=True, toolset="core", cli="records amend", route="POST /records/amend",
           result=AmendResult)
def amend_op(ctx: Ctx, args: AmendArgs) -> Plan:
    """Change a saved collection record by record: replace a record by its id, add one, or remove some.

    Checked as a save is, but only the records being changed count. Previews unless `confirm`; with errors in the
    changed records nothing is written and the errors come back (`invalid`). A value given again keeps its basis
    state; `basis: {"birthDate": null}` removes one."""
    root = _archive(ctx)
    try:
        p = _plan_amend(root, args.collection, args.records, args.remove, args.link_by, args.details)
    except IngestError as e:
        raise ApiError("not_found" if str(e).startswith("no ") else "invalid", str(e)) from None
    if p["errors"]:
        raise ApiError("invalid", f"{len(p['errors'])} error(s) in the changed records of {args.collection}: "
                                  f"{p['errors'][0]}", payload={"errors": p["errors"], **p["out"]})

    def apply():
        _write_amend(root, p)
        hooks.emit("log", root, p["message"])
        return AmendResult(collection=args.collection, changed=p["out"]["changed"], added=list(p["added_ids"]),
                           removed=p["out"]["removed"], warnings=p["out"]["warnings"])
    lines = tuple([f"change {rid}" for rid in p["out"]["changed"]] + [f"add {i}" for i in p["added_ids"]]
                  + [f"remove {rid}" for rid in p["out"]["removed"]])
    return Plan(would=p["preview"], message=p["message"], apply=apply, lines=lines)
