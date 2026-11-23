"""freshness.py — whether an archive's last build still stands.

After a build, its inputs and outputs are fingerprinted (each file's size and
mtime, plus hydra's own version and files) and kept in the archive's cache.
`build` compares the current fingerprint and, when nothing moved, keeps the last
build instead of running it again. Kept apart from build.py so that this check
imports almost nothing."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hydra import layout, schema, yamlcache
from hydra.review import verdicts as vd

_CODE: list = []                                  # this process's code stamp, once


def input_files(root) -> dict[str, Path]:
    """Every file a build reads, and the files it writes: when none of them
    changed (and the code did not), building again would give the same result."""
    root = Path(root)
    out = dict(schema.config_files(root))
    for rel in (layout.MANIFEST, layout.POSITIONS, layout.HINTS, layout.DEFAULT_POSITIONS, layout.DIRECTION,
                layout.CANON, layout.UNIVERSE_VERDICTS, layout.UNIVERSE_WIKI, "wiki.yaml", ".hydra/packages/lock.yaml"):
        out[rel] = root / rel
    for f in sorted((root / layout.RULES_DIR).glob("*.yaml")):     # keys/kinship/scope/standards/vocabularies/...
        out[f.relative_to(root).as_posix()] = f
    for f in sorted((root / layout.UNIVERSE_DIR / "review").glob("*")):
        out[f.relative_to(root).as_posix()] = f
    for f in vd.files(root):
        out[f.relative_to(root).as_posix()] = f
    for d in (layout.COLLECTIONS_DIR, layout.SOURCE_ENTRIES, layout.PARSED_DIR, layout.RESOURCES_DIR):
        for dirpath, _dirs, names in os.walk(root / d):
            for n in names:
                fp = Path(dirpath) / n
                out[fp.relative_to(root).as_posix()] = fp
    return out


def _stamps(paths) -> list:
    """(size, mtime) of each path, or None when missing. Stat'ed in parallel: on a
    slow file system (a Windows drive under WSL) each one waits ~1 ms, and the
    waits overlap."""
    def one(p):
        try:
            st = os.stat(p)
            return [st.st_size, st.st_mtime_ns]
        except OSError:
            return None
    paths = list(paths)
    if len(paths) < 32:
        return [one(p) for p in paths]
    with ThreadPoolExecutor(max_workers=16) as ex:
        return list(ex.map(one, paths))


NOT_BUILD = ("wiki",)                             # top folders of the package a build never runs: the live wiki's code and assets
NOT_BUILD_FILES = ("desktop",)                    # top files likewise: desktop*.py, desktop_chrome.js (the window and its proxy)


def _code_stamp() -> list:
    """The hydra version and the stamps of the files a build runs or reads (code and template), so a new install or an
    edited working tree builds again. The wiki (hydra/wiki/: its Python, scripts, styles, fonts) and the desktop window
    are left out: a build imports none of them (it writes pages.jsonl; the wiki draws pages from it on each request), so
    an edit there needs no rebuild of any archive."""
    if not _CODE:
        from hydra import __version__
        _CODE.append([__version__, _stamps(_code_files())])
    return _CODE[0]


def _code_files() -> list[Path]:
    pkg = Path(__file__).resolve().parent
    skip = {str(pkg / d) for d in NOT_BUILD}
    return sorted(Path(d) / n for d, dirs, names in os.walk(pkg)
                  if "__pycache__" not in d and "/cache" not in d.replace(os.sep, "/")
                  and not any(d == s or d.startswith(s + os.sep) for s in skip)
                  for n in names if not (d == str(pkg) and n.startswith(NOT_BUILD_FILES)))


_CODE_ID: list = []                               # this process's build-code id, once


def code_id() -> str:
    """The build-code stamp a build writes in build.yaml (G13): a hash of the hydra version and of the content of the
    files `_code_stamp` watches (their paths and bytes, not their times), so the same code gives the same id on any
    machine and a pack built by other code is known as such. Once per process (~80 ms)."""
    if not _CODE_ID:
        import hashlib
        from hydra import __version__
        pkg = Path(__file__).resolve().parent
        h = hashlib.blake2b(digest_size=12)
        h.update(str(__version__).encode() + b"\0")
        for f in _code_files():
            try:
                h.update(f.relative_to(pkg).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
            except OSError:
                pass
        _CODE_ID.append(h.hexdigest())
    return _CODE_ID[0]


def stamp() -> dict:
    """What every build output records about the code that made it."""
    from hydra import __version__
    return {"hydra_version": str(__version__), "code_stamp": code_id()}


def built_by_this_code(root) -> bool:
    """Was the archive's last build (its build.yaml) made by this hydra and this build code? False for a build that
    names none (made before G13) or other code: such a build is rebuilt on open, never misread."""
    f = Path(root) / layout.BUILD_YAML
    try:
        text = f.read_text(encoding="utf-8")
    except OSError:
        return False
    import re
    got = re.search(r"^code_stamp: *'?([0-9a-f]+)'?\s*$", text, re.M)
    return bool(got) and got.group(1) == code_id()


def fingerprint(root) -> list:
    files = input_files(root)
    rels = sorted(files)
    return [_code_stamp(), list(zip(rels, _stamps(files[r] for r in rels)))]


def up_to_date(root) -> bool:
    """True when the last build's inputs and outputs are exactly as it left them."""
    root = Path(root)
    last = yamlcache.recall(root, "last_build")
    return bool(last) and (root / layout.BUILD_YAML).is_file() \
        and json.loads(json.dumps(fingerprint(root))) == last
