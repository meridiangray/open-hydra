"""answer: record one decision in `.hydra/review/verdicts.yaml`, then rebuild.

    hydra-ctl answer <dir> <id> <choice> [--no-build]

    mrg-…     confirm | reject | clear      written with the row's basis, so the
                                            decision comes back if its evidence changes
    plu-…     confirm | reject | clear
    ref-…     <n> | <record id> | none | clear
                                            n: a candidate's number in `todo --list`;
                                            none: the text names nothing here
    cap-<id>  <name> | clear                one of that node's own names; written as
                                            cap-H-<body> when the node has an H, so the
                                            pin holds whichever record names it later
    end-<record id>  holds | unknown | <YYYY[-MM[-DD]]>@<kind>:<id> | clear
                                            where an open-ended post stopped (review/cutoffs.py): a
                                            judgement, kept with its evidence, built as an inferred end
    geo-H-<body>  <place,place…> | auto | clear
                                            the places an entity is drawn by first (H, key,
                                            record id or title of each); auto: geo.yaml's order

The id must be in the last build (`todo --list` shows them). Only that key's line
in verdicts.yaml is written or removed; the rest of the file, comments
included, is left as it is."""
from __future__ import annotations

import argparse

from hydra.build import run as build
from hydra.archive import layout, resources
from hydra.cli import style
from hydra.review.answer import _STATUS, _caption_node, _rows, h_key, value_for  # noqa: F401  (moved down; names kept)
from hydra.review.verdicts import clear_everywhere, set_verdict  # noqa: F401  (moved down; name kept)
from hydra.records import entities
from hydra.universe import build as ubuild


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl answer",
                                 description="Record one decision, then rebuild.")
    ap.add_argument("dir", nargs="?", help="the archive (default: the active one, or this folder)")
    ap.add_argument("id")
    ap.add_argument("choice", help="confirm | reject | clear, a candidate number or record id, or a name")
    ap.add_argument("--no-build", action="store_true", help="write the decision but do not rebuild")
    a = ap.parse_args(argv)
    root = build.ensure_built(resources.archive(a.dir))
    value = value_for(root, a.id, a.choice)
    key = h_key(root, a.id)
    if value is None:                               # clearing: both forms, from every verdicts file that holds one
        cleared = clear_everywhere(root, a.id, key)
        print(f"{style.verb('Cleared')} {a.id} in {', '.join(f.relative_to(root).as_posix() for f in cleared)}"
              if cleared else f"{a.id} was not set; nothing changed")
    else:
        line = set_verdict(root / layout.VERDICTS, key, value)
        print(f"{style.verb('Recorded')} {line}" if line else f"{style.verb('Cleared')} {a.id}")
    if not a.no_build:
        print(build.report(root, build.build_archive(root), verb="Rebuilt"))
        for m in entities.rekey_redirected(root, confirm=True, by="answer"):    # a Same that merged two kept Hs
            print(f"  {style.verb('Moved')} {m.line()}")
        if key.startswith("geo-"):                  # where an entity is drawn is worked out with the pages
            ubuild.build(root)
    return 0
