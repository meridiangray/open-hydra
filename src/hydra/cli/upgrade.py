"""upgrade: move an archive to the format this hydra writes.

    hydra-ctl upgrade [<dir>] [--confirm]

Says what the move to format 4 changes in this archive (the decision keys in three letters, pictures into the media
store, the H change log; a format-2 archive's moves first), and changes nothing. With `--confirm` it makes the
changes, records them in `.hydra/upgraded.json`, takes one history step (its author is `author:` in hydra.yaml, else
"unknown") and builds the archive and its universe again. Every other command refuses an older archive until then;
on a current one it makes the in-format fixes, if any."""
from __future__ import annotations

import argparse

from hydra.archive import upgrade
from hydra.build.run import open_archive


def main(argv: list[str] | None = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl upgrade", description="Move an archive to the current format.")
    ap.add_argument("dir", nargs="?", help="the archive (default: the active one, or this folder)")
    ap.add_argument("--confirm", action="store_true", help="make the changes (without it, only say what they are)")
    a = ap.parse_args(argv)
    return upgrade.run(open_archive(a.dir, read_only=True, older=True), a.confirm, say)


if __name__ == "__main__":
    raise SystemExit(main())
