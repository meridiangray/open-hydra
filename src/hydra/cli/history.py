"""history: snapshots and branches of the archive's authored files.

    hydra-ctl history [<dir>] status
    hydra-ctl history [<dir>] snapshot -m MESSAGE
    hydra-ctl history [<dir>] log [REF] [-n N]
    hydra-ctl history [<dir>] save -m MESSAGE [--description D] [--sign]   a named change; the steps since the last save fold under it
    hydra-ctl history [<dir>] pending               the steps and entities since the last save
    hydra-ctl history [<dir>] export --git DIR      the saves as git commits (needs git)
    hydra-ctl history [<dir>] diff [A] [B]          A default HEAD, B default the working files
    hydra-ctl history [<dir>] branch [NAME [--at REF] | --delete NAME]
    hydra-ctl history [<dir>] switch BRANCH | -c NEW
    hydra-ctl history [<dir>] restore REF [PATH ...]
    hydra-ctl history [<dir>] merge REF [--ours | --theirs]
    hydra-ctl history [<dir>] fetch OTHER_DIR BRANCH  copy a branch (its snapshots and files) in from an archive sharing this history
    hydra-ctl history [<dir>] compare A [B]         build both, compare what they produce
    hydra-ctl history [<dir>] revert A B [A B ...] [--skip PATH] [--ours | --theirs] [--confirm]   take back what the steps A..B did
    hydra-ctl history [<dir>] tag NAME [REF] | -d NAME
    hydra-ctl history [<dir>] describe [REF]        what a snapshot did, in a reader's terms
    hydra-ctl history [<dir>] squash [SINCE] -m MESSAGE [--until REF] [--author NAME] [--confirm]
    hydra-ctl history [<dir>] relabel --author NAME [--replace OLD] [--confirm]
    hydra-ctl history [<dir>] gc

What is kept: hydra.yaml, collections/, .hydra/ (rules, review, schema, sources,
resources) and universe/; never what a build recomputes (.hydra/parsed/,
universe/.parsed/, the cache). It lives in .hydra/history/, so a `.hydra` file
carries it (`pack --no-history` leaves it out). Commands that write the archive
(save, import, answer, review, reset, stubs, hints, collections, universe
review and publish) take a snapshot after they write, marked `auto`; a
snapshot with nothing changed is not taken. REF is a branch, a tag, a snapshot
id or its first characters, HEAD or HEAD~N. Restore and merge add a snapshot
on top. `squash` is the one rewrite, asked for by name: the snapshots after
SINCE (default: all of the branch) become one change with MESSAGE, and the
squashed ones are deleted with their authors; it previews unless --confirm.
A snapshot's author is $HYDRA_AUTHOR, else hydra.yaml `author:`, else the
system user. `history: off` in hydra.yaml turns the automatic snapshots off."""
from __future__ import annotations

import argparse
import json

from hydra.archive.history import store as H, read, branches, saves, rewrite, fetch as history_fetch, merge as history_merge
from hydra.archive import resources
from hydra.cli import style


def _ap() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="hydra-ctl history", description="Snapshots and branches of the authored files.")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    s = sub.add_parser("snapshot"); s.add_argument("-m", "--message", required=True)
    s = sub.add_parser("log"); s.add_argument("ref", nargs="?"); s.add_argument("-n", type=int, default=30)
    s = sub.add_parser("save"); s.add_argument("-m", "--message", required=True); s.add_argument("--description", default="")
    s.add_argument("--sign", action="store_true", help="sign it with this machine's key (desktop.json `signing:`)")
    sub.add_parser("pending")
    s = sub.add_parser("export"); s.add_argument("--git", required=True, metavar="DIR")
    s = sub.add_parser("diff"); s.add_argument("a", nargs="?", default="HEAD"); s.add_argument("b", nargs="?")
    s = sub.add_parser("branch"); s.add_argument("name", nargs="?"); s.add_argument("--at")
    s.add_argument("--delete", metavar="NAME")
    s = sub.add_parser("switch"); s.add_argument("branch", nargs="?"); s.add_argument("-c", dest="create", metavar="NEW")
    s = sub.add_parser("restore"); s.add_argument("ref"); s.add_argument("paths", nargs="*")
    s = sub.add_parser("merge"); s.add_argument("ref")
    g = s.add_mutually_exclusive_group(); g.add_argument("--ours", action="store_true"); g.add_argument("--theirs", action="store_true")
    s = sub.add_parser("fetch"); s.add_argument("other"); s.add_argument("branch")
    s = sub.add_parser("compare"); s.add_argument("a"); s.add_argument("b", nargs="?")
    s = sub.add_parser("tag"); s.add_argument("name"); s.add_argument("ref", nargs="?"); s.add_argument("-d", "--delete", action="store_true")
    s = sub.add_parser("revert"); s.add_argument("refs", nargs="+", help="pairs: START END [START END ...]")
    s.add_argument("--skip", action="append", default=[]); s.add_argument("--confirm", action="store_true")
    g = s.add_mutually_exclusive_group(); g.add_argument("--ours", action="store_true"); g.add_argument("--theirs", action="store_true")
    s = sub.add_parser("describe"); s.add_argument("ref", nargs="?", default="HEAD")
    s = sub.add_parser("squash"); s.add_argument("since", nargs="?"); s.add_argument("-m", "--message", required=True)
    s.add_argument("--until"); s.add_argument("--author"); s.add_argument("--confirm", action="store_true")
    s = sub.add_parser("relabel"); s.add_argument("--author", required=True); s.add_argument("--replace")
    s.add_argument("--confirm", action="store_true")
    sub.add_parser("gc")
    return ap


def _split(argv):
    """The archive may come first: `history <dir> log`."""
    argv = list(argv or [])
    if argv and resources.names_archive(argv[0]) and argv[0] not in _SUBS:
        return argv[0], argv[1:]
    return None, argv


_SUBS = {"status", "snapshot", "log", "diff", "branch", "switch", "restore", "merge", "fetch", "compare", "tag", "gc",
         "describe", "squash", "relabel", "save", "pending", "export", "revert"}


def _count(d: dict, what: str) -> str:
    return ", ".join(f"{len(v)} {k}" for k, v in d.items() if v) + f" {what}" if any(d.values()) else ""


def main(argv: list[str] | None = None, say=print) -> int:
    where, rest = _split(argv)
    a = _ap().parse_args(rest)
    root = resources.archive(where)
    js = a.format == "json"
    out = lambda obj: say(json.dumps(obj, indent=1, ensure_ascii=False))

    if a.cmd == "status":
        s = H.status(root)
        if js:
            return out(s) or 0
        say(f"on {style.name(s['branch'] or 'no branch (detached)')}, at "
            f"{s['head'][:12] if s['head'] else 'no snapshot yet'}")
        for kind in ("added", "removed", "modified"):
            for p in s[kind]:
                say(f"  {kind:9} {p}")
        if not (s["added"] or s["removed"] or s["modified"]):
            say(style.aside("  no changes since the last snapshot"))
    elif a.cmd == "snapshot":
        sid = H.snapshot(root, a.message)
        say(f"{style.verb('Snapshot')} {sid[:12]}" if sid else "nothing changed since the last snapshot")
    elif a.cmd == "save":
        sid = saves.save(root, a.message, a.description, sign=True if a.sign else None)
        say(f"{style.verb('Saved')} {sid[:12]}" + (style.aside(" (signed)") if a.sign else ""))
    elif a.cmd == "pending":
        res = saves.since_last_save(root)
        if js:
            return out(res) or 0
        say(f"{style.plural(len(res['steps']), 'step')} since the last save" + (f": {res['summary']}" if res["summary"] else ""))
        for e in res["entities"]:
            say(f"  {e['change']:8} {e['collection']}: {e['name']}")
        for sid in res["sources"]:
            say(f"  source   {sid}")
    elif a.cmd == "export":
        n = saves.export_git(root, a.git)
        say(f"{style.verb('Exported')} {style.plural(n, 'save')} to {a.git}")
    elif a.cmd == "log":
        rows = H.log(root, a.ref, a.n)
        if js:
            return out([{**{k: v for k, v in r.items() if k != "files"}, **({"verified": saves.verify(r)} if saves.is_save(r) else {})}
                        for r in rows]) or 0
        for r in rows:
            mark = style.aside(" (auto)") if r.get("auto") else ""
            if saves.is_save(r):
                mark = style.aside(f" (save, {saves.verify(r)})")
            merge = style.aside(f" merge of {', '.join(p[:8] for p in r['parents'])}") if len(r["parents"]) > 1 else ""
            say(f"{style.accent(r['id'][:12])} {r['time']} {r['author']}: {r['message']}{mark}{merge}")
        if not rows:
            say("no snapshots yet")
    elif a.cmd == "diff":
        rows = read.diff(root, a.a, a.b)
        if js:
            return out(rows) or 0
        for r in rows:
            detail = next((_count(r[k], k.rstrip("s") if k != "hs" else "H") for k in ("records", "decisions", "hs")
                           if k in r), "")
            say(f"  {r['change']:9} {r['path']}" + (style.aside(f"  {detail}") if detail else ""))
        if not rows:
            say("no difference")
    elif a.cmd == "branch":
        if a.delete:
            branches.delete_branch(root, a.delete)
            say(f"{style.verb('Deleted')} branch {a.delete}")
        elif a.name:
            sid = branches.create_branch(root, a.name, a.at)
            say(f"{style.verb('Branch')} {a.name} at {sid[:12]} " + style.aside(f"(switch to it: history switch {a.name})"))
        else:
            cur = H.head(root)[0]
            for name, sid in H.branches(root).items():
                say(f"{'*' if name == cur else ' '} {name:24} {sid[:12]}")
            for name, sid in H.tags(root).items():
                say(f"  {name:24} {sid[:12]} " + style.aside("tag"))
    elif a.cmd == "switch":
        if a.create:
            branches.switch(root, a.create, create=True)
            say(f"{style.verb('Switched')} to new branch {a.create}")
        elif a.branch:
            changed = branches.switch(root, a.branch)
            say(f"{style.verb('Switched')} to {a.branch}: {style.plural(len(changed), 'file')} changed"
                + (style.aside("; rebuild to see it") if changed else ""))
        else:
            raise SystemExit("hydra: history switch BRANCH, or -c NEW")
    elif a.cmd == "restore":
        changed, sid = branches.restore(root, a.ref, a.paths)
        say(f"{style.verb('Restored')} {style.plural(len(changed), 'file')} from {a.ref}"
            + (f"; snapshot {sid[:12]}; rebuild to see it" if sid else " (already equal)"))
    elif a.cmd == "merge":
        res = history_merge.merge(root, a.ref, prefer="ours" if a.ours else "theirs" if a.theirs else None)
        if js:
            return out(res) or (0 if res.get("merged") or res.get("reason") == "already contained" else 1)
        if res.get("merged"):
            say(f"{style.verb('Merged')} {a.ref}: {style.plural(len(res['changed']), 'file')} changed, "
                f"snapshot {res['snapshot'][:12]}; rebuild to see it")
            for p, keys in res["settled"].items():
                say(style.aside(f"  {p}: {len(keys)} clash(es) settled ({', '.join(map(str, keys[:5]))})"))
        elif res.get("reason") == "already contained":
            say(f"{a.ref} is already part of this branch")
        else:
            say(f"not merged: {res['reason']}")
            for p, what in res["conflicts"].items():
                say(f"  {p}: {', '.join(map(str, what[:8]))}")
            return 1
    elif a.cmd == "fetch":
        res = history_fetch.fetch(root, resources.archive(a.other), a.branch)
        if js:
            return out(res) or 0
        say(f"{style.verb('Fetched')} {a.branch} at {res['head'][:12]}: {style.plural(res['snapshots'], 'snapshot')}, "
            f"{style.plural(res['objects'], 'stored file')} copied" if res["moved"] else f"{a.branch} is already here at {res['head'][:12]}")
    elif a.cmd == "compare":
        res = read.compare(root, a.a, a.b)
        if js:
            return out(res) or 0
        e, m, q = res["entities"], res["merges"], res["open_questions"]
        say(f"entities {e['before']} -> {e['after']} ({len(e['added'])} new, {len(e['removed'])} gone, "
            f"{len(e['renamed'])} renamed); merges {len(m['new'])} new, {len(m['undone'])} undone; "
            f"open questions {q['before']} -> {q['after']}")
        for x in e["added"][:15]:
            say(f"  + {x}")
        for x in e["removed"][:15]:
            say(f"  - {x}")
        for x, y in e["renamed"][:10]:
            say(f"  ~ {x} -> {y}")
        for g in m["new"][:10]:
            say(f"  merged: {', '.join(g)}")
    elif a.cmd == "tag":
        if a.delete:
            say(f"{style.verb('Deleted')} tag {a.name} ({branches.delete_tag(root, a.name)[:12]})")
        else:
            sid = branches.tag(root, a.name, a.ref)
            say(f"{style.verb('Tagged')} {sid[:12]} {a.name}")
    elif a.cmd == "revert":
        if len(a.refs) % 2:
            raise SystemExit("hydra: history revert takes pairs: START END [START END ...]")
        res = history_merge.revert(root, list(zip(a.refs[0::2], a.refs[1::2])), skip=a.skip, confirm=a.confirm,
                                   prefer="ours" if a.ours else "theirs" if a.theirs else None)
        res.pop("file_map", None) if not js else None
        if js:
            return out(res) or (0 if not res.get("reason") else 1)
        for c in res["collections"]:
            say(f"  {c['name']}: {len(c['added'])} come back, {len(c['removed'])} go, {len(c['changed'])} go back to before")
        q, ci = res["questions"], res["citations"]
        if q:
            say(f"  questions: {len(q['added'])} come back, {len(q['removed'])} go, {len(q['changed'])} change")
        if ci:
            say(f"  citations: {len(ci['added'])} come back, {len(ci['removed'])} go")
        for rel, d in res["decisions"].items():
            say(f"  {rel}: {len(d['added'])} added, {len(d['removed'])} removed, {len(d['changed'])} changed")
        for f in res["other_files"]:
            say(f"  {f['path']}: {f['change']}")
        for rel, what in res["conflicts"].items():
            say(f"  conflict {rel}: {', '.join(what[:8])}")
        if res.get("reason"):
            say(f"not reverted: {res['reason']}")
            return 1
        if res["preview"]:
            say(style.aside("  preview only: add --confirm to revert"))
        else:
            say(f"{style.verb('Reverted')}: {style.plural(len(res['written']), 'file')} changed"
                + (f", snapshot {res['snapshot'][:12]}; rebuild to see it" if res["snapshot"] else " (nothing to take back)"))
    elif a.cmd == "describe":
        d = read.describe(root, H.resolve(root, a.ref))
        if js:
            return out(d) or 0
        say(f"{style.accent(d['sid'][:12])} {d['time']} {d['author']}" + (f": {d['message']}" if d["message"] else ""))
        say(f"  {d['headline']}")
    elif a.cmd == "squash":
        res = rewrite.squash(root, a.since, a.message, a.author, until=a.until, confirm=a.confirm)
        if js:
            return out(res) or 0
        say(f"{res['snapshots']} snapshots ({res['first']} to {res['last']}; by {', '.join(res['authors'])}) "
            f"{'became' if a.confirm else 'would become'} one: \"{res['message']}\" by {res['author']}")
        for c in res["changes"]["collections"]:
            say(style.aside(f"  {c['name']}: +{c['added']} ~{c['changed']} -{c['removed']}"))
        if a.confirm:
            say(f"{style.verb('Squashed')} into {res['squashed_into'][:12]}; {res['freed']['removed']} unused stored files removed")
        else:
            say(style.aside("  preview only: add --confirm to squash"))
    elif a.cmd == "relabel":
        res = rewrite.relabel(root, a.author, a.replace, confirm=a.confirm)
        if js:
            return out(res) or 0
        say(f"{res['relabelled']} of {res['snapshots']} snapshots {'were' if a.confirm else 'would be'} relabelled: "
            f"authors {', '.join(res['authors_now'])} -> {', '.join(res['authors_after'])}")
        if not a.confirm and res["relabelled"]:
            say(style.aside("  preview only: add --confirm to rewrite"))
    elif a.cmd == "gc":
        res = read.gc(root)
        say(f"{style.verb('Removed')} {style.plural(res['removed'], 'unused stored file')}; {res['kept']} kept")
    return 0
