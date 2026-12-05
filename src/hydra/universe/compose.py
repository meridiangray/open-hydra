"""compose.py — the universe build: members + H-table in, `universe/.parsed/` out.

The composition. It does not compile a member archive itself: the caller hands it `compile_(root) -> capture`
(`universe.build` passes the archive build's), so this module stays below `hydra.build.run`.

    members (read only, compiled by the archive build) ─┐
    universe/canon.jsonl  (read only)                   ├─► .parsed/canon.jsonl   every H, with its flags
    universe/review, collections                        ┘   .parsed/report.json   members, counts, warnings
                                                            .parsed/pages.jsonl   one page per live H  (pages=True)
                                                            .parsed/search.json   title, aliases, schema
                                                            .parsed/media/        the images pages show
                                                            .parsed/geo/          where each entity is (hydra.geo)

`hydra-ctl build` runs the identity half for a universe of one (`self` alone),
reusing the archive it has just compiled, so every build of such an archive
gives its entities Hs. `hydra-ctl universe build` runs it all, every member.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from hydra import media as media_mod
from hydra.build import freshness, gencache
from hydra.sources import citations
from hydra.schema import keys, loader as schema
from hydra.archive import layout, upstream, writelock
from hydra.geo import located
from hydra.records import scope as scope_mod
from hydra.universe import identity, layer, pages as pages_mod, redirects, table


def build(root, *, capture: dict | None = None, pages: bool = True, now: str | None = None, keep_geo: bool = False,
          progress=None, compile_=None, fill=None) -> dict:
    """`compile_(root) -> capture` compiles a member archive in memory (`layer.load_members` calls it for every member
    but `self` when `capture` is not given); `fill` replaces `_fill`, the writer of the new folder's files.
    `progress(done, total)`, when given, is called as the pages are built. `keep_geo`: leave the located places as the last build wrote them (a change that cannot move a place, such as a
    portrait, skips recomputing them) when there are some.

    The build writes `universe/.parsed/`, so it holds the archive's write lock (re-entrant: a caller that holds it, such
    as an amend that rebuilds, goes straight on; any other waits up to `writelock.WAIT` and gets `writelock.Busy`, a
    structured "try again", rather than pages made from inputs a writer is changing). The fingerprint of what the pages
    read is taken under the lock, before anything is read (F1, F4)."""
    root = Path(root)
    with writelock.hold(root):
        _clear_leftovers(root)
        inputs = freshness.content_digest(pages_inputs(root)) if pages else None
        return _build(root, capture, pages, now, keep_geo, progress, inputs, compile_, fill)


def _build(root: Path, capture, pages: bool, now, keep_geo: bool, progress, inputs: str | None, compile_, fill) -> dict:
    doc = layer.read_manifest(root)
    uid = str(doc["uid"])
    members = layer.load_members(root, doc, capture, compile_)
    rows = table.load(root)
    labels = {str(x) for x in (doc.get("title"), uid, *(doc.get("labels") or [])) if x}
    I = identity.assign(uid, members, rows, labels, keys.load(root))
    pins = {}                                     # a caption pinned on a merged H names the H that holds it now; its own wins
    for b, t in sorted(layer.universe_pins(root).items(), key=lambda kv: bool((I.hs.get(kv[0]) or {}).get("redirect"))):
        pins.setdefault(redirects.chain(b, I.hs, rows), t)
    ucolls = layer.collections(root)
    in_scope = None
    if pages:
        pgs, media, titles, schema_of = pages_mod.build_pages(root, I, pins, ucolls, progress)
        proposed = sorted({tuple(sorted((p["body"], b))) for p in pgs for b in p["also"]})
        in_scope = mark_scope(root, pgs)
    else:
        pgs, media = None, []
        titles, schema_of = pages_mod.titles_of(I, pins)
        proposed = None
    canon_out = identity.canon_rows(I, titles, schema_of)
    report = {
        "title": doc.get("title") or root.name, "uid": uid,
        "built": now or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pages_built": pages,
        "members": {m.name: {"kind": m.kind, "source": str(m.source) if m.kind != layer.SELF else ".",
                             "problem": m.problem,
                             "entities": sum(1 for er in I.ents if er.startswith(m.name + "/"))} for m in members},
        "counts": {"hs": len(I.hs), "pages": len(pgs) if pgs is not None else None,
                   "by_state": dict(Counter(h["state"] for h in I.hs.values())),
                   "by_flag": dict(Counter(f for h in I.hs.values() for f in h["flags"])),
                   "proposed": len(proposed) if proposed is not None else None,
                   "in_scope": in_scope},
        "proposed": [list(p) for p in proposed] if proposed is not None else None,
        "blocked": I.blocked, "warnings": I.warnings, "collections": ucolls,
    }
    if inputs is not None:
        report["pages_inputs"] = inputs                  # what the pages were made from: `pages_current` compares it
    prev_geo = _geo_summary(root) if keep_geo else None
    kept = prev_geo is not None
    geo = {}
    place = None
    if pgs is not None and not kept:                     # the places are made inside the new folder, before the swap
        place = lambda out: geo.update(located.write(root, I, pgs, out=out))
    _write(root, canon_out, pgs, report, media, keep=layout.GEO_PARSED if kept else None, fill=fill, geo=place)
    if pgs is not None:
        if kept:                                         # the places stay; the names in them follow the pages (a rename)
            located.retitle(root, {p["body"]: p["title"] for p in pgs})
        report["geo"] = prev_geo if kept else geo
    gencache.advance(root)                               # the live wiki's kept values of the last pages go together (P2)
    return report


def _build_stamp(root: Path, canon_text: str, pages_text: str | None, report: dict) -> dict:
    """G13 on the pages build: its own id (a hash of what it writes), the archive build it read (build.yaml's id) and
    the code that made it."""
    h = hashlib.blake2b(digest_size=10)
    for text in (canon_text, pages_text or "", json.dumps(report, sort_keys=True, default=str, ensure_ascii=False)):
        h.update(text.encode("utf-8") + b"|")
    try:
        got = re.search(r"^build_id: *'?([0-9a-f]+)'?", (root / layout.BUILD_YAML).read_text(encoding="utf-8"), re.M)
    except OSError:
        got = None
    return {"build_id": h.hexdigest(), "archive_build": got.group(1) if got else "", **freshness.stamp()}


def _geo_summary(root: Path) -> dict | None:
    """What `located.write` last returned, read back from its files; None when it has written none."""
    d = root / layout.GEO_PARSED
    try:
        rows = sum(1 for line in (d / "located.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
        return {"located": rows, "findings": len(json.loads((d / "findings.json").read_text(encoding="utf-8")))}
    except (OSError, ValueError):
        return None


def mark_scope(root, pgs: list[dict]) -> int:
    """Each page's `scope`: {"in": True, "why": ...} or {"in": False} (context), by scope.yaml.
    -> how many are in scope (all of them when the rules name no seeds)."""
    schema.ensure()
    ends = {s: (d["edge"]["source"], d["edge"]["target"]) for s, d in schema.SCHEMA.items() if d.get("edge")}
    why = scope_mod.compute(pgs, scope_mod.load(root), ends)
    for p in pgs:
        p["scope"] = {"in": True} if why is None else \
            ({"in": True, "why": why[p["body"]]} if p["body"] in why else {"in": False})
    return sum(1 for p in pgs if p["scope"]["in"])


def _write(root: Path, canon_out, pgs, report, media, keep: str | None = None, fill=None, geo=None) -> None:
    """Write `.parsed/` as a sibling folder and swap it in, so a reader never meets it emptied (M5). What this build
    does not remake (everything, for a canon-only build; the `keep` folder otherwise) is copied from the old one.
    `geo(folder)` writes the places into the new `geo/` before the swap. When it or the swap fails the old folder stays."""
    final = root / layout.UNIVERSE_PARSED
    new = final.with_name(f"{final.name}.new-{os.getpid()}")
    shutil.rmtree(new, ignore_errors=True)
    try:
        if final.is_dir():
            if pgs is None:
                shutil.copytree(final, new)
            elif keep and (root / keep).is_dir():
                shutil.copytree(root / keep, new / (root / keep).relative_to(final))
        new.mkdir(parents=True, exist_ok=True)
        (fill or _fill)(new, root, canon_out, pgs, report, media)
        if geo:
            geo(new / (root / layout.GEO_PARSED).relative_to(final))
        _swap(new, final)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise


def _swap(new: Path, final: Path) -> None:
    """`new` takes the place of `final`: the old folder is renamed aside, `new` renamed into place, the old removed.
    Renaming over an existing folder fails on Windows, and a file there may be held a moment by a reader, so the
    first rename is retried. If `new` cannot be put in place, the old folder is put back and the error raised."""
    old = final.with_name(f"{final.name}.old-{os.getpid()}")
    shutil.rmtree(old, ignore_errors=True)
    moved = False
    if final.exists():
        for attempt in range(20):
            try:
                os.rename(final, old)
                moved = True
                break
            except OSError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
    try:
        os.rename(new, final)
    except OSError:
        if moved:
            os.rename(old, final)
        raise
    shutil.rmtree(old, ignore_errors=True)


def _fill(out: Path, root: Path, canon_out, pgs, report, media) -> None:
    dump = lambda rows: "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    canon_text, pages_text = dump(canon_out), (dump(pgs) if pgs is not None else None)
    report.update(_build_stamp(root, canon_text, pages_text, report))
    (out / "canon.jsonl").write_text(canon_text, encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    if pgs is None:
        return
    (out / "pages.jsonl").write_text(pages_text, encoding="utf-8")
    search = [{"b": p["body"], "t": p["title"], "q": p["qualifier"], "a": p["aliases"], "s": p["schema"],
               **({"k": [f"{k['ns']}:{k['key']}" for k in p["keys"]]} if p.get("keys") else {}),
               **({"x": 1} if not (p.get("scope") or {}).get("in", True) else {})} for p in pgs]
    (out / "search.json").write_text(json.dumps(search, ensure_ascii=False), encoding="utf-8")
    store = media_mod.FolderStore(out / Path(layout.UNIVERSE_MEDIA).relative_to(layout.UNIVERSE_PARSED))
    for src, rel in media:
        if store.head(rel) is None:
            store.put(src)


def _member_wikis(root: Path) -> list:
    """Each linked member's wiki.yaml — a dir's file, or the pack itself for a packed member —
    their config feeds the wiki merge, so a change there must rebuild these pages."""
    out = []
    try:
        members = (layer.read_manifest(root) or {}).get("members") or {}
    except Exception:
        return out
    for name, spec in members.items():
        try:
            src = Path(layer.member_source(root, name, spec or {}))
        except Exception:
            continue
        out.append(src if src.suffix == ".hydra" else src / "wiki.yaml")
    return out


def _leftover_pid(name: str) -> int | None:
    """The pid in a `.parsed.new-<pid>` / `.parsed.old-<pid>` folder name, else None."""
    stem = Path(layout.UNIVERSE_PARSED).name
    for kind in ("new", "old"):
        head = f"{stem}.{kind}-"
        if name.startswith(head) and name[len(head):].isdigit():
            return int(name[len(head):])
    return None


def _clear_leftovers(root: Path) -> list[str]:
    """Remove the swap folders a killed pages build left (F7): `.parsed.new-<pid>` and `.parsed.old-<pid>` whose process
    is gone. A live process's folder (this one's included) is never touched. Run under the write lock, so no other
    build of this archive is mid-swap; the liveness check is the guard for one that does not take it. -> what it removed."""
    folder = (root / layout.UNIVERSE_PARSED).parent
    gone = []
    try:
        names = os.listdir(folder)
    except OSError:
        return gone
    for name in names:
        pid = _leftover_pid(name)
        if pid is None or pid == os.getpid() or writelock.alive(pid) or not (folder / name).is_dir():
            continue
        shutil.rmtree(folder / name, ignore_errors=True)
        gone.append(name)
    return gone


def pages_inputs(root) -> dict:
    """{name: path} of every file the pages build reads, to fingerprint (F1, F4): the archive build's parsed outputs,
    the H-table and its decisions, the manifest, the wikis, the citations, the universe's own collections and review
    files, the schema, the resources and the rules, and each linked member's wiki and compiled outputs."""
    root = Path(root)
    out: dict = {}

    def add(p, name=None):
        p = Path(p)
        if p.is_file():
            out[name or p.relative_to(root).as_posix()] = p

    for rel in (layout.CANON, layout.UNIVERSE_MANIFEST, layout.BUILD_YAML, layout.VERDICTS, "wiki.yaml",
                layout.UNIVERSE_WIKI, citations.PATH):
        add(root / rel)
    for rel, deep in ((layout.UNIVERSE_DIR + "/review", False), (layout.UNIVERSE_COLLECTIONS, False),
                      (layout.PARSED_DIR, True),                     # what the archive build compiled
                      (layout.SCHEMA_DIR, True),                     # the schema shapes the infobox and the edges
                      (layout.RESOURCES_DIR, True),                  # icons and images the pages inline
                      (layout.RULES_DIR, True),                      # scope.yaml, keys.yaml... shape the pages
                      *((f"{layout.UPSTREAM_DIR}/{ns}", False) for ns in upstream.PLACES)):    # where the places are
        for f in _files_in(root / rel, deep):
            out[f.relative_to(root).as_posix()] = f
    for name in [n for n in out if n.startswith(layout.WIKIDATA_LAYER + "/")]:
        del out[name]                                                # the Wikidata layer steers what writes stamp, not the pages
    def named(p) -> str:                                            # relative to the archive, so a copy of it has the same name
        try:
            return "member:" + Path(os.path.relpath(p, root)).as_posix()
        except ValueError:                                           # another drive: its full path
            return f"member:{p}"

    for w in _member_wikis(root):
        add(w, named(w))
        if w.name == "wiki.yaml":                                    # a member that is a folder: its compiled outputs too
            for f in _files_in(w.parent / layout.PARSED_DIR, False):
                out[named(f)] = f
    return out


def _files_in(folder: Path, deep: bool) -> list[Path]:
    """The files in `folder` (and its subfolders when `deep`), typed from the directory entries: no stat per file,
    which on a Windows drive under WSL costs ~2 ms each."""
    out, todo = [], [folder]
    while todo:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if e.is_file():
                        out.append(Path(e.path))
                    elif deep and e.is_dir():
                        todo.append(e.path)
        except OSError:                                              # a folder that is not there: nothing in it
            continue
    return out


def pages_current(root) -> bool:
    """Are the pages on disk made from exactly the inputs there are now? The build kept a fingerprint of the bytes of
    everything it read, taken before it read them (`report.json` `pages_inputs`); the pages are current only while that
    still matches, so an edit that kept its size and time, or one made while the pages were building, is seen (F1, F4).
    The older test stays as well: no input may be newer than the pages."""
    root = Path(root)
    p = root / layout.UNIVERSE_PARSED / "pages.jsonl"
    if not p.is_file():
        return False
    try:
        report = json.loads((root / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    kept = report.get("pages_inputs") if isinstance(report, dict) else None
    if not kept or not report.get("pages_built"):
        return False
    inputs = pages_inputs(root)
    t = p.stat().st_mtime_ns
    stats = freshness.stat_all(inputs)                               # one stat per input, in parallel
    if not all(st.st_mtime_ns < t for st in stats.values() if st):   # integer ns, strictly older: an edit in the same tick counts as newer
        return False
    return freshness.content_digest(inputs, stats) == kept
