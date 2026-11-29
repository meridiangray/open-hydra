"""collectionops.py: shaping an archive's collections without touching a record.

    create(root, name, title=None)         a new, empty collection (its prefix is pinned with it)
    rename(root, old, new)                 the file, `collections.<name>` in hydra.yaml, the groups and open tasks naming it
    merge(root, into, from_)               every record of `from_` goes to `into`; `from_` is gone
    move(root, ids, to)                    records from wherever they are to the collection `to`
    set_group(root, group, collections, title=None)    `collection_groups.<group>`; no collections removes it
    delete(root, name)                     an empty collection gone: its file, its hydra.yaml entry, its place in groups

Record ids and H bodies never change. A collection's id prefix is pinned in hydra.yaml (`collections.<name>.prefix`),
so a rename carries it to the new name; a merge or a move between collections of different prefixes would change the
ids and is refused. Before any record is stored somewhere new, the Hs of the records involved are published
(`review.publish_one`), so a computed H, which derives from the entry's first record, cannot move with them.

Every function previews (writes nothing) unless `confirm=True`; a confirmed one rebuilds, takes ONE history step
(`who` is the author) and restores every file it touched if the rebuild fails. Refusals raise `OpError`
(`.error`, `.why`, `.do`: the shape agents get). The result of each is a dict; `changed` says whether anything was written.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from hydra.agents import tasks, tasks as T
from hydra.build import gencache, run as build
from hydra.archive import collections_io, collmeta, layout, manifest, resources, archivespec, yamlcache
from hydra.archive.history import store as history
from hydra.schema.prefixes import resolve_prefixes
from hydra.records import entities
from hydra.records.recparse import parse_records
from hydra.universe import layer, review, build as ubuild

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
RESERVED = {"manifest", "sources"}


class OpError(ValueError):
    def __init__(self, error: str, why: str, do: str):
        super().__init__(f"{error}: {why}")
        self.error, self.why, self.do = error, why, do

    def as_dict(self) -> dict:
        return {"error": self.error, "why": self.why, "do": self.do}


# ---- reading ----------------------------------------------------------------------------

def _doc(root) -> dict:
    return manifest.read(root)


def _check_format(root) -> None:
    fmt = _doc(root).get("format")
    if isinstance(fmt, int) and fmt < layout.FORMAT_VERSION:
        raise OpError("old archive format", f"this archive is format {fmt}, and this hydra reads format "
                      f"{layout.FORMAT_VERSION}", "run `hydra-ctl upgrade` first")


def _need(root, name: str) -> list:
    recs, _ = collections_io.read(collections_io.path(root, name))
    if recs is None:
        have = ", ".join(collections_io.names(root)) or "none"
        raise OpError("no such collection", f"'{name}' is not a collection of this archive (they are: {have})",
                      "name one of them, or `collection_create` it")
    return recs


def _valid(name: str, role: str) -> str:
    name = str(name or "").strip()
    if not NAME.match(name) or name.lower() in RESERVED:
        raise OpError("bad collection name", f"{role} '{name}' must be letters, digits, - and _ (starting with a "
                      "letter or digit) and not 'manifest' or 'sources'", "choose another name")
    return name


def prefix_of(root, name: str) -> str:
    """The id prefix a collection's records get (pinned in hydra.yaml, else what it would be pinned to)."""
    return resolve_prefixes([name], manifest.prefix_conf(root), resources.archive_prefix(root))[name]


def _entry(root, name: str) -> dict:
    colls = _doc(root).get("collections")
    e = colls.get(name) if isinstance(colls, dict) else None
    return dict(e) if isinstance(e, dict) else {}


def _groups(root) -> dict:
    raw = _doc(root).get("collection_groups")
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}


def _full(root, name: str, rec: dict) -> str:
    return f"{prefix_of(root, name)}:{rec.get('id')}"


def _bodies(root, ids: set[str]) -> list[str]:
    """The H bodies of the records `ids` (as built: `<prefix>:<id>`), from the last universe build."""
    rows = entities.built(root).rows
    return sorted({r["body"] for r in rows if any(m.split("/", 1)[-1] in ids for m in r.get("members") or ())})


def _publish(root, ids: set[str], who: str) -> int:
    n = 0
    for b in _bodies(root, ids):
        before = review.table.load(root)
        review.publish_one(root, b, by=who)
        n += b not in before
    return n


def _set_groups(root, groups: dict) -> None:
    bad = archivespec.validate({**_doc(root), "collection_groups": groups}, "hydra") if groups else []
    if bad:
        raise OpError("bad group", bad[0].message, "fix the group and call again")
    (manifest.set_top(manifest.path(root), "collection_groups", groups) if groups
     else manifest.drop_top(manifest.path(root), "collection_groups"))


# ---- applying: one history step, undone on failure --------------------------------------

class _Files:
    """The bytes of every file an operation may change, to put back if it fails."""

    def __init__(self, root):
        self.root, self.saved = Path(root), {}

    def keep(self, *paths) -> None:
        for p in paths:
            p = Path(p)
            self.saved.setdefault(p, p.read_bytes() if p.is_file() else None)

    def restore(self) -> None:
        for p, data in self.saved.items():
            if data is None:
                p.unlink(missing_ok=True)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)


def _rebuild(root, keep_geo: bool = False) -> None:
    """`keep_geo`: a change that cannot move a place (a name, a scope line) leaves the located places as they are,
    which saves most of the universe build (T1, owner 2026-11-19: updates felt clunky)."""
    cap: dict = {}
    try:
        build.build_archive(root, capture=cap)
    except build.NothingToBuild:      # a new archive: an empty collection is fine, there is just nothing to build yet
        return
    if layer.is_universe(root):
        ubuild.build(root, capture=cap, keep_geo=keep_geo)


def _apply(root, message: str, files: list, work, who: str | None, keep_geo: bool = False) -> str | None:
    """Run `work()` (the writes), rebuild, one history step; any failure puts every file in `files` back."""
    keep = _Files(root)
    keep.keep(manifest.path(root), *files)
    try:
        work()
        _rebuild(root, keep_geo)
    except BaseException as e:
        keep.restore()
        try:
            _rebuild(root)
        except Exception:
            pass
        if isinstance(e, (OpError, KeyboardInterrupt)):
            raise
        raise OpError("failed", f"{e}", "nothing was changed; check the archive with `check`") from None
    return history.auto(root, message, who=who)


def _task_ids(root, name: str) -> list[str]:
    return [t["id"] for t in tasks.list_tasks(root, collection=name) if t["status"] != "done"]


def _result(op: str, confirm: bool, out: dict, snap=None) -> dict:
    out = {"op": op, **out, "changed": bool(confirm)}
    if confirm:
        out["snapshot"] = snap
        out["undo"] = f"history_restore {snap[:12]}~1" if snap else None
    else:
        out["next"] = "confirm with the person, then call again with confirm=true"
    return out


# ---- the operations ---------------------------------------------------------------------

def create(root, name: str, title: str | None = None, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    _check_format(root)
    name = _valid(name, "the name")
    if name in collections_io.names(root) or name in (_doc(root).get("collections") or {}):
        raise OpError("collection exists", f"'{name}' is already a collection", "choose another name, or use it")
    out = {"collection": name, "title": title or None, "prefix": prefix_of(root, name), "records": 0}
    if not confirm:
        return _result("collection_create", False, out)

    def work():
        collections_io.write(collections_io.path(root, name), [], False)
        if title:
            manifest.set_collection(root, name, title=str(title).strip())
    snap = _apply(root, f"collection create {name}", [collections_io.path(root, name)], work, who)
    return _result("collection_create", True, out, snap)


def rename(root, old: str, new: str, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    _check_format(root)
    recs = _need(root, old)
    new = _valid(new, "the new name")
    if new == old:
        raise OpError("same name", "the new name is the old one", "give a different name")
    if new in collections_io.names(root) or _entry(root, new):
        raise OpError("collection exists", f"'{new}' already exists", "use `collection_merge` to join two, or pick another name")
    entry = _entry(root, old)
    groups = {g: v for g, v in _groups(root).items() if old in (v.get("collections") or [])}
    tasks = _task_ids(root, old)
    prefix = prefix_of(root, old)
    out = {"from": old, "to": new, "records": len(recs), "prefix": prefix, "keeps": sorted(entry),
           "groups": sorted(groups), "tasks": tasks}
    if not confirm:
        return _result("collection_rename", False, out)
    ids = {_full(root, old, r) for r in recs}
    out["published"] = _publish(root, ids, who or "")
    src, dst = collections_io.path(root, old), collections_io.path(root, new)

    def work():
        manifest.pin_prefix(root, old)
        entry_now = _entry(root, old)
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.replace(dst)
        if entry_now:
            manifest.set_collection(root, new, **entry_now)
            manifest.set_collection(root, old, **{k: None for k in entry_now})
        if groups:
            allg = _groups(root)
            for g in groups:
                allg[g]["collections"] = [new if c == old else c for c in allg[g].get("collections") or []]
            _set_groups(root, allg)
        if tasks:
            for tid in tasks:
                p, t = T._read(root, tid)
                t["meta"]["collection"] = new
                T._write(p, t)
    task_files = [Path(root) / layout.TASKS_DIR / f"{t}.md" for t in tasks]
    snap = _apply(root, f"collection rename {old} -> {new}", [src, dst, *task_files], work, who)
    return _result("collection_rename", True, out, snap)


def merge(root, into: str, from_: str, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    _check_format(root)
    if into == from_:
        raise OpError("same collection", "`into` and `from` are one collection", "name two different collections")
    a, b = _need(root, into), _need(root, from_)
    pa, pb = prefix_of(root, into), prefix_of(root, from_)
    if pa != pb:
        raise OpError("different id prefixes", f"'{into}' ids start {pa}: and '{from_}' ids start {pb}:, so merging "
                      "would change record ids", "give both the same prefix first (hydra.yaml collections.<name>.prefix), "
                      "or `move_records` only the records you need")
    have = {r.get("id"): r for r in a}
    clash = sorted(str(r.get("id")) for r in b if r.get("id") in have and have[r.get("id")] != r)
    if clash:
        raise OpError("record ids clash", f"{', '.join(clash[:5])} exist in both collections with different content",
                      "resolve those records first (amend one, or remove the duplicate)")
    dup = sorted(str(r.get("id")) for r in b if r.get("id") in have)
    add = [r for r in b if r.get("id") not in have]
    lost = sorted(v for v in (_entry(root, from_).get("views") or {}))
    groups = {g: v for g, v in _groups(root).items() if from_ in (v.get("collections") or [])}
    out = {"into": into, "from": from_, "moves": len(add), "identical_duplicates": dup, "prefix": pa,
           "views_dropped": lost, "groups": sorted(groups), "tasks": _task_ids(root, from_)}
    if not confirm:
        return _result("collection_merge", False, out)
    out["published"] = _publish(root, {_full(root, from_, r) for r in b} | {_full(root, into, r) for r in a}, who or "")
    fa, fb = collections_io.path(root, into), collections_io.path(root, from_)
    _, lines = collections_io.read(fa)

    def work():
        collections_io.write(fa, [*a, *add], lines)
        fb.unlink()
        gone = _entry(root, from_)
        if gone:
            manifest.set_collection(root, from_, **{k: None for k in gone})
        if groups:
            allg = _groups(root)
            for g in groups:
                allg[g]["collections"] = list(dict.fromkeys(into if c == from_ else c for c in allg[g].get("collections") or []))
            _set_groups(root, allg)
        if out["tasks"]:
            for tid in out["tasks"]:
                p, t = T._read(root, tid)
                t["meta"]["collection"] = into
                T._write(p, t)
    task_files = [Path(root) / layout.TASKS_DIR / f"{t}.md" for t in out["tasks"]]
    snap = _apply(root, f"collection merge {from_} into {into}", [fa, fb, *task_files], work, who)
    return _result("collection_merge", True, out, snap)


def move(root, ids: list[str], to: str, confirm: bool = False, who: str | None = None) -> dict:
    root = Path(root)
    _check_format(root)
    ids = [ids] if isinstance(ids, str) else [str(i).strip() for i in ids or [] if str(i).strip()]
    if not ids:
        raise OpError("no records named", "`ids` is empty", "list the record ids to move")
    target = _need(root, to)
    pt = prefix_of(root, to)
    held = {r.get("id") for r in target}
    plan: dict[str, list] = {}                          # source collection -> records
    problems = []
    for rid in ids:
        hits = collections_io.find(root, rid)
        if not hits:
            problems.append({"id": rid, "why": "no record has this id"})
        elif len(hits) > 1:
            problems.append({"id": rid, "why": "several collections hold it: " + ", ".join(n for n, _ in hits)})
        else:
            name, rec = hits[0]
            if name == to:
                continue
            if prefix_of(root, name) != pt:
                problems.append({"id": rid, "why": f"'{name}' ids start {prefix_of(root, name)}: and '{to}' ids start "
                                                   f"{pt}:; moving would change the id"})
            elif rec.get("id") in held:
                problems.append({"id": rid, "why": f"'{to}' already holds a record with this id"})
            else:
                plan.setdefault(name, []).append(rec)
    if problems:
        raise OpError("cannot move", "; ".join(f"{p['id']}: {p['why']}" for p in problems[:6]),
                      "fix or leave out those records; nothing was moved")
    n = sum(len(v) for v in plan.values())
    out = {"to": to, "moves": n, "from": {k: [r["id"] for r in v] for k, v in plan.items()}, "prefix": pt}
    if not confirm or not n:
        return _result("move_records", False, out) if not confirm else {**_result("move_records", False, out),
                                                                       "next": "nothing to move: they are already there"}
    out["published"] = _publish(root, {f"{pt}:{r['id']}" for v in plan.values() for r in v}, who or "")
    tf = collections_io.path(root, to)
    _, tlines = collections_io.read(tf)
    srcs = {k: collections_io.path(root, k) for k in plan}

    def work():
        collections_io.write(tf, [*target, *[r for v in plan.values() for r in v]], tlines)
        for k, f in srcs.items():
            recs, lines = collections_io.read(f)
            gone = {r["id"] for r in plan[k]}
            collections_io.write(f, [r for r in recs if r.get("id") not in gone], lines)
    snap = _apply(root, f"move {n} record(s) to {to}", [tf, *srcs.values()], work, who)
    return _result("move_records", True, out, snap)


def set_group(root, group: str, collections: list[str], title: str | None = None, confirm: bool = False,
              who: str | None = None) -> dict:
    root = Path(root)
    group = _valid(group, "the group")
    names = [collections] if isinstance(collections, str) else [str(c).strip() for c in collections or []]
    have = set(collections_io.names(root))
    unknown = [c for c in names if c not in have]
    if unknown:
        raise OpError("no such collection", f"{', '.join(unknown)} {'is' if len(unknown) == 1 else 'are'} not a collection "
                      f"of this archive (they are: {', '.join(sorted(have))})", "name existing collections")
    allg = _groups(root)
    before = allg.get(group)
    if names:
        allg[group] = {"title": title or (before or {}).get("title") or group, **({"description": before["description"]} if (before or {}).get("description") else {}),
                       "collections": list(dict.fromkeys(names))}
    else:
        allg.pop(group, None)
    out = {"group": group, "collections": list(dict.fromkeys(names)), "title": allg.get(group, {}).get("title"),
           "was": before["collections"] if before else None, "removes": not names}
    if not confirm:
        return _result("set_collection_group", False, out)
    snap = _apply(root, f"collection group {group}", [], lambda: _set_groups(root, allg), who)
    return _result("set_collection_group", True, out, snap)


def set_group_description(root, group: str, text: str, step: bool = True) -> None:
    """`collection_groups.<group>.description` in hydra.yaml, a few lines shown on the Collections page under the group's title
    (a Complex Collection's own text, as `archiveconf.set_description` is the archive's). Line breaks stay; empty drops the key."""
    root = Path(root)
    allg = _groups(root)
    if group not in allg:
        raise OpError("no such group", f"'{group}' is not a collection group (they are: {', '.join(sorted(allg)) or 'none'})", "name an existing group")
    text = "\n".join(ln.rstrip() for ln in str(text or "").splitlines()).strip()
    if len(text) > 4000:
        raise OpError("too long", f"{len(text)} characters", "keep the description under 4000 characters")
    entry = {k: v for k, v in allg[group].items() if k != "description"}
    allg[group] = {**entry, **({"description": text} if text else {})}
    _set_groups(root, allg)
    if step:
        history.auto(root, f"Group {group} description")


def delete(root, name: str, confirm: bool = False, who: str | None = None) -> dict:
    """An empty collection made by mistake, removed (Archive Workflow G16). Refused while it holds a record, keeps a
    source, or an open task names it: those are never lost to a delete."""
    root = Path(root)
    _check_format(root)
    recs = _need(root, name)
    if recs:
        raise OpError("not empty", f"'{name}' holds {len(recs)} record(s)",
                      "move them (`move_records`) or remove them (`amend_records`) first; only an empty collection "
                      "is deleted")
    kept = root / layout.SOURCE_ENTRIES / f"{name}.json"
    if kept.is_file() and (collections_io.read(kept)[0] or []):
        raise OpError("keeps a source", f"'{name}' keeps a source entry ({kept.relative_to(root).as_posix()})",
                      "a kept source stays with its collection; leave the collection, or `drop_source` it first")
    tasks = _task_ids(root, name)
    if tasks:
        raise OpError("named by a task", f"open task(s) {', '.join(tasks)} work on '{name}'",
                      "close or release those tasks first")
    entry = _entry(root, name)
    groups = {g: v for g, v in _groups(root).items() if name in (v.get("collections") or [])}
    out = {"collection": name, "records": 0, "drops": sorted(entry), "groups": sorted(groups),
           "groups_removed": sorted(g for g, v in groups.items() if v.get("collections") == [name])}
    if not confirm:
        return _result("collection_delete", False, out)
    f = collections_io.path(root, name)

    def work():
        f.unlink()
        if entry:
            manifest.set_collection(root, name, **{k: None for k in entry})
        if groups:
            allg = _groups(root)
            for g in groups:
                left = [c for c in allg[g].get("collections") or [] if c != name]
                if left:
                    allg[g]["collections"] = left
                else:
                    allg.pop(g)
            _set_groups(root, allg)
    snap = _apply(root, f"collection delete {name}", [f], work, who, keep_geo=True)
    return _result("collection_delete", True, out, snap)


# ---- collection view settings (moved from wiki/viewcheck.py; viewcheck re-exports them) ------------------------

COLLECTION_VIEWS = collmeta.KNOWN_VIEWS


class ViewError(ValueError):
    pass


def _manifest(root: Path) -> dict:
    p = Path(root) / layout.MANIFEST
    if not p.is_file():
        return {}
    doc = yamlcache.parse_kept(p.read_text(encoding="utf-8"))      # once per distinct text; a copy each time
    return doc if isinstance(doc, dict) else {}


_COUNTS: dict = {}                                  # collection file -> ((size, time), records): Collections asks on every visit


def _count(f: Path, root=None) -> int:
    """len(parse_records(f)), parsed again only when the file changes: compared once per request under a live wiki of
    `root` (gencache), on every call otherwise."""
    return gencache.kept(root if root is not None else f.parent, f"viewcheck.count:{f}",
                         lambda: len(parse_records(f.read_text(encoding="utf-8"))),
                         authored=lambda: gencache.files_stamp([f]))


def collections_overview(root) -> list[dict]:
    """Each collection in the archive: prefix, prefix source, record count, wiki override flag, and views toggles."""
    root = Path(root)
    files, _ = resources.record_files(root)
    cols = {f.stem: f for f in files}
    meta = _manifest(root)
    cman = manifest.prefix_conf(root)
    prefixes = resolve_prefixes(cols, cman, resources.archive_prefix(root))
    chosen = {c for c, v in (cman.get("collections") or {}).items() if isinstance(v, dict) and v.get("prefix")}
    meta_colls = meta.get("collections") if isinstance(meta.get("collections"), dict) else {}
    all_names = sorted(set(cols) | set(meta_colls))
    out = []
    for name in all_names:
        spec = meta_colls.get(name) if isinstance(meta_colls.get(name), dict) else {}
        raw_views = spec.get("views") if isinstance(spec.get("views"), dict) else {}
        views = {v: collmeta.enabled(raw_views.get(v)) for v in COLLECTION_VIEWS}
        recs = _count(cols[name], root) if name in cols else 0
        src = ("archive" if prefixes.get(name) == resources.archive_prefix(root)
               else "manifest" if name in chosen else "name") if name in cols else None
        out.append({
            "collection": name,
            "prefix": prefixes.get(name),
            "prefix_source": src,
            "records": recs,
            "has_wiki_overrides": bool(spec.get("wiki")),
            "title": collmeta.collection_title(meta, name),
            "views": views,
            "view_specs": {v: collmeta.specs(raw_views.get(v)) for v in COLLECTION_VIEWS if views[v]},
            "enabled_views": [v for v in COLLECTION_VIEWS if views[v]],
        })
    return out


def _resolve_focus(root, views: dict) -> dict:
    """A spec's `focus` given as a record id or an exact title becomes the entity's H (several entities: refused)."""
    pages = list(entities.catalog(root).pages.values())
    if not pages:
        return views

    def one(f):
        if not isinstance(f, str) or f.startswith("H-"):
            return f
        hits = [p for p in pages if any(str(m).split("/", 1)[-1].split(":", 1)[-1] == f.split(":", 1)[-1]
                                        for m in p.get("members") or ())]
        if not hits:
            hits = [p for p in pages if (p.get("title") or "").casefold() == f.strip().casefold()]
        if len(hits) > 1:
            raise ViewError(f"focus {f!r} names {len(hits)} entities: " + ", ".join(
                f"{p.get('title')} ({p.get('schema')}, {p.get('h')})" for p in hits[:6]) + "; give the H")
        return hits[0]["h"] if hits and hits[0].get("h") else f

    out = {}
    for v, raw in views.items():
        if isinstance(raw, dict):
            raw = {**raw, **({"focus": one(raw["focus"])} if "focus" in raw else {})}
        elif isinstance(raw, list):
            raw = [{**x, **({"focus": one(x["focus"])} if "focus" in x else {})} if isinstance(x, dict) else x for x in raw]
        out[v] = raw
    return out


def set_collection_views(root, collection: str, views: dict | None = None, confirm: bool = False,
                         who: str | None = None, title: str | None = None) -> dict:
    """Preview (default) or write `collections.<collection>.views` and `.title` in hydra.yaml.
    Each view is true, false, a spec mapping or a list of specs (collmeta.SPEC_KEYS)."""
    root = Path(root)
    files, _ = resources.record_files(root)
    known_colls = {f.stem for f in files}
    meta = _manifest(root)
    meta_colls = meta.get("collections") if isinstance(meta.get("collections"), dict) else {}
    if collection not in known_colls and collection not in meta_colls:
        raise ViewError(f"no collection '{collection}'; have: {', '.join(sorted(known_colls)) or 'none'}")
    if title is not None and not (isinstance(title, str) and title.strip()):
        raise ViewError("title must be text (the collection's name as readers see it)")
    if views is None and title is None:
        raise ViewError(f"give a title, or views as a mapping of {{{', '.join(COLLECTION_VIEWS)}: true|false|spec}}")
    if views is not None and not isinstance(views, dict):
        raise ViewError(f"give views as a mapping of {{{', '.join(COLLECTION_VIEWS)}: true|false|spec}}")
    views = views or {}
    bad = [k for k in views if k not in COLLECTION_VIEWS]
    if bad:
        raise ViewError(f"unknown view(s): {', '.join(map(str, bad))}; valid: {', '.join(COLLECTION_VIEWS)}")
    views = _resolve_focus(root, views)
    col_entry = dict(meta_colls.get(collection) or {}) if isinstance(meta_colls.get(collection), dict) else {}
    now_raw = col_entry.get("views") if isinstance(col_entry.get("views"), dict) else {}
    now = {v: now_raw.get(v, False) for v in COLLECTION_VIEWS}
    after = dict(now)
    for k, val in views.items():
        after[k] = val
    found = collmeta.problems({k: after[k] for k in views}, collmeta.focus_checker(root))
    if found:
        raise ViewError("; ".join(found))
    on = collmeta.enabled_views(after)
    out = {"collection": collection, "title": title if title is not None else collmeta.collection_title(meta, collection),
           "now": now, "to": after, "enabled": on}
    if not confirm:
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    if views or "views" in col_entry:
        col_entry["views"] = after
    if title is not None:
        col_entry["title"] = title.strip()
    meta.setdefault("collections", {})[collection] = col_entry
    p = root / layout.MANIFEST
    p.write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    snap = history.auto(root, f"collection {collection}: {', '.join(on) or 'no views'}"
                              + (f"; title {title.strip()!r}" if title is not None else ""), who=who)
    return {**out, "written": p.relative_to(root).as_posix(), "snapshot": snap}
