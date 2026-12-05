"""hydra-ctl merge-file <base> <ours> <theirs> <path> — git's merge driver for the archive's files (`merge.hydra.driver`).

Writes the merged file into <ours>; exits 0 when clean and 1 on a clash. <path> (the file's place in the archive) picks
the rule (archive/recordmerge.py); a path with no rule gets git's usual conflict markers."""
from __future__ import annotations

import sys
from pathlib import Path

from hydra.archive import recordmerge, vcs

USAGE = "usage: hydra-ctl merge-file <base> <ours> <theirs> <path>"


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if len(argv) != 4:
        print(USAGE, file=sys.stderr)
        return 2
    base, ours, theirs, rel = argv[0], Path(argv[1]), argv[2], argv[3].replace("\\", "/")
    if recordmerge.kind(rel) == "file":
        got = vcs.run(ours.parent, "merge-file", "-L", "ours", "-L", "base", "-L", "theirs", str(ours), base, theirs, check=False)
        return 1 if got.returncode else 0
    data = lambda p: Path(p).read_bytes()
    b = data(base) or None                        # git hands an empty file when there is no common version
    merged, clashes = recordmerge.merge_bytes(rel, b, ours.read_bytes(), data(theirs))
    ours.write_bytes(merged or b"")
    if clashes and recordmerge.kind(rel) not in recordmerge.SETTLED:
        print(f"hydra: {rel}: changed differently on both sides: {', '.join(clashes)} (ours kept)", file=sys.stderr)
        return 1
    return 0
