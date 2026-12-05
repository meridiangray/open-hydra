"""tracked.py — the archive's tracked set as files on disk (`layout`'s definition, as `vcs` writes it into `.gitignore`)."""
from __future__ import annotations

import os
from pathlib import Path

from hydra.archive import layout


def _prefixed(rel: str) -> bool:
    return rel.startswith(layout.UNTRACKED) or (rel + "/").startswith(layout.UNTRACKED)


def tracked(root) -> dict[str, Path]:
    """-> {archive-relative posix path: file} for the files the archive tracks, sorted by top entry then name."""
    root = Path(root)
    out: dict[str, Path] = {}

    def walk(d: str, rel: str) -> None:
        try:
            with os.scandir(d) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            r = f"{rel}/{e.name}"
            if e.name in layout.SKIP_PARTS or _prefixed(r) or e.is_symlink():
                continue
            if e.is_dir(follow_symlinks=False):
                walk(e.path, r)
            elif e.is_file(follow_symlinks=False) and not layout.SKIP_FILES.search(e.name):
                out[r] = Path(e.path)

    for top in layout.TRACKED_TOP:
        p = root / top
        if p.is_symlink() or _prefixed(top):
            continue
        if p.is_file():
            if top not in layout.SKIP_PARTS and not layout.SKIP_FILES.search(p.name):
                out[top] = p
        elif p.is_dir():
            walk(str(p), top)
    return out
