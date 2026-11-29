"""history/savedialog.py — the desktop's Save dialog: what it shows, and what it can do beside saving."""
from __future__ import annotations

from pathlib import Path, PurePosixPath

from hydra.schema import loader as hschema
from hydra.archive import layout, collections_io
from hydra.archive.history import store, read, branches, saves, rewrite


# ----------------------------------------------------------- the Save dialog
# `plan` is what the desktop's Save dialog shows; `record_diff`, `discard`, `restore_preview`, `restore_to`, `amend`
# and `recent` are what it can do beside saving. Each write is a step (discard, restore) or a rewrite asked for by
# name (amend: the newest save's words only).

FOLDERS = {"articles": "Articles", "resources": "Media", "tasks": "Tasks", "enrich": "Enrichments",
           "packages": "Packages", "workflows": "Workflows", "ui": "Reader"}


def _group(rel: str) -> str:
    if rel.startswith(layout.COLLECTIONS_DIR + "/"):
        return "collections"
    if rel.startswith(layout.SOURCES_DIR + "/"):
        return "sources"
    if store.DECISION_FILES.search(rel) or rel == layout.CANON:
        return "review"
    if rel.startswith((layout.RULES_DIR + "/", layout.SCHEMA_DIR + "/")) or rel in (
            layout.MANIFEST, "wiki.yaml", layout.UNIVERSE_WIKI, layout.UNIVERSE_MANIFEST):
        return "rules"
    return "files"


def _rule_label(rel: str) -> str:
    if rel.startswith(layout.SCHEMA_DIR + "/"):
        return "Schema"
    if rel.startswith(layout.RULES_DIR + "/defaults/"):
        return "Defaults"
    if rel.startswith(layout.UNIVERSE_DIR + "/"):
        return "universe/" + PurePosixPath(rel).name
    return PurePosixPath(rel).name


def _file_label(rel: str) -> str:
    parts = PurePosixPath(rel).parts
    if parts[0] == layout.INTERNAL and len(parts) > 2:
        return FOLDERS.get(parts[1], parts[1].capitalize())
    return PurePosixPath(rel).name


def _name_index(root, files: dict) -> dict:
    """id -> the name a reader knows a record by, over every collection in `files`."""
    out = {}
    for rel, sha in files.items():
        if read._kind(rel) == "collection":
            for rid, rec in (read._records(store.get(root, sha)) or {}).items():
                out[rid] = saves._name_of(rec, rid)
    return out


def _schema():
    hschema.ensure()
    return hschema


def _edge(schema: str) -> dict | None:
    return (_schema().SCHEMA.get(schema) or {}).get("edge")


def _type_label(schema: str) -> str:
    return (_schema().SCHEMA.get(schema) or {}).get("label") or schema


def _ends(rec: dict, edge: dict) -> list[str]:
    p = rec.get("properties") or {}
    return [str(v) for k in (edge.get("source"), edge.get("target")) for v in (p.get(k) or [])]


def _named(names: dict, v) -> str:
    """A value's name when it is a record's id, kept (`org-1`) or as the build prefixes it (`saud:org-1`)."""
    v = str(v)
    return names.get(v) or names.get(v.split(":", 1)[-1]) or v


def _item(rec: dict, rid: str, change: str, names: dict) -> dict:
    schema = str(rec.get("schema") or "")
    edge = _edge(schema)
    props = rec.get("properties") or {}
    out = {"id": rid, "change": change, "type": _type_label(schema), "sourced": bool(props.get("sources"))}
    if edge:
        p = props
        src = [_named(names, v) for v in p.get(edge.get("source")) or []]
        tgt = [_named(names, v) for v in p.get(edge.get("target")) or []]
        named = saves._name_of(rec, "")
        out.update(edge=True, ends=_ends(rec, edge),
                   name=named or f"{', '.join(src) or '?'} → {', '.join(tgt) or '?'}")
    else:
        out["name"] = saves._name_of(rec, rid)
    return out


def plan(root) -> dict:
    """What a save made now would hold, grouped as the Save dialog shows it: {dirty, since, steps (count), last
    (the newest save), collections: [{name, path, new, gone, entities, relations, sources, sourced, counted,
    added, changed, removed, items: [{id, name, type, change, sourced, edge?, ends?}]}], sources, review, rules,
    files: [{label, n, files: [path], records?: [[path, id]], change?}]}. Each row's `files` / `records` are what
    `save(hold=)` takes to leave it out."""
    root = Path(root)
    since = saves.last_save(root)
    top = store.head(root)[1]
    steps = saves.steps_since(root, since)
    out = {"dirty": False, "since": since, "steps": len(steps), "last": None,
           "collections": [], "sources": [], "review": [], "rules": [], "files": []}
    if since:
        s = store.snap(root, since)
        f = s.get("fields") or {}
        out["last"] = {"id": since, "message": s.get("message", ""), "description": f.get("description", ""),
                       "time": s.get("time", ""), "author": s.get("author", ""), "signed": bool(s.get("signature"))}
    if not top:
        return out
    fa = store.snap(root, since)["files"] if since else {}
    fb = store.current_files(root, keep_index=False)
    out["dirty"] = bool(steps) or fa != fb
    changes = read._diff_files(root, fa, fb)
    if not changes:
        return out
    names = _name_index(root, fa)
    names.update(_name_index(root, fb))
    rows: dict = {"review": {}, "rules": {}, "files": {}, "sources": {}}

    def row(group, label, rel, n=1, change=None):
        r = rows[group].setdefault(label, {"label": label, "n": 0, "files": []})
        r["n"] += n
        r["files"].append(rel)
        if change:
            r["change"] = change if len(r["files"]) == 1 else "modified"

    for c in changes:
        rel, group = c["path"], _group(c["path"])
        r = c.get("records")
        if PurePosixPath(rel).name == ".gitkeep":             # an empty folder's marker: saved, never worth a row
            continue
        if group == "collections" and r:
            now = read._records(store.get(root, fb[rel])) if rel in fb else {}
            was = read._records(store.get(root, fa[rel])) if rel in fa else {}
            items, srcs = [], set()
            for change in ("added", "changed", "removed"):
                for rid in r[change]:
                    rec = (was if change == "removed" else now).get(rid) or {}
                    items.append(_item(rec, rid, change, names))
                    if change != "removed":
                        srcs.update(str(x) for x in (rec.get("properties") or {}).get("sources") or [])
            counted = [i for i in items if i["change"] != "removed"]
            out["collections"].append({
                "name": read._collection_name(rel), "path": rel, "new": rel not in fa, "gone": rel not in fb,
                "entities": sum(1 for i in items if not i.get("edge")), "relations": sum(1 for i in items if i.get("edge")),
                "sources": len(srcs), "counted": len(counted), "sourced": sum(1 for i in counted if i["sourced"]),
                **{k: len(r[k]) for k in ("added", "changed", "removed")}, "items": items})
        elif group == "sources" and r:
            now = read._records(store.get(root, fb[rel])) if rel in fb else {}
            was = read._records(store.get(root, fa[rel])) if rel in fa else {}
            for change in ("added", "changed", "removed"):
                for rid in r[change]:
                    rec = (was if change == "removed" else now).get(rid)
                    out["sources"].append({"label": saves._name_of(rec, rid), "change": change, "files": [],
                                           "records": [[rel, rid]], "n": 1})
        elif group == "sources":
            row("sources", "Documents", rel)
        elif group == "review":
            d = c.get("decisions") or c.get("hs") or {}
            n = sum(len(v) for v in d.values())
            row("review", "Ids" if "hs" in c else "Answers", rel, n)
        elif rel.startswith(layout.REVIEW_DIR + "/"):           # the Review page's other files: dismissed suggestions
            row("review", "Dismissals" if "dismiss" in rel else PurePosixPath(rel).name, rel)
        elif group == "rules":
            row("rules", _rule_label(rel), rel, change=c["change"])
        else:
            row("files", _file_label(rel), rel)
    out["collections"].sort(key=lambda x: (not x["new"], -len(x["items"]), x["name"]))
    for g in ("review", "rules", "files"):
        out[g] = sorted(rows[g].values(), key=lambda x: (x["label"] != "Answers", x["label"].casefold()))
    out["sources"] += list(rows["sources"].values())
    return out


def held_open(root) -> bool:
    """True when the newest snapshot is a save that left changes out: they are still to save."""
    top = store.head(root)[1]
    if not top:
        return False
    s = store.snap(root, top)
    return saves.is_save(s) and bool((s.get("fields") or {}).get("held"))


def record_diff(root, rel: str, rid: str) -> dict:
    """One record as the last save had it and as it is now: {id, path, type, change, fields: [{field, label,
    before, after}], names: {id: name}} with only the fields that differ; `names` names the ids the values hold."""
    root = Path(root)
    if not store._safe(rel) or read._kind(rel) != "collection":
        raise store.HistoryError(f"{rel!r} is not a collection")
    before = read.records_at(root, saves.last_save(root), rel).get(rid)
    f = root / rel
    after = (read._records(f.read_bytes()) or {}).get(rid) if f.is_file() else None
    if before is None and after is None:
        raise store.HistoryError(f"no record {rid} in {rel}")
    pb, pa = (before or {}).get("properties") or {}, (after or {}).get("properties") or {}
    schema = str((after or before).get("schema") or "")
    props = _schema().resolve(schema)["props"] if schema in _schema().SCHEMA else {}
    fields = []
    if before and after and before.get("schema") != after.get("schema"):
        fields.append({"field": "schema", "label": "Type", "before": [_type_label(before.get("schema", ""))],
                       "after": [_type_label(after.get("schema", ""))]})
    order = list(pa) + [k for k in pb if k not in pa]
    for k in order:
        b, a = [str(v) for v in pb.get(k) or []], [str(v) for v in pa.get(k) or []]
        if b != a:
            fields.append({"field": k, "label": (props.get(k) or {}).get("label") or k, "before": b, "after": a})
    idx = _name_index(root, {**{rel: s for rel, s in (store.snap(root, saves.last_save(root))["files"].items()
                                                         if saves.last_save(root) else ())},
                             **{p: store.put(root, x.read_bytes()) for p, x in store.tracked(root).items() if read._kind(p) == "collection"}})
    vals = {v for x in fields for v in x["before"] + x["after"]}
    return {"id": rid, "path": rel, "type": _type_label(schema),
            "change": "added" if before is None else "removed" if after is None else "changed",
            "fields": fields, "names": {v: _named(idx, v) for v in vals if _named(idx, v) != v}}


@store._locked
def discard(root, rel: str | None = None, rid: str | None = None, files: list | None = None,
            who: str | None = None) -> dict:
    """Put one record (`rel` + `rid`) or whole files back as the last save had them, then take a step: the
    discarded version stays in the steps. -> {changed: [path], step}."""
    root = Path(root)
    since = saves.last_save(root)
    base = store.snap(root, since)["files"] if since else {}
    if rid is not None:
        if not rel or not store._safe(rel) or read._kind(rel) != "collection":
            raise store.HistoryError(f"{rel!r} is not a collection")
        f = root / rel
        recs, lines = collections_io.read(f)
        recs = list(recs or [])
        was = read.records_at(root, since, rel).get(rid)
        at = next((i for i, r in enumerate(recs) if isinstance(r, dict) and str(r.get("id")) == rid), None)
        if at is None and was is None:
            raise store.HistoryError(f"no change to {rid} in {rel}")
        if at is not None and was == recs[at]:
            raise store.HistoryError(f"{rid} is as the last save had it")
        if at is None:
            recs.append(was)
        elif was is None:
            del recs[at]
        else:
            recs[at] = was
        if not recs and rel not in base:
            f.unlink()
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(saves._records_bytes(recs, lines))
        changed = [rel]
        what = saves._name_of(was or (recs[at] if at is not None and at < len(recs) else None), rid)
    else:
        wanted = [str(p) for p in files or () if isinstance(p, str)]
        for p in wanted:
            if not store._safe(p):
                raise store.HistoryError(f"refusing path {p!r}")
        if not wanted:
            raise store.HistoryError("nothing to discard")
        changed = branches._write_files(root, base, wanted)
        what = ", ".join(PurePosixPath(p).name for p in wanted[:3]) + (" …" if len(wanted) > 3 else "")
    step = store.snapshot(root, f"discard {what}", who=who, auto=True) if changed else None
    return {"changed": changed, "step": step}


def _counts(root, fa: dict, fb: dict) -> dict:
    cols, other = [], 0
    for c in read._diff_files(root, fa, fb):
        r = c.get("records")
        if r and _group(c["path"]) == "collections":
            cols.append({"name": read._collection_name(c["path"]), **{k: len(r[k]) for k in ("added", "changed", "removed")}})
        else:
            other += 1
    return {"collections": cols, "files": other}


def restore_preview(root, ref: str) -> dict:
    """What restoring the working files to `ref` would change, per collection: {id, message, collections:
    [{name, added, changed, removed}], files (other files changed)}."""
    sid = store.resolve(root, ref)
    s = store.snap(root, sid)
    return {"id": sid, "message": s.get("message", ""), **_counts(root, store.current_files(root, keep_index=False), s["files"])}


@store._locked
def restore_to(root, ref: str, who: str | None = None) -> dict:
    """The working files back to save `ref`, as a new snapshot on top; the state before is a step first, so
    nothing is lost. -> {changed, snapshot}."""
    sid = store.resolve(root, ref)
    store.snapshot(root, "before restore", who=who, auto=True)
    msg = store.snap(root, sid).get("message", "") or sid[:12]
    changed, new = branches.restore(root, sid, message=f"Restored to “{msg}”", who=who)
    return {"changed": changed, "snapshot": new}


@store._locked
def amend(root, message: str, description: str | None = None, *, sign: dict | None = None,
          who: str | None = None) -> dict:
    """Rewrite the newest save's message (and description): the one rewrite the Save dialog offers. The steps
    after it are written again on top, unchanged but for their ids. A signed save is signed again with `sign`
    (refused without it). Refused when a tag or another branch holds it. -> {id, old}."""
    root = Path(root)
    message = (message or "").strip()
    if not message:
        raise store.HistoryError("a save needs a message")
    target = saves.last_save(root)
    if not target:
        raise store.HistoryError("there is no save yet")
    branch, top = store.head(root)
    if not branch:
        raise store.HistoryError("this works on a branch; switch to one first")
    rest, cur = [], top
    while cur != target:
        s = store.snap(root, cur)
        if len(s["parents"]) > 1:
            raise store.HistoryError(f"{cur[:12]} is a merge; history with merges is not rewritten")
        rest.append(cur)
        cur = s["parents"][0]
    rest.reverse()
    rewrite._guard(root, branch, {target, *rest})
    body = {k: v for k, v in store.snap(root, target).items() if k not in ("id", "signature")}
    fields = dict(body.get("fields") or {})
    fields["message"] = message
    if description is not None:
        fields["description"] = description.strip()
    body.update(message=message, fields=fields)
    if who:
        body["author"] = fields["author"] = who
    if store.snap(root, target).get("signature"):
        if not sign:
            raise store.HistoryError("this save is signed and signing is not set up on this machine")
        body["signature"] = saves.sign_bytes(saves.canonical(body), sign)
    new = store._write_snap(root, body)
    rewrite._finish(root, branch, [new] + rewrite._replay(root, new, rest), [target, *rest])
    return {"id": new, "old": target}


def recent(root, limit: int = 12) -> list[dict]:
    """The newest saves for the Save dialog's History: {id, message, description, time, author, verified,
    tags, steps (count), newest}."""
    held: dict = {}
    for t, sid in store.tags(root).items():
        held.setdefault(sid, []).append(t)
    rows = [s for s in saves.saves(root, limit) if not s.get("unsaved")]
    return [{"id": s["id"], "message": s.get("message", ""), "description": (s.get("fields") or {}).get("description", ""),
             "time": s.get("time", ""), "author": s.get("author", ""), "verified": s.get("verified", "unsigned"),
             "tags": held.get(s["id"], []), "steps": len(s["steps"]), "newest": i == 0} for i, s in enumerate(rows)]
