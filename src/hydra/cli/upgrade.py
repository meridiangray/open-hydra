"""upgrade: move an archive to the format this hydra writes.

    hydra-ctl upgrade [<dir>] [--confirm]

Says what format 3 changes in this archive (prefixes into hydra.yaml, the stray files, the verdict grammar, one
name per display field), and changes nothing. With `--confirm` it makes the changes and takes one history step
(its author is `author:` in hydra.yaml, else "unknown"). A format-2 archive opens read-only until then."""
from __future__ import annotations

import argparse

from hydra.archive import upgrade
from hydra.build.run import open_archive


def main(argv: list[str] | None = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl upgrade", description="Move an archive to the current format.")
    ap.add_argument("dir", nargs="?", help="the archive (default: the active one, or this folder)")
    ap.add_argument("--confirm", action="store_true", help="make the changes (without it, only say what they are)")
    a = ap.parse_args(argv)
    return upgrade.run(open_archive(a.dir, read_only=True), a.confirm, say)


if __name__ == "__main__":
    raise SystemExit(main())
