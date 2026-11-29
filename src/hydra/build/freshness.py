"""freshness.py — whether an archive's last build still stands.

After a build, its inputs and outputs are fingerprinted (each file's size and
mtime, plus hydra's own version and files) and kept in the archive's cache.
`build` compares the current fingerprint and, when nothing moved, keeps the last
build instead of running it again. Kept apart from build.py so that this check
imports almost nothing."""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hydra import __version__
from hydra.schema import loader as schema
from hydra.archive import layout, yamlcache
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


_HASHES: dict[str, tuple] = {}                    # path -> (stamp, hash): a file's bytes hashed once while its inode is untouched
_RACY_NS = 2_000_000_000                          # a file changed within this long of being hashed is hashed again next time


def file_hash(path, st=None) -> str:
    """A hash of the file's bytes (OSError when it cannot be read). Reading every input at every check is the cost of
    seeing an edit that kept its size and put its old mtime back (F3, F4); on POSIX that edit still moves the inode's
    ctime (utime cannot set it), so a hash is kept while (size, mtime, ctime, inode) are unchanged and the file has been
    quiet for `_RACY_NS` (an edit in the same clock tick as the hash would otherwise pass). Windows has no such time
    (its ctime is the creation time): every check reads the bytes."""
    if os.name == "nt":
        return yamlcache.hash_file(path)
    st = st or os.stat(path)
    key, stamp = str(path), (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)
    hit = _HASHES.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    got = yamlcache.hash_file(path)
    if time.time_ns() - max(st.st_ctime_ns, st.st_mtime_ns) > _RACY_NS:
        _HASHES[key] = (stamp, got)
    return got


def _stamps(paths, hashed=lambda p: False) -> list:
    """(size, mtime) of each path, or None when missing; for a path `hashed` accepts, a hash of its bytes (whatever its
    size) as a third item (a same-size edit inside one mtime tick, or on a file restored with its old mtime, keeps the
    stamp, not the hash). Stat'ed in parallel: on a slow file system (a Windows drive under WSL) each one waits ~1 ms,
    and the waits overlap."""
    def one(p):
        try:
            st = os.stat(p)
            got = [st.st_size, st.st_mtime_ns]
            if hashed(p):
                got.append(file_hash(p, st))
            return got
        except OSError:
            return None
    paths = list(paths)
    if len(paths) < 32:
        return [one(p) for p in paths]
    with ThreadPoolExecutor(max_workers=16) as ex:
        return list(ex.map(one, paths))


def stat_all(files: dict) -> dict:
    """{name: os.stat_result or None when it cannot be stat'ed}, in parallel: on a Windows drive under WSL each stat
    waits ~2 ms, and the waits overlap."""
    def one(p):
        try:
            return os.stat(p)
        except OSError:
            return None
    names = list(files)
    with ThreadPoolExecutor(max_workers=16) as ex:
        return dict(zip(names, ex.map(one, [files[n] for n in names])))


def content_digest(files: dict, stats: dict | None = None) -> str:
    """One hash of the bytes of every file in `files` ({name: path}; a missing file counts as missing): the pages
    build's fingerprint of what it reads (F1, F4). Bytes only, not times, so an edit that keeps size and mtime is seen
    and a touch that changes nothing is not. Read in parallel (a slow drive overlaps its waits). `stats` ({name:
    stat or None}, from `stat_all`) saves a second stat of each file."""
    import hashlib

    def one(n):
        try:
            st = stats.get(n) if stats is not None else None
            if stats is not None and st is None:
                return None
            return file_hash(files[n], st)
        except OSError:
            return None
    names = sorted(files)
    if len(names) < 32:
        sums = [one(n) for n in names]
    else:
        with ThreadPoolExecutor(max_workers=16) as ex:
            sums = list(ex.map(one, names))
    h = hashlib.blake2b(digest_size=12)
    h.update(json.dumps(list(zip(names, sums)), ensure_ascii=False).encode("utf-8"))
    return h.hexdigest()


NOT_BUILD = ("wiki",)                             # top folders of the package a build never runs: the live wiki's code and assets
NOT_BUILD_FILES = ()                              # top files likewise (none now)


def _code_stamp() -> list:
    """The hydra version and the stamps of the files a build runs or reads (code and template), so a new install or an
    edited working tree builds again. The wiki (hydra/wiki/: its Python, scripts, styles, fonts) is left out: a build
    imports none of it (it writes pages.jsonl; the wiki draws pages from it on each request), so an edit there needs no
    rebuild of any archive. The desktop window is its own project (hydra-desktop), outside this package."""
    if not _CODE:
        _CODE.append([__version__, _stamps(_code_files())])
    return _CODE[0]


def _code_files() -> list[Path]:
    pkg = Path(__file__).resolve().parents[1]                # the hydra package, one folder up
    skip = {str(pkg / d) for d in NOT_BUILD}
    out = []
    for d, dirs, names in os.walk(pkg):
        dirs[:] = [x for x in dirs if x != "__pycache__" and os.path.join(d, x) not in skip]   # never walk what is dropped
        if "/cache" in d.replace(os.sep, "/"):
            continue
        out += [Path(d) / n for n in names if not (d == str(pkg) and n.startswith(NOT_BUILD_FILES))]
    return sorted(out)


_CODE_ID: list = []                               # this process's build-code id, once


def code_id() -> str:
    """The build-code stamp a build writes in build.yaml (G13): a hash of the hydra version and of the content of the
    files `_code_stamp` watches (their paths and bytes, not their times), so the same code gives the same id on any
    machine and a pack built by other code is known as such. Once per process (~80 ms)."""
    if not _CODE_ID:
        import hashlib
        pkg = Path(__file__).resolve().parents[1]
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
    pdir = layout.PARSED_DIR + "/"
    authored = {str(files[r]) for r in rels if not r.startswith(pdir)}          # the build's own outputs keep the stamp
    return [_code_stamp(), list(zip(rels, _stamps((files[r] for r in rels), lambda p: str(p) in authored)))]


def changed_inputs(before: list, after: list) -> list[str]:
    """The files (by path under the archive) whose stamp differs between two fingerprints, the code included (as
    "<code>"). The build's own outputs (the parsed folder) are left out: a build is expected to move those."""
    out = ["<code>"] if before[0] != after[0] else []
    a, b = dict(map(tuple, before[1])), dict(map(tuple, after[1]))
    prefix = layout.PARSED_DIR + "/"
    out += sorted(rel for rel in a.keys() | b.keys() if not rel.startswith(prefix) and a.get(rel) != b.get(rel))
    return out


def remember_build(root, before: list) -> list[str]:
    """Keep the fingerprint of a build that has just written its outputs, `before` being the one taken before it read
    anything. When an input moved while it ran, the outputs may predate that edit: nothing is kept (and the last one
    is dropped) so the next check finds the build stale. -> the inputs that moved."""
    root = Path(root)
    after = fingerprint(root)
    moved = changed_inputs(before, after)
    yamlcache.remember(root, "last_build", None if moved else after)
    return moved


def up_to_date(root) -> bool:
    """True when the last build's inputs and outputs are exactly as it left them."""
    root = Path(root)
    last = yamlcache.recall(root, "last_build")
    return bool(last) and (root / layout.BUILD_YAML).is_file() \
        and json.loads(json.dumps(fingerprint(root))) == last
