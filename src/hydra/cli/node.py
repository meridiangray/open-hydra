"""node find: one value in, the closest nodes out.

    hydra-ctl node find [<dir>] [type] <value> [--type T] [--field name|id|identifier|value|any]
        [--limit N] [--min SCORE] [--read declared|generic] [--format text|json]

Words that name a type (`person`, `Company`, any capitalisation) keep that type
and its subtypes; the rest is the value, in any order (`node find person tikrit`).

Scores every node of the last build against the value (never builds):

    1.00  a name equals it (case, accents and punctuation ignored)
    0.90+ a name contains all its words
    1.00  an identifier equals it, after that identifier's normalization
    0.85  it is part of the node's id, or of an id merged into it
    0.80  another field's value equals it; 0.75 one holds all its words
    else  difflib's similarity to the closest name (typos still find)

Names are every `name`, `alias`, `weakAlias` and `previousName` value merged into
the node; "another field" is any other property (`birthPlace`, `address`, ...).
Display only: nothing here decides a merge."""
from __future__ import annotations

import argparse
import json
import sys

from hydra.records import query
from hydra.schema import loader as schema
from hydra.archive import layout, resources
from hydra.build.run import ensure_built
from hydra.records.query import NAMES, _words_score, find, score_node  # noqa: F401  (moved to query: imports.md I2b)
from hydra.sources import catalog as sources_mod
from hydra.cli import style

READS = layout.READS


COLUMNS = ("score", "name", "schema", "id", "position", "parent", "matched")
SHOWN = 50                                       # a matched value longer than this is cut, with …


def table(hits: list[dict]) -> list[str]:
    """One hit per line, in columns; `matched` is the field and value that
    matched, left out when it is the caption itself."""
    def cells(h):
        m = h["matched"]
        v = str(m["value"])
        v = v if len(v) <= SHOWN else v[:SHOWN - 1] + "…"
        hit = "" if m["field"] == "name" and m["value"] == h["caption"] else f"{m['field']}  {v}"
        return [f"{h['score']:.2f}", str(h["caption"]), str(h["schema"]), h["id"], h["position"] or "",
                h["parent"] or "", hit]
    body = [cells(h) for h in hits]
    if not body:
        return []
    w = [max(len(x) for x in col) for col in zip(COLUMNS, *body)]
    kinds = ("aside", "name", "aside", "aside", "accent", "", "aside")
    line = lambda xs, ks: style.styled([(f"{x:<{n}}" + ("   " if i < len(xs) - 1 else ""), k)
                                        for i, (x, n, k) in enumerate(zip(xs, w, ks))]).rstrip()
    return [style.aside(line(COLUMNS, [""] * len(COLUMNS)))] + [line(xs, kinds) for xs in body]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "find":
        style.usage("usage: hydra-ctl node find [<dir>] [type] <value> [options]   (--help for them)")
    f = argparse.ArgumentParser(prog="hydra-ctl node find", description="One value in, the closest nodes out.")
    f.add_argument("words", nargs="+", metavar="[dir] [type] value",
                   help="an archive (optional), then types and the value, in any order")
    f.add_argument("--type", default="", help="this schema and its subtypes, any capitalisation")
    f.add_argument("--field", choices=("any", "name", "id", "identifier", "value"), default="any",
                   help="where to look: names, ids, identifiers, other field values, or all")
    f.add_argument("--limit", type=int, default=10, help="at most this many (0: all)")
    f.add_argument("--min", type=float, default=0.6, help="lowest score shown, 0..1")
    f.add_argument("--read", choices=tuple(READS), default="declared")
    f.add_argument("--format", choices=("text", "json"), default="text")
    query.add_search_flags(f)
    a = f.parse_intermixed_args(argv[1:])
    words = list(a.words)
    lead = words.pop(0) if len(words) > 1 and resources.names_archive(words[0]) else None
    root = ensure_built(resources.archive(lead, read_only=True))
    schema.load(root=root)
    words, with_sources = sources_mod.take_word(words)        # `node find wal sources`
    kinds, text = query.split(words, a.type)
    if not text:
        raise SystemExit("hydra: node find needs a value to look for (a type alone only narrows it)")
    hits = find(root, text, kinds, a.field, a.limit, a.min, a.read, query.search_mode(root, a))
    if (a.format == "json"):
        print(json.dumps({"hits": hits, "sources": sources_mod.show_for(root, [h["id"] for h in hits], "json")}
                         if with_sources else hits, indent=1, ensure_ascii=False))
        return 0
    if not hits:
        print("no match")
    for line in table(hits):
        print(line)
    if with_sources and hits:
        sources_mod.show_for(root, [h["id"] for h in hits])
    return 0
