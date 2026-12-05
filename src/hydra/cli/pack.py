"""pack / unpack: an archive as one portable `.hydra` file (a zip).

    hydra-ctl pack [<dir>] [-o FILE.hydra] [--no-parsed] [--no-history] [--without-packages] [--with-ui] [--compress] [--force]
    hydra-ctl unpack FILE.hydra [<dir>]
    hydra-ctl pack list FILE.hydra [--format json]
    hydra-ctl pack verify FILE.hydra [--quick]

`pack` stores everything the archive is made of: `hydra.yaml`, `collections/`,
`.hydra/` (sources, rules with your decisions, schema,
resources, and the last build in `.hydra/parsed/`), the git history as `history.bundle`
when the archive is a repository (unpack restores it), and the universe
layer `universe/` when there is one, so the pack can be read at once. `--no-parsed`
leaves the builds out for a smaller file (`.hydra/parsed/` and `universe/.parsed/`);
a build regenerates them byte for byte, and hydra builds on the first command
that needs it. `--no-history` leaves out `history.bundle`: a copy to share
without its past. `hydra-pack.json` names the layers the pack carries
(`archive`, and `universe` with a universe layer) and each embedded member's
SHA-256.
Pack format 2 (the only one written; format 1 files still unpack): the first entry is `mimetype`
(`application/vnd.hydra+zip`, stored, at byte 38), the second `hydra-pack.json` (stored, plain text: every file with its
size and SHA-256, and a `root` hash over that listing), then the files in sorted order, stored uncompressed so they are
plain bytes in the pack (`--compress` deflates the text ones; media always stay stored). `pack list` prints that
listing and `pack verify` checks it, both from the central directory and the manifest; verify re-reads every file
unless `--quick`.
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
import sys
import zipfile
from pathlib import Path, PurePosixPath

import yaml

from hydra.machine import packages
from hydra.archive import layout, resources, secretfiles
from hydra.cli import style
from hydra.archive.packfile import PACK_FORMAT, PACK_INDEX, SUFFIX, _safe, _sha, list_pack, unpack, verify      # moved down (packfile.py); names kept

from hydra.archive.packer import _EPOCH, _SKIP_DIRS, _SKIP_FILES, _files, _name, pack  # noqa: F401  (moved down; kept here)


def main(argv: list[str] | None = None, say=print) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if argv[:1] in (["list"], ["verify"]):
        return _inspect(argv[0], argv[1:], say)
    ap = argparse.ArgumentParser(prog="hydra-ctl pack", description="Pack an archive into one .hydra file.")
    ap.add_argument("dir", nargs="?", help="the archive (default: the active one, or this folder)")
    ap.add_argument("-o", "--out", help="the .hydra to write (default: <archive name>.hydra here)")
    ap.add_argument("--no-parsed", action="store_true", help="leave out .hydra/parsed/ (the last build)")
    ap.add_argument("--no-history", action="store_true", help="leave out history.bundle (the git history)")
    ap.add_argument("--without-packages", action="store_true", help="do not vendor the locked packages into the pack")
    ap.add_argument("--with-ui", action="store_true", help="carry .hydra/ui/ (this archive's reader settings and favorites)")
    ap.add_argument("--compress", action="store_true", help="deflate the text files (smaller, no longer plain bytes in the pack)")
    ap.add_argument("--force", action="store_true", help="replace an existing file")
    a = ap.parse_args(argv)
    root = resources.archive(a.dir)
    built = (root / layout.BUILD_YAML).is_file()
    out, n, links = pack(root, a.out, not a.no_parsed, a.force, with_history=not a.no_history,
                         with_packages=not a.without_packages, with_ui=a.with_ui, compress=a.compress)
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


def _inspect(verb: str, argv: list[str], say) -> int:
    """`pack list FILE` / `pack verify FILE`: from the central directory and the manifest, nothing unpacked."""
    ap = argparse.ArgumentParser(prog=f"hydra-ctl pack {verb}", description=f"{verb.capitalize()} a .hydra file.")
    ap.add_argument("file")
    if verb == "list":
        ap.add_argument("--format", choices=["text", "json"], default="text")
    else:
        ap.add_argument("--quick", action="store_true", help="check names, sizes and the root hash only; read no file")
    a = ap.parse_args(argv)
    if verb == "list":
        idx = list_pack(a.file)
        if a.format == "json":
            say(json.dumps(idx, indent=1, sort_keys=True, ensure_ascii=False))
            return 0
        say(f"{idx.get('name')}  pack format {idx['format']}  {len(idx['entries'])} entries  root {idx.get('root', '-')}")
        listed = idx["files"]
        for e in idx["entries"]:
            m = listed.get(e["name"]) or {}
            say(f"{e['size']:>10}  {e['method']:<7}  {(m.get('sha256') or '')[:12]:<12}  {e['name']}")
        return 0
    problems = verify(a.file, deep=not a.quick)
    for p in problems:
        say(p)
    say(f"{a.file}: " + (f"{len(problems)} problem(s)" if problems else "ok"))
    return 1 if problems else 0
