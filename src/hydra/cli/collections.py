"""collections: each collection and its id prefix.

    hydra-ctl collections [<dir>]
    hydra-ctl collections prefix [<dir>] <collection> <prefix> [--rekey] [--no-build]

With no action: each collection, its prefix (the `<prefix>:` its ids are
namespaced with), whether that prefix is the archive's, chosen in
`hydra.yaml collections.<name>.prefix` or made from the collection's name, its records,
and how many of them carry their own `prefix:` (those keep it whatever the prefix).

`prefix` stores a new prefix in the manifest. Every id the old prefix made
changes with it, and so do the decisions filed under those ids. When there are
any, it refuses unless `--rekey`, which rewrites them: each decision's key is
recomputed from the row of the last build it was made on (that build is run
first), its value and basis kept. A decision with no row in the last build
cannot be traced and is left as it is. Rebuilds unless --no-build."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

from hydra.build import run as build
from hydra.archive import layout, manifest, resources, writelock
from hydra.cli import style
from hydra.review.verdicts import set_verdict
from hydra.records.ingest import RESERVED_SOURCES, parse_records, resolve_prefixes, source_of
from hydra.review import ids, missing, verdicts as vd
from hydra.universe import bridge, layer, table

USAGE = ("usage: hydra-ctl collections [<dir>]\n"
         "       hydra-ctl collections prefix [<dir>] <collection> <prefix> [--rekey] [--no-build]")


def collections(root) -> dict[str, Path]:
    return {f.stem: f for f in resources.record_files(root)[0]}


def _manifest(root) -> dict:
    return manifest.prefix_conf(root)


def _records(path: Path) -> list[dict]:
    return parse_records(path.read_text(encoding="utf-8"))


def show(root, say) -> int:
    """Each collection: its prefix, its records and how many carry their own
    prefix, and from the last build its claims, entities another collection
    also supplied, and citations. Where the prefixes are set (the archive's,
    the manifest, the collection's name) is one line when it is the same for all."""
    cols = collections(root)
    if not cols:
        say("no collections")
        return 0
    man = _manifest(root)
    prefixes = resolve_prefixes(cols, man, resources.archive_prefix(root))
    chosen = {c for c, v in (man.get("collections") or {}).items() if isinstance(v, dict) and v.get("prefix")}
    bp = Path(root) / layout.BUILD_YAML
    built = ((yaml.safe_load(bp.read_text(encoding="utf-8")) or {}).get("collections") or {}) if bp.is_file() else {}
    where = {c: "archive" if prefixes[c] == resources.archive_prefix(root) else "manifest" if c in chosen
             else "name" for c in cols}
    one = len(set(where.values())) == 1
    n = lambda x: f"{x:,}" if isinstance(x, int) else "-"
    rows = []
    for c, f in cols.items():
        recs = _records(f)
        b = built.get(c) or {}
        rows.append([c, prefixes[c]] + ([] if one else [where[c]])
                    + [n(len(recs)), n(sum(1 for r in recs if source_of(r.get("id")))),
                       n(b.get("claims")), n(b.get("in_others")), n(b.get("citations"))])
    head = ["collection", "prefix"] + ([] if one else ["set in"]) + ["records", "own prefix", "claims", "in others",
                                                                     "citations"]
    left = 3 if not one else 2                    # text columns; the rest are numbers
    w = [max(len(r[i]) for r in [head] + rows) for i in range(len(head))]
    line = lambda r: "  " + "   ".join(f"{x:<{w[i]}}" if i < left else f"{x:>{w[i]}}" for i, x in enumerate(r))
    if one:
        say(style.aside("  prefixes set in") + f"   {next(iter(where.values()))}")
        say("")
    say(style.aside(line(head)))
    for r in rows:
        say(line(r))
    return 0


def rekey_plan(root, ren) -> tuple[list[tuple], list[str]]:
    """-> (moves [(file, old key, new key, new value)], keys with no row to trace).
    `ren(id)` is the id under the new prefix (unchanged for any other id)."""
    rows = resources.review_rows(root)
    moves, untraced = [], []
    for f in vd.files(root):
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for k, v in (doc.items() if isinstance(doc, dict) else ()):
            if not isinstance(k, str):
                continue
            new, val = k, v
            if k.startswith((bridge.CAP_H, bridge.PLACE_H)):
                continue                            # keyed by H: no record id in it to rename
            if k.startswith(ids.CAP):
                new = ids.caption_key(ren(k[len(ids.CAP):]))
            elif k.startswith(vd.END):                 # end-<record id>: an open end's answer; its basis names a record
                new = vd.END + ren(k[len(vd.END):])
                b = v.get("basis") if isinstance(v, dict) else None
                if isinstance(b, str) and ":" in b:
                    kind, _, rid = b.partition(":")
                    if ren(rid) != rid:
                        val = {**v, "basis": f"{kind}:{ren(rid)}"}
            elif k.startswith(missing.KEY):           # dat-<record id>.<property>: a missing date's answer
                rid, dot, prop = k[len(missing.KEY):].rpartition(".")
                if dot:
                    new = f"{missing.KEY}{ren(rid)}.{prop}"
            elif k in rows:
                r = rows[k]
                if r["rel"] == "sameAs":
                    new = ids.merge_key(ren(r["a"]), ren(r["b"]))
                elif r["rel"] == "placedUnder":
                    new = ids.place_key(ren(r["sub"]), ren(r["sup"]))
                elif r["rel"] == "references":
                    new = ids.reference_key(ren(r["record"]), r["prop"], ren(r["value"]))
                    if isinstance(v, str):
                        val = ren(v)                   # a pin names a record id
            elif k.startswith((ids.MERGE, ids.PLACE, ids.REF)):
                untraced.append(k)
            if new != k or val != v:
                moves.append((f, k, new, val))
    return moves, untraced


def _rename_in_canon(root, mapping: dict) -> None:
    """The H-table names records as `self/<id>`: renamed ids follow, so every published
    or decided H keeps its records (its body never changes)."""
    if not layer.is_universe(root):
        return
    with writelock.hold(root):                       # load to save under the lock, so no other writer's row is lost (B358)
        rows = table.load(root)
        ren = lambda ref: f"{layer.SELF}/{mapping[ref[5:]]}" if ref.startswith(layer.SELF + "/") and ref[5:] in mapping else ref
        changed = False
        for row in rows.values():
            new_anchor, new_members = ren(row["anchor"]), sorted(ren(r) for r in row.get("members") or [])
            if new_anchor != row["anchor"] or new_members != sorted(row.get("members") or []):
                row["anchor"], row["members"], changed = new_anchor, new_members, True
        if changed:
            table.save(root, rows)


def set_prefix(root, coll: str, prefix: str, rekey: bool, no_build: bool, say) -> int:
    cols = collections(root)
    if coll not in cols:
        raise SystemExit(f"hydra: no collection {coll!r} (have: {', '.join(cols) or 'none'})")
    if source_of(f"{prefix}:x") != prefix:
        raise SystemExit(f"hydra: {prefix!r} is not a usable prefix: lowercase letters, digits, "
                         "'.', '_' and '-', up to 64, not one of " + ", ".join(sorted(RESERVED_SOURCES)))
    man = _manifest(root)
    prefixes = resolve_prefixes(cols, man, resources.archive_prefix(root))
    old = prefixes[coll]
    if prefix == old:
        say(f"{coll}'s prefix is already {prefix}")
        return 0
    taken = [c for c, t in prefixes.items() if t == prefix and c != coll]
    if taken:
        raise SystemExit(f"hydra: {prefix!r} is already the prefix of {taken[0]}")
    local = {r["id"] for r in _records(cols[coll]) if r.get("id") and not source_of(r["id"])}
    mapping = {f"{old}:{x}": f"{prefix}:{x}" for x in local}
    ren = lambda x: mapping.get(x, x) if isinstance(x, str) else x

    moves, untraced = [], []
    if any(vd.files(root)):
        verdicts, _ = vd.load(root)
        if verdicts:
            build.build_archive(root)             # the rows the decisions were made on, current
            moves, untraced = rekey_plan(root, ren)
    if moves and not rekey:
        say(f"{len(moves)} decision(s) are filed under {old}: ids; the new prefix would orphan them.")
        say("Run again with --rekey to rewrite them. Nothing changed.")
        return 1

    manifest.set_collection(root, coll, prefix=prefix)
    for f, k, new, val in moves:
        set_verdict(f, k, None)
        set_verdict(f, new, val)
    _rename_in_canon(root, mapping)
    say(f"{style.verb('Changed')} {style.name(coll)}'s prefix: {old} -> {style.name(prefix)}"
        + (style.aside(f" ({style.plural(len(moves), 'decision')} rewritten)") if moves else ""))
    if untraced:
        say(f"{len(untraced)} decision(s) have no row in the last build to trace them; left as they are "
            "(`check` lists any that no longer match)")
    if not no_build:
        say(build.report(root, build.build_archive(root), verb="Rebuilt"))
        if moves:
            rows = resources.review_rows(root)
            found = sum(1 for _, _, new, _ in moves if new in rows or new.startswith(("cap-", vd.END, missing.KEY)))
            say(style.aside(f"{found} of {len(moves)} rewritten decisions found their rows"))
    return 0


def main(argv: list[str] | None = None, say=print) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        say(USAGE)
        return 0
    flags = {a for a in argv if a.startswith("--")}
    pos = [a for a in argv if not a.startswith("--")]
    if flags - {"--rekey", "--no-build"}:
        style.usage(USAGE)
    if pos and pos[0] == "prefix":
        args = pos[1:]
        if len(args) not in (2, 3):
            style.usage(USAGE)
        d, (coll, value) = (args[0] if len(args) == 3 else None), args[-2:]
        return set_prefix(resources.archive(d), coll, value, "--rekey" in flags, "--no-build" in flags, say)
    if len(pos) > 1:
        style.usage(USAGE)
    return show(build.open_archive(pos[0] if pos else None, read_only=True), say)
