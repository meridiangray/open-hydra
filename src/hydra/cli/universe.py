"""universe: canonical ids (Hs) across this archive and its members.

    hydra-ctl universe [<dir>] init [--title T]           add universe/ (a new uid; the archive as `self`)
    hydra-ctl universe [<dir>] status                     members, Hs by state and flag, warnings
    hydra-ctl universe [<dir>] embed SOURCE --as NAME     snapshot another archive into universe/members/
    hydra-ctl universe [<dir>] link PATH --as NAME        a member outside the file, pinned to its hash
    hydra-ctl universe [<dir>] refresh NAME [SOURCE]      re-pin a linked member, or embed a snapshot again
    hydra-ctl universe [<dir>] remove NAME                take a member out (its Hs are kept, orphaned)
    hydra-ctl universe [<dir>] build [--no-pages]         every member + the H-table -> universe/.parsed/
    hydra-ctl universe [<dir>] review                     the name pairs left to decide
    hydra-ctl universe [<dir>] merge A B [--by WHO --source WHAT]     decide: one entity; what is kept under the
                                                          merged H moves to the one that stays (rekey)
    hydra-ctl universe [<dir>] reject A B [...]           decide: never one entity
    hydra-ctl universe [<dir>] split H REF [REF ...] [--move STORES|all]
                                                          decide: those records are another entity (--move: what is
                                                          kept under H that goes with them; by default it stays)
    hydra-ctl universe [<dir>] rekey OLD NEW [--store S ...] [--confirm]
                                                          move what is kept under OLD (articles, enrichments, choices,
                                                          hidden values: records/entities.STORES) to NEW; a preview
                                                          without --confirm, else one history step
    hydra-ctl universe [<dir>] rekey redirected|H [--confirm]
                                                          the same for every merged H (into H only), as merge does
    hydra-ctl universe [<dir>] publish H [H ...] | --all  something outside points at them now
    hydra-ctl universe [<dir>] caption H [TEXT]           a universe caption pin (no TEXT: removed)
    hydra-ctl universe [<dir>] show H                     one H as the last build sees it
    hydra-ctl universe [<dir>] backdrop [--init]          the reference files the universe is drawn against:
                                                          themes, archetypes, icons, geometry (--init: make the folders)

An H is `H-<state><flags>-<12 characters>`: state c computed (nothing promised:
a build derived it), p published, d decided; flags 8 redirected, 4 stale
(a decision's records changed), 2 conflict (its records disagree on a date or
gender), 1 orphaned (no record left). Compare Hs by the 12 characters: state
and flags change, the identity does not. A, B and H take an H, its 12
characters, or a record (`case:a1`, or `member/record` for another member).

`hydra-ctl build` gives Hs to a universe whose only member is the archive
itself; with other members, `universe build` reads them all. Only merge,
reject, split, publish and caption write universe/canon.jsonl or the
universe's pins; a build never does. Members are never written."""
from __future__ import annotations

import argparse
import json

from hydra.archive import resources
from hydra.archive.history import store as history
from hydra.cli import style
from hydra.records import entities
from hydra.universe import build as ubuild, backdrop
from hydra.universe import layer, members, review

SUBS = {"init", "status", "embed", "link", "refresh", "remove", "build", "review", "merge", "reject", "split",
        "publish", "caption", "show", "backdrop", "rekey"}


def _ap() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="hydra-ctl universe", description="Canonical ids across members.")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init"); s.add_argument("--title", default="")
    sub.add_parser("status")
    for name in ("embed", "link"):
        s = sub.add_parser(name); s.add_argument("source"); s.add_argument("--as", dest="name", required=True)
    s = sub.add_parser("refresh"); s.add_argument("name"); s.add_argument("source", nargs="?")
    s = sub.add_parser("remove"); s.add_argument("name")
    s = sub.add_parser("build"); s.add_argument("--no-pages", action="store_true")
    sub.add_parser("review")
    for name in ("merge", "reject"):
        s = sub.add_parser(name); s.add_argument("a"); s.add_argument("b")
        s.add_argument("--by", default=""); s.add_argument("--source", default="")
    s = sub.add_parser("split"); s.add_argument("h"); s.add_argument("records", nargs="+")
    s.add_argument("--move", default="", help="stores to move to the new H (comma list of entities.STORES names, or all)")
    s = sub.add_parser("rekey"); s.add_argument("old"); s.add_argument("new", nargs="?")
    s.add_argument("--confirm", action="store_true"); s.add_argument("--store", action="append", default=[])
    s = sub.add_parser("publish"); s.add_argument("hs", nargs="*"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("caption"); s.add_argument("h"); s.add_argument("text", nargs="?")
    s = sub.add_parser("show"); s.add_argument("h")
    s = sub.add_parser("backdrop"); s.add_argument("--init", action="store_true")
    return ap


def _split_argv(argv):
    argv = list(argv or [])
    if argv and argv[0] not in SUBS and not argv[0].startswith("-") and resources.names_archive(argv[0]):
        return argv[0], argv[1:]
    return None, argv


def _say_build(r: dict, say) -> None:
    c = r["counts"]
    pages = f"{c['pages']} pages, " if c.get("pages") is not None else ""
    say(f"{style.verb('Built')} universe {style.name(r['title'])}: {pages}{style.plural(c['hs'], 'H')}  "
        f"states {c['by_state']}  flags {c['by_flag'] or 'none'}"
        + (f"  {c['proposed']} name pairs to review" if c.get("proposed") is not None else ""))
    for name, m in r["members"].items():
        say(f"  member {name:12} {m['kind']:5} {m['entities']:6} entities  {m['problem']}")
    for b in r["blocked"]:
        say(style.aside(f"  kept apart: {b['a']} / {b['b']} ({b['why']}), rejected earlier"))
    for w in r["warnings"]:
        style.warn(w)


def _say_moves(moved: list, say, preview: bool = False) -> None:
    if not moved:
        say(style.aside("  nothing is kept under the merged H to move"))
        return
    say(("Would move" if preview else f"{style.verb('Moved')}") + f" {style.plural(len(moved), 'kept item')}:")
    for m in moved:
        say(f"  {m.line()}")
    if preview:
        say(style.aside("Nothing changed. Run again with --confirm to move them as one history step."))


def main(argv: list[str] | None = None, say=print) -> int:
    where, rest = _split_argv(argv)
    a = _ap().parse_args(rest)
    js = a.format == "json"
    read_only = a.cmd in ("status", "review", "show") or (a.cmd == "backdrop" and not a.init)
    root = resources.archive(where, read_only=read_only)

    if a.cmd == "init":
        say(f"{style.verb('Added')} a universe layer: {style.path(layer.init(root, a.title))}")
        return 0
    if a.cmd == "backdrop":
        if a.init:
            say(f"{style.verb('Made')} {style.path(backdrop.init(root))}")
        r = backdrop.report(root)
        if js:
            say(json.dumps(r, indent=1, ensure_ascii=False))
            return 0
        say(f"{style.path(r['path'])}" + ("" if r["exists"] else "  (none yet: --init makes it)"))
        for name, d in r["datasets"].items():
            say(f"  dataset {name}: " + ", ".join(f"{k} {v}" for k, v in (d or {}).items()))
        for kind, files in r["files"].items():
            if files:
                say(f"  {kind}: {', '.join(files)}")
        return 0
    layer.read_manifest(root)                       # every other command needs the layer
    if a.cmd == "status":
        r = entities.built(root).report
        if not r:
            raise SystemExit(f"hydra: no universe build yet; build it first: hydra-ctl universe build {root}")
        if js:
            say(json.dumps(r, indent=1, ensure_ascii=False))
        else:
            _say_build(r, say)
    elif a.cmd == "embed":
        say(f"{style.verb('Embedded')} {a.name}: {style.path(members.embed(root, a.source, a.name))}")
    elif a.cmd == "link":
        spec = members.link(root, a.source, a.name)
        say(f"{style.verb('Linked')} {a.name}: {spec['path']} " + style.aside(f"(sha256 {spec['sha256'][:12]})"))
    elif a.cmd == "refresh":
        say(f"{a.name}: {members.refresh(root, a.name, a.source)}")
    elif a.cmd == "remove":
        members.remove(root, a.name)
        say(f"{style.verb('Removed')} member {a.name}; its Hs are kept, without records")
    elif a.cmd == "build":
        r = ubuild.build(root, pages=not a.no_pages)
        say(json.dumps(r, indent=1, ensure_ascii=False)) if js else _say_build(r, say)
    elif a.cmd == "review":
        cat = entities.catalog(root)                # the pages current first: only a pages build proposes pairs
        built, pairs = cat.canon, cat.report.get("proposed")
        if pairs is None:
            raise SystemExit("hydra: the last universe build made no pages; run `universe build`")
        if js:
            say(json.dumps([[built[x], built[y]] for x, y in pairs], indent=1, ensure_ascii=False))
            return 0
        for x, y in pairs:
            say(f"{built[x]['h']}  {built[x]['title']}  ({built[x]['schema']})")
            say(f"{built[y]['h']}  {built[y]['title']}  ({built[y]['schema']})\n")
        say(f"{style.plural(len(pairs), 'pair')} share a name. Decide each: "
            "universe merge A B, or universe reject A B")
    elif a.cmd == "merge":
        with history.hold(root, f"universe merge {a.a} {a.b}", who=a.by or None):
            keep = review.merge(root, a.a, a.b, by=a.by, source=a.source)
            moved = entities.rekey_redirected(root, confirm=True, into=keep, by=a.by or "merge")
        say(f"{style.verb('Decided')} one entity: H-{keep}; the next universe build shows it")
        _say_moves(moved, say)
    elif a.cmd == "reject":
        x, y = review.reject(root, a.a, a.b, by=a.by, source=a.source)
        say(f"{style.verb('Decided')} two entities: H-{x} / H-{y}; the next universe build shows it")
    elif a.cmd == "split":
        stores = None if a.move in ("", "all") else [x.strip() for x in a.move.split(",") if x.strip()]
        with history.hold(root, f"universe split {a.h}"):
            old, new = review.split(root, a.h, a.records)
            moved = entities.rekey(root, old, new, confirm=bool(a.move), stores=stores, by="split")
        say(f"{style.verb('Split')} H-{old}: {', '.join(a.records)} are now H-{new}; the next build shows it")
        if a.move:
            _say_moves(moved, say)
        elif moved:
            say(style.aside(f"  kept on H-{old} ({len(moved)}); --move <stores> or `universe rekey H-{old} H-{new}` "
                            "moves them:"))
            for m in moved:
                say(style.aside(f"    {m.line()}"))
    elif a.cmd == "rekey":
        try:
            moved = (entities.rekey(root, a.old, a.new, confirm=a.confirm, stores=a.store or None) if a.new else
                     entities.rekey_redirected(root, confirm=a.confirm, into=None if a.old == "redirected" else a.old))
        except ValueError as e:
            raise SystemExit(f"hydra: {e}") from None
        if js:
            say(json.dumps([m.as_dict() for m in moved], indent=1, ensure_ascii=False))
            return 0
        _say_moves(moved, say, preview=not a.confirm)
    elif a.cmd == "publish":
        last = entities.built(root)
        bodies = [r["body"] for r in last.rows] if a.all else [review.resolve(last.canon, h) for h in a.hs]
        n = review.publish(root, bodies)
        say(f"{style.verb('Published')} {style.plural(n, 'H')} (their bodies are kept from now on)")
    elif a.cmd == "caption":
        body = review.caption(root, a.h, a.text)
        say(f"{style.verb('Pinned' if a.text else 'Unpinned')} the caption of H-{body}")
    elif a.cmd == "show":
        cat = entities.catalog(root)
        body = review.resolve(cat.canon, a.h)
        say(json.dumps(cat.pages.get(body) or cat.canon[body], indent=1, ensure_ascii=False))
    return 0
