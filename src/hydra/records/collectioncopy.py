"""collectioncopy.py: one collection of an archive copied into another archive (Apollo: a collection dragged onto an
archive). The source archive is only read; the target takes one history step.

    copy(src, name, dst, confirm=False, who=None) -> dict      a preview (writes nothing) unless `confirm`

What the target gets:

- the collection, under its own name or the first free `<name>-2`, `<name>-3`...; its hydra.yaml entry's title, views
  and wiki settings (a view's `focus` is left out: it names an H of the source's universe). Its id prefix is the
  target's (pinned with the first write, as for any new collection). Collection groups stay in the source.
- its records under ids minted for the target (`mint`); a value naming a copied record follows it to its new id.
- a record of another collection of the source that a copied record points at (an Employment's `employee` in
  People) is copied with it ("brought"), so no link is left pointing at nothing.
- identity: a Thing is pinned `upstream: <source uid>:H-<body>`, its H in the source's universe, beside the pins it
  had (a bare `H-...` pin, the source universe's own, gains the source uid as its label). A labelled pin of another
  universe is skipped by the target's universe (identity.assign) and read by the archive build as an identifier, so
  two copies of one entity are one. Relationships carry no `upstream` (FtM: Thing only); theirs follows their ends.
- a record the target holds already by H is not copied ("linked"): the target record is pinned to the source
  record's H, or the source record to the target record's, or both carry one pin. A copied value naming it names the
  target record. A relationship whose ends are all linked and whose details (universe/pages.DETAIL_PROPS) match one
  the target holds is linked too, so copying a collection twice adds nothing the second time.
- the sources the copied records cite (`sources`, `_meta.cites`, citations.jsonl): the entry, its file and the
  file's sidecars (`<file>.structure.json`), and the note an agent left on it; kept under the new collection. A source
  the target keeps already (one file is one document id, mint.document_id) is not copied again.
- the copied records' citations, under their new ids.

Not carried (each keyed by the source universe's Hs or the source's ids): review verdicts, articles, rarity, the
enrich ledger, H-table rows. Refusals raise collectionops.OpError.
"""
from __future__ import annotations

import json
from pathlib import Path

from hydra.api import mint
from hydra.api.sources import SOURCE_FILES, load_records, source_entries
from hydra.archive import collections_io, layout, manifest, resources, writelock
from hydra.archive.history import store as history
from hydra.build import run as build
from hydra.records.collectionops import OpError, prefix_of
from hydra.schema import keys as hkeys
from hydra.schema import loader as schema
from hydra.sources import citations
from hydra.universe import build as ubuild, hid, layer
from hydra.universe.pages import DETAIL_PROPS

KEPT_ENTRY = ("title", "views", "wiki")          # the hydra.yaml entry keys a copy takes (never `prefix`)


# ---- reading --------------------------------------------------------------------------------------------------------

def _labels(root) -> tuple[str | None, set[str]]:
    """(the universe uid, every name the universe answers to in a pin); (None, set()) when there is no universe."""
    if not layer.is_universe(root):
        return None, set()
    doc = layer.read_manifest(root)
    uid = doc.get("uid")
    return uid, {str(x) for x in (doc.get("title"), uid, *(doc.get("labels") or [])) if x}


def _pin_bodies(rec: dict) -> set[str]:
    out = set()
    for v in (rec.get("properties") or {}).get("upstream") or []:
        k = hid.pin_key(v)
        if k:
            out.add(k[2:])
    return out


def _records(root) -> dict[str, list[tuple[str, dict]]]:
    """{local id: [(collection, record)]} of every collection of `root`."""
    out: dict[str, list] = {}
    for n in collections_io.names(root):
        for r in collections_io.read(collections_io.path(root, n))[0] or []:
            if isinstance(r, dict) and r.get("id"):
                out.setdefault(str(r["id"]), []).append((n, r))
    return out


def _entity_props(name: str) -> set[str]:
    if name not in schema.SCHEMA:
        return set()
    return {p for p, d in schema.resolve(name)["props"].items() if (d or {}).get("type") == "entity" and p != "sources"}


def _is_thing(name: str) -> bool:
    return name in schema.SCHEMA and schema.is_a(name, "Thing")


def _local(v: str, prefixes: set[str]) -> str:
    """A value as a local id: `draft:per-x` -> `per-x` when `draft` is one of the archive's prefixes."""
    p, sep, rest = str(v).partition(":")
    return rest if sep and p in prefixes else str(v)


def _free_name(dst, name: str) -> str:
    have = set(collections_io.names(dst)) | set(manifest.read(dst).get("collections") or {})
    out, i = name, 2
    while out in have:
        out, i = f"{name}-{i}", i + 1
    return out


def _entry(root, name: str) -> dict:
    colls = manifest.read(root).get("collections")
    e = colls.get(name) if isinstance(colls, dict) else None
    out = {k: e[k] for k in KEPT_ENTRY if isinstance(e, dict) and e.get(k) not in (None, {}, "")}
    if isinstance(out.get("views"), dict):
        out["views"] = {v: _no_focus(spec) for v, spec in out["views"].items()}
    return out


def _no_focus(spec):
    if isinstance(spec, dict):
        return {k: v for k, v in spec.items() if k != "focus"} or True
    if isinstance(spec, list):
        return [_no_focus(s) for s in spec]
    return spec


def _source_ids(rec: dict) -> set[str]:
    """The document ids a record cites in its own fields (a page `doc-x~p4` is its document's)."""
    vals = [*((rec.get("properties") or {}).get("sources") or []), *((rec.get("_meta") or {}).get("cites") or [])]
    return {str(v).split("~p", 1)[0] for v in vals if str(v).strip()}


# ---- the plan -------------------------------------------------------------------------------------------------------

def _plan(src: Path, name: str, dst: Path) -> dict:
    schema.load(root=src)
    recs, _ = collections_io.read(collections_io.path(src, name))
    if recs is None:
        have = ", ".join(collections_io.names(src)) or "none"
        raise OpError("no such collection", f"'{name}' is not a collection of the source archive (they are: {have})",
                      "drag a collection of that archive")
    recs = [r for r in recs if isinstance(r, dict) and r.get("id")]
    src_all, dst_all = _records(src), _records(dst)
    src_names = collections_io.names(src)
    src_prefix = {n: prefix_of(src, n) for n in src_names}
    src_prefixes = set(src_prefix.values())
    src_uid, src_labels = _labels(src)
    dst_uid, dst_labels = _labels(dst)
    src_h = layer.h_of_records(src) if src_uid else {}
    dst_h = layer.h_of_records(dst) if dst_uid else {}
    dst_names = collections_io.names(dst)
    dst_prefix = {n: prefix_of(dst, n) for n in dst_names}

    # the target's records by H: their own (target universe) and the ones they are pinned to
    by_body: dict[str, str] = {}
    for rid, held in dst_all.items():
        for coll, r in held:
            full = f"{dst_prefix[coll]}:{rid}"
            for b in ({dst_h[full]} if full in dst_h else set()) | _pin_bodies(r):
                by_body.setdefault(b, full)

    # the records to copy: the collection's, and the ones of other collections they point at
    order: list[tuple[str, dict]] = [(name, r) for r in recs]
    picked = {r["id"] for r in recs}
    linked: dict[str, str] = {}                       # source local id -> target full id

    def holder(v: str):
        """(collection, record) of the source record a value names: its own collection's, else the one holder."""
        hits = src_all.get(_local(v, src_prefixes)) or []
        return hits[0] if len(hits) == 1 else None

    i = 0
    while i < len(order):
        coll, r = order[i]
        i += 1
        full = f"{src_prefix[coll]}:{r['id']}"
        keys = ({src_h[full]} if full in src_h else set()) | _pin_bodies(r)
        hit = next((by_body[b] for b in sorted(keys) if b in by_body), None)
        if hit:
            linked[r["id"]] = hit
            continue
        for p in _entity_props(r.get("schema") or ""):
            for v in (r.get("properties") or {}).get(p) or []:
                got = holder(v)
                if got and got[1]["id"] not in picked:
                    picked.add(got[1]["id"])
                    order.append(got)
    copying = [(c, r) for c, r in order if r["id"] not in linked]

    # a relationship whose ends are all linked and whose details match one the target holds is linked too
    def ends(r: dict, resolve) -> tuple:
        props = r.get("properties") or {}
        ent = _entity_props(r.get("schema") or "")
        return (r.get("schema"), tuple(sorted((p, tuple(sorted(resolve(v) for v in props.get(p) or []))) for p in ent if props.get(p))),
                tuple(sorted((p, tuple(sorted(props.get(p) or []))) for p in DETAIL_PROPS if props.get(p))))

    def dst_ref(coll: str):
        def go(v: str) -> str:
            if ":" in v and v.split(":", 1)[0] in set(dst_prefix.values()):
                return v
            hits = dst_all.get(v) or []
            own = [c for c, _ in hits if c == coll]
            c = own[0] if own else hits[0][0] if len(hits) == 1 else None
            return f"{dst_prefix[c]}:{v}" if c else v
        return go

    dst_links = {ends(r, dst_ref(c)) for held in dst_all.values() for c, r in held if not _is_thing(r.get("schema") or "")}
    same_links = set()                                 # relationships the target holds already, between linked ends
    for coll, r in copying:
        if _is_thing(r.get("schema") or ""):
            continue
        props = r.get("properties") or {}
        ent = [v for p in _entity_props(r.get("schema") or "") for v in props.get(p) or []]
        if ent and all(_local(v, src_prefixes) in linked for v in ent) and \
                ends(r, lambda v: linked[_local(v, src_prefixes)]) in dst_links:
            same_links.add(r["id"])
    copying = [(c, r) for c, r in copying if r["id"] not in same_links]

    # new ids, then every value that names a copied or a linked record follows it
    taken = set(dst_all) | {str(r.get("id")) for r in source_entries(dst)}
    new_id: dict[str, str] = {}
    for _, r in copying:
        try:
            nid = mint.mint_id(r.get("schema") or "", taken)
        except mint.MintError:                         # a type of the archive's own has no id code: its id, made free
            nid, k = str(r["id"]), 2
            while nid in taken:
                nid, k = f"{r['id']}-{k}", k + 1
        taken.add(nid)
        new_id[r["id"]] = nid

    # sources: what the copied records cite, kept in the target unless it keeps that document already
    s_entries = {str(e["id"]): e for e in source_entries(src)}
    d_entries = {str(e["id"]): e for e in source_entries(dst)}
    d_hash = {h: str(e["id"]) for e in d_entries.values() for h in (e.get("properties") or {}).get("contentHash") or ()}
    cites = citations.load(src)
    copied_full = {f"{src_prefix[c]}:{r['id']}": r["id"] for c, r in copying}
    wanted: set[str] = set()
    for _, r in copying:
        wanted |= _source_ids(r)
    rows = []
    for (rec, s), detail in cites.items():
        if rec in copied_full:
            sid = _local(s, src_prefixes | {prefix_of(src, layout.SOURCE_COLLECTION + e["collection"]) for e in s_entries.values()})
            wanted.add(sid.split("~p", 1)[0])
            rows.append((copied_full[rec], sid, detail))
    reuse: dict[str, str] = {}                         # source document id -> the target's id for it
    new_sources: list[dict] = []
    for sid in sorted(wanted):
        e = s_entries.get(sid)
        if e is None:
            continue                                   # a Document record of a collection, not a kept source: copied as a record
        h = ((e.get("properties") or {}).get("contentHash") or [None])[0]
        if sid in d_entries:
            reuse[sid] = sid
        elif h and h in d_hash:
            reuse[sid] = d_hash[h]
        else:
            new_sources.append(e)
    return {"name": name, "recs": recs, "copying": copying, "linked": linked, "same_links": same_links, "new_id": new_id,
            "src_prefix": src_prefix, "src_prefixes": src_prefixes, "src_uid": src_uid, "src_labels": src_labels,
            "src_h": src_h, "reuse": reuse, "new_sources": new_sources, "cites": rows, "entry": _entry(src, name)}


def _rewrite(p: dict, coll: str, r: dict) -> dict:
    """A copied record as the target keeps it: its new id, values following copied and linked records, its H pinned."""
    loc = lambda v: _local(v, p["src_prefixes"])
    ent = _entity_props(r.get("schema") or "")
    props = {}
    for k, vals in (r.get("properties") or {}).items():
        if k in ent:
            vals = [p["new_id"].get(loc(v)) or p["linked"].get(loc(v)) or v for v in vals]
        elif k == "sources":
            vals = [p["reuse"].get(str(v).split("~p", 1)[0], str(v).split("~p", 1)[0]) + (
                "~p" + str(v).split("~p", 1)[1] if "~p" in str(v) else "") for v in vals]
        props[k] = list(vals)
    if _is_thing(r.get("schema") or "") and p["src_uid"]:
        pins = []
        for v in props.get("upstream") or []:
            if not hkeys.parse(v):
                try:
                    label, body = hid.split_pin(v)
                except ValueError:
                    label, body = None, None
                if body and (label is None or label in p["src_labels"]):
                    v = f"{p['src_uid']}:H-{body}"
            pins.append(v)
        own = p["src_h"].get(f"{p['src_prefix'][coll]}:{r['id']}")
        if own:
            pins.append(f"{p['src_uid']}:H-{own}")
        if pins:
            props["upstream"] = list(dict.fromkeys(pins))
    out = {"id": p["new_id"][r["id"]], "schema": r["schema"], "properties": props}
    if r.get("_meta"):
        meta = dict(r["_meta"])
        if meta.get("cites"):
            meta["cites"] = [p["reuse"].get(str(c), str(c)) for c in meta["cites"]]
        out["_meta"] = meta
    return out


def _source_files(src: Path, e: dict) -> list[Path]:
    """A kept source's file and the files beside it that belong to it (`<file>.structure.json`)."""
    folder = src / SOURCE_FILES / e["collection"]
    out = []
    for fn in (e.get("properties") or {}).get("fileName") or ():
        out += [f for f in sorted(folder.glob("*")) if f.is_file() and (f.name == fn or f.name.startswith(fn + "."))]
    return out


def _counts(p: dict, target: str) -> dict:
    brought = sum(1 for c, _ in p["copying"] if c != p["name"])
    return {"collection": p["name"], "to": target, "title": p["entry"].get("title"),
            "records": len(p["copying"]), "brought": brought, "linked": len(p["linked"]) + len(p["same_links"]),
            "sources": len(p["new_sources"]), "sources_kept": len(p["reuse"]), "citations": len(p["cites"])}


# ---- the copy -------------------------------------------------------------------------------------------------------

def copy(src, name: str, dst, confirm: bool = False, who: str | None = None) -> dict:
    src, dst = Path(src), Path(dst)
    for root, role in ((src, "source"), (dst, "target")):
        if not resources.is_archive(root):
            raise OpError("not an archive", f"the {role} {root} has no {layout.MANIFEST}", "pick an archive")
    if src.resolve() == dst.resolve():
        raise OpError("same archive", "the collection is already in this archive", "drop it on another archive")
    fmt = manifest.read(dst).get("format")
    if isinstance(fmt, int) and fmt < layout.FORMAT_VERSION:
        raise OpError("old archive format", f"the target is format {fmt}, and this hydra writes format "
                      f"{layout.FORMAT_VERSION}", "run `hydra-ctl upgrade` on it first")
    p = _plan(src, name, dst)
    target = _free_name(dst, name)
    out = {"op": "collection_copy", "from": str(src), "into": str(dst), **_counts(p, target)}
    if not confirm:
        return {**out, "changed": False, "next": "confirm with the person, then call again with confirm=true"}
    if not p["copying"]:
        return {**out, "changed": False, "next": "nothing to copy: the target holds every record already"}
    try:
        with writelock.hold(dst, holder=f"collection copy {name}"):
            snap = _write(src, dst, p, target, who)
    except writelock.Busy as e:
        raise OpError("busy", e.payload.get("why") or str(e), e.payload.get("do") or "try again in a moment") from None
    return {**out, "changed": True, "snapshot": snap, "undo": f"history_restore {snap[:12]}~1" if snap else None}


def _write(src: Path, dst: Path, p: dict, target: str, who: str | None) -> str | None:
    tprefix = prefix_of(dst, target)
    sprefix = prefix_of(dst, layout.SOURCE_COLLECTION + target)
    records = [_rewrite(p, c, r) for c, r in p["copying"]]
    folder = dst / SOURCE_FILES / target
    files: list[tuple[Path, Path]] = []
    entries = []
    taken: set[str] = set()
    for e in p["new_sources"]:
        doc = {k: v for k, v in e.items() if k != "collection"}
        props = {k: list(v) for k, v in (doc.get("properties") or {}).items()}
        h = ((props.get("contentHash") or [""])[0] or "")[:8]
        for f in _source_files(src, e):
            fn = (props.get("fileName") or [f.name])[0]
            name = f.name if fn not in taken else f"{h}-{f.name}"
            files.append((f, folder / name))
        names = []
        for fn in props.get("fileName") or ():
            names.append(fn if fn not in taken else f"{h}-{fn}")
            taken.add(names[-1])
        if names:
            props["fileName"] = names
        entries.append({**doc, "properties": props})
    notes = [(src / layout.NOTES_DIR / f"{e['id']}.md", dst / layout.NOTES_DIR / f"{e['id']}.md") for e in p["new_sources"]]
    notes = [(a, b) for a, b in notes if a.is_file() and not b.exists()]
    rows = []
    for old, sid, detail in p["cites"]:
        doc, _, page = sid.partition("~p")
        s_full = f"{sprefix}:{doc}" if doc not in p["reuse"] else _kept_full(dst, p["reuse"][doc])
        rows.append({"record": f"{tprefix}:{p['new_id'][old]}", "source": s_full + (f"~p{page}" if page else ""),
                     **{k: v for k, v in detail.items() if v}})

    coll_file = collections_io.path(dst, target)
    entry_file = dst / layout.SOURCE_ENTRIES / f"{target}.json"
    cite_file = dst / citations.PATH
    keep: dict[Path, bytes | None] = {}
    for f in (manifest.path(dst), coll_file, entry_file, cite_file, *(b for _, b in files), *(b for _, b in notes)):
        keep.setdefault(f, f.read_bytes() if f.is_file() else None)

    try:
        collections_io.write(coll_file, records, False)            # pins the new collection's prefix
        if p["entry"]:
            manifest.set_collection(dst, target, **p["entry"])
        if entries:
            entry_file.parent.mkdir(parents=True, exist_ok=True)
            entry_file.write_text(json.dumps([*load_records(entry_file), *entries], indent=1, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
        for a, b in [*files, *notes]:
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(a.read_bytes())
        if rows:
            cite_file.parent.mkdir(parents=True, exist_ok=True)
            with cite_file.open("a", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))
        _rebuild(dst)
        if rows:
            _, bad = citations.check(dst, [{"record": r["record"], "source": r["source"].split("~p", 1)[0]} for r in rows])
            if bad:
                raise OpError("citations do not resolve", bad[0], "nothing was changed; check the target with `check`")
    except BaseException as e:
        for f, data in keep.items():
            if data is None:
                f.unlink(missing_ok=True)
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
        try:
            _rebuild(dst)
        except Exception:
            pass
        if isinstance(e, (OpError, KeyboardInterrupt)):
            raise
        raise OpError("failed", f"{e}", "nothing was changed; check the target with `check`") from None
    n = len(records)
    return history.auto(dst, f"collection copy {p['name']} from {manifest.read(src).get('name') or src.name} "
                             f"as {target}: {n} record{'s' if n != 1 else ''}", who=who)


def _kept_full(dst: Path, sid: str) -> str:
    """The prefixed id the target's build gives a source it keeps already."""
    for e in source_entries(dst):
        if str(e["id"]) == sid:
            return f"{prefix_of(dst, layout.SOURCE_COLLECTION + e['collection'])}:{sid}"
    return sid


def _rebuild(root: Path) -> None:
    cap: dict = {}
    try:
        build.build_archive(root, capture=cap)
    except build.NothingToBuild:
        return
    if layer.is_universe(root):
        ubuild.build(root, capture=cap)
