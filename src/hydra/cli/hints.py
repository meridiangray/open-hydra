"""hints: the rules in .hydra/rules/hints.yaml, and linking an image file by one.

    hydra-ctl hints [<dir>]
    hydra-ctl hints set [<dir>] portrait|thumb|logo <image> [--schema S] [--position P]
        [--titled TEXT] [--name N] [--no-build]
    hydra-ctl hints set [<dir>] badge <token> [--schema S] [--position P] [--titled TEXT] [--name N]

With no action: each rule, numbered as `check` and the build name them, what it
matches, what it sets, and how many nodes it reached in the last build.

`set badge <token>` gives every entity a match picks a badge instead: the token is an icon's
file name under resources/icons/ (`crown`, `shield`) or any plain word.

`set` links an image file to every entity a match picks. The image is copied
into .hydra/resources/ (portraits/, icons/ for a thumb, logos/), unless it is
already there (a path such as `icons/crown.svg` is looked for there too); a different file of the same name there is never overwritten.
The match takes only these keys, any of them together (all must hold):
`--schema` (is-a), `--position`, `--titled` (a title the data states contains
TEXT, a regular expression, accents and case set aside) and `--name` (the name
only). Anything wider is written in hints.yaml by hand. The rule is appended
to the end of the file, its comments untouched; if `check` finds an error or a
warning in it (an unknown schema or position, a bad pattern), the file is put
back as it was. Rebuilds unless --no-build, then says how many nodes it reached."""
from __future__ import annotations

import argparse
import filecmp
import re
import shutil
import sys
from pathlib import Path

import yaml

from hydra.checks import lint
from hydra.schema import loader as schema
from hydra.archive import layout, resources
from hydra.build.run import open_archive
from hydra.cli import style
from hydra.shape import rules
from hydra.structure import fold
from hydra.shape.hints import FOLDER, IMAGE_TYPES, _hits, place_image, set_rule      # moved down (shape/hints.py); names kept
from hydra.shape.rules import flow

USAGE = ("usage: hydra-ctl hints [<dir>]\n"
         "       hydra-ctl hints set [<dir>] portrait|thumb|logo <image> [--schema S] [--position P]\n"
         "                           [--titled TEXT] [--name N] [--no-build]\n"
         "       hydra-ctl hints set [<dir>] badge <token> [same matches]")


def show(root: Path, say) -> int:
    doc = yaml.safe_load((root / layout.HINTS).read_text(encoding="utf-8")) if (root / layout.HINTS).is_file() else {}
    rows = (doc or {}).get("hints") or []
    if not rows:
        say(f"no rules in {layout.HINTS}")
        return 0
    hits = _hits(root)
    w = len(str(len(rows) - 1))
    for i, h in enumerate(rows):
        h = h if isinstance(h, dict) else {}
        n = (hits or {}).get(i)
        count = "" if hits is None else ("   " + style.aside("images on ") + str(n) if n else "")
        say(f"  {style.aside(f'{i:>{w}}')}  {flow(h.get('match'))}   {style.accent(flow(h.get('set')))}{count}")
    if hits is None:
        say(style.aside("  (not built: no counts)"))
    return 0


def main(argv: list[str] | None = None, say=print) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    action = args.pop(0) if args and args[0] == "set" else ""
    ap = argparse.ArgumentParser(prog=f"hydra-ctl hints{' set' if action else ''}",
                                 usage=USAGE.removeprefix("usage: "))   # argparse adds its own "usage: "
    ap.add_argument("words", nargs="*")
    ap.add_argument("--schema", default="", help="set: entities of this type (and its subtypes)")
    ap.add_argument("--position", default="", help="set: entities in this position")
    ap.add_argument("--titled", default="", help="set: a title the data states contains this (a regular expression)")
    ap.add_argument("--name", default="", help="set: the entity's name (aliases are not read)")
    ap.add_argument("--no-build", action="store_true", help="set: do not rebuild")
    a = ap.parse_args(args)
    words = list(a.words)
    lead = words.pop(0) if words and resources.names_archive(words[0]) else None
    if not action:
        if words:
            style.usage(USAGE)
        return show(open_archive(lead, read_only=True), say)
    if len(words) != 2 or (words[0] not in FOLDER and words[0] != "badge"):
        style.usage(USAGE)
    match = {k: v for k, v in (("schema", a.schema), ("position", a.position),
                                ("titled", {"contains": a.titled} if a.titled else ""), ("name", a.name)) if v}
    return set_rule(resources.archive(lead), words[0], Path(words[1]), match, a.no_build, say)


if __name__ == "__main__":
    raise SystemExit(main())
