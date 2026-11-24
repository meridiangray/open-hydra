"""pack / unpack: an archive as one portable `.hydra` file (a zip).

    hydra-ctl pack [<dir>] [-o FILE.hydra] [--no-parsed] [--no-history] [--without-packages] [--with-ui] [--force]
    hydra-ctl unpack FILE.hydra [<dir>]

`pack` stores everything the archive is made of: `hydra.yaml`, `collections/`,
`.hydra/` (sources, rules with your decisions, schema,
resources, history, and the last build in `.hydra/parsed/`) and the universe
layer `universe/` when there is one, so the pack can be read at once. `--no-parsed`
leaves the builds out for a smaller file (`.hydra/parsed/` and `universe/.parsed/`);
a build regenerates them byte for byte, and hydra builds on the first command
that needs it. `--no-history` leaves out `.hydra/history/`: a copy to share
without its past. `hydra-pack.json` names the layers the pack carries
(`archive`, and `universe` with a universe layer) and each embedded member's
SHA-256; the pack format stays 1 either way, so any hydra unpacks it.
`pack` first vendors the packages the lock names (`package vendor`), so `.hydra/packages/vendor/` holds them and the
pack opens complete on another machine; `--without-packages` leaves that out. A reader's own choices
(`.hydra/ui/`) stay out unless `--with-ui`. A file that looks like a secret (`secretfiles.py`: keys, `.env`,
`credentials.json`...) is refused, with its name.
Backups (`*.bak`), `__pycache__` and activation markers never go in; neither do
symbolic links. The same archive always packs to the same bytes (sorted entries,
fixed timestamps). `hydra-pack.json` inside lists every file with its SHA-256.
Default output: `<archive name>.hydra` in the current folder; an existing file
is kept unless `--force`.

`unpack` writes into `<dir>` (default: a folder named after the file, beside
it), which must be new or empty; `init FILE.hydra` does the same. It refuses a pack whose paths leave that folder, one with
no `hydra.yaml`, and any file whose SHA-256 differs from `hydra-pack.json`;
nothing is left behind when it refuses."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

import yaml

from hydra.machine import packages
from hydra.archive import layout, resources, secretfiles
from hydra.cli import style
from hydra.archive.packfile import PACK_FORMAT, PACK_INDEX, SUFFIX, _safe, _sha, unpack      # moved down (packfile.py); names kept

from hydra.archive.packer import _EPOCH, _SKIP_DIRS, _SKIP_FILES, _files, _name, pack  # noqa: F401  (moved down; kept here)


def main(argv: list[str] | None = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl pack", description="Pack an archive into one .hydra file.")
    ap.add_argument("dir", nargs="?", help="the archive (default: the active one, or this folder)")
    ap.add_argument("-o", "--out", help="the .hydra to write (default: <archive name>.hydra here)")
    ap.add_argument("--no-parsed", action="store_true", help="leave out .hydra/parsed/ (the last build)")
    ap.add_argument("--no-history", action="store_true", help="leave out .hydra/history/ (the snapshots)")
    ap.add_argument("--without-packages", action="store_true", help="do not vendor the locked packages into the pack")
    ap.add_argument("--with-ui", action="store_true", help="carry .hydra/ui/ (this archive's reader settings and favorites)")
    ap.add_argument("--force", action="store_true", help="replace an existing file")
    a = ap.parse_args(argv)
    root = resources.archive(a.dir)
    built = (root / layout.BUILD_YAML).is_file()
    out, n, links = pack(root, a.out, not a.no_parsed, a.force, with_history=not a.no_history,
                         with_packages=not a.without_packages, with_ui=a.with_ui)
    say(f"{style.verb('Packed')} {style.name(root.name)} into {style.path(out)}")
    for line in style.across(["size", "build"], [f"{out.stat().st_size / 1024:,.0f} KB",
                                                 "left out" if a.no_parsed else "included" if built else "never built"]):
        say(line)
    if links:
        say(f"skipped {len(links)} symbolic link(s): {', '.join(links[:3])}{' …' if len(links) > 3 else ''}")
    return 0


def unpack_main(argv: list[str] | None = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl unpack", description="Unpack a .hydra file into an archive.")
    ap.add_argument("file")
    ap.add_argument("dir", nargs="?", help="where to unpack (default: the file's name, here); new or empty")
    a = ap.parse_args(argv)
    dest, index = unpack(a.file, a.dir)
    say(f"{style.verb('Unpacked')} {a.file} into {style.path(dest)}")
    if not index.get("parsed"):
        resources.warn("this pack carries no build (.hydra/parsed/); it builds on the first command that needs it")
    return 0
