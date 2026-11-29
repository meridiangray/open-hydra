"""yamlcache.py — an archive's YAML files, parsed once and kept in `.hydra/cache/`.

`load(path)` returns what `yaml.safe_load` would. Inside an archive the parsed
result is kept in `.hydra/cache/yaml.json` under the file's (size, mtime) and a hash of
its bytes: while those are unchanged the file is not parsed again (it is read to check), and an edited file is parsed
afresh the next time it is loaded. The schema, params and rules hardly ever
change, so a build parses almost nothing. Verdicts are not loaded through here
(they change with every answer).

Entries are stored as JSON, not pickle: a `.hydra` pack can come from someone
else, and JSON cannot run code. A file whose parsed content does not survive
JSON unchanged (a date, a non-string key) is simply parsed each time. The cache
is derived: deleting `.hydra/cache/` costs one slower build. `pack` leaves it
out; a cache that cannot be written (a read-only folder) is skipped silently. Only a writer saves it: what is kept
while this process holds the archive's write lock (or by a build) reaches the disk; a read keeps it in memory and
writes nothing, and needs no cache to be there.

`derived(root, name, stamp, make)` keeps a value computed from many files (the
composed schema, the config hash) under the stamps it was made from."""
from __future__ import annotations

import atexit
import copy
import hashlib
import json
import os
import stat as stat_mod
import threading
import contextvars
from contextlib import contextmanager
from pathlib import Path

import yaml

try:                                                  # libyaml's C parser when installed
    from yaml import CSafeLoader as _Loader
except ImportError:                                   # pragma: no cover
    from yaml import SafeLoader as _Loader

from hydra.archive import layout, writelock

CACHE_DIR = f"{layout.INTERNAL}/cache"
_FILE = "yaml.json"
_FORMAT = 3
_STORES: dict[str, dict] = {}                         # archive root -> {"files": {...}, "derived": {...}, "dirty": bool}
_MEM: dict[tuple, object] = {}                        # (path, size, mtime) -> parsed doc for non-archive files (template)
_FROZEN: contextvars.ContextVar[dict | None] = contextvars.ContextVar("hydra_yaml_frozen", default=None)
# during a build: path -> stat result (or None). Per thread (a context variable): the live wiki serves
# requests on threads while a rebuild runs, and a shared global let one thread's build freeze another's reads.
_ROOTS: dict[str, Path | None] = {}                    # folder -> the archive it is in
_TEMPLATE = Path(__file__).resolve().parents[1] / "template"  # the shipped template: never cached into


@contextmanager
def frozen():
    """While a build runs, each file is stat'ed once: its files cannot change
    under it, and on a slow file system (a Windows drive under WSL) the repeated
    checks were most of a small build's time. Outside a build every call looks."""
    outer = _FROZEN.get()
    token = _FROZEN.set({} if outer is None else outer)
    try:
        yield
    finally:
        _FROZEN.reset(token)


def stat(path):
    """os.stat of `path`, or None when it is missing; once per path during a build."""
    key = os.path.abspath(path)
    seen = _FROZEN.get()
    if seen is not None and key in seen:
        return seen[key]
    try:
        got = os.stat(key)
    except (FileNotFoundError, NotADirectoryError):
        got = None
    if seen is not None:
        seen[key] = got
    return got


def is_file(path) -> bool:
    st = stat(path)
    return st is not None and stat_mod.S_ISREG(st.st_mode)


def is_dir(path) -> bool:
    st = stat(path)
    return st is not None and stat_mod.S_ISDIR(st.st_mode)


def parse(text: str):
    return yaml.load(text, Loader=_Loader)


_TEXTS: dict[str, object] = {}                        # text -> parsed: the few files read on every page (verdicts, build.yaml)
_TEXTS_MAX, _TEXT_BIG = 32, 4 << 20


def parse_kept(text: str):
    """What `yaml.safe_load(text)` gives (libyaml's parser, the same constructor), parsed once per distinct text and
    copied for each caller: for the files that change with every answer (verdicts.yaml), which load() does not keep.
    The text itself is the key, so an edit is never missed, however close in time or equal in size."""
    if len(text) > _TEXT_BIG:
        return yaml.load(text, Loader=_Loader)
    hit = _TEXTS.get(text, _TEXTS)
    if hit is _TEXTS:
        hit = yaml.load(text, Loader=_Loader)       # not parse(): that one is the archive cache's, counted by its test
        while len(_TEXTS) >= _TEXTS_MAX:
            _TEXTS.pop(next(iter(_TEXTS)), None)
        _TEXTS[text] = hit
    return copy.deepcopy(hit)


def _archive_of(folder: Path) -> Path | None:
    """The archive `folder` is in: the nearest folder at or above it holding both
    hydra.yaml and .hydra/ (None for the shipped template). Memoized per folder."""
    k = str(folder)
    if k not in _ROOTS:
        found = None
        for d in (folder, *folder.parents):
            if is_file(d / layout.MANIFEST) and is_dir(d / layout.INTERNAL):
                found = d
                break
        _ROOTS[k] = None if found is not None and found == _TEMPLATE else found
    return _ROOTS[k]


def _store(root: Path) -> dict:
    k = str(root)
    if k not in _STORES:
        doc = {}
        try:
            doc = json.loads((root / CACHE_DIR / _FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if not isinstance(doc, dict) or doc.get("format") != _FORMAT:
            doc = {}
        _STORES[k] = {"files": doc.get("files") or {}, "derived": doc.get("derived") or {}, "dirty": False, "writer": False}
    return _STORES[k]


def _mark(root: Path, store: dict) -> None:
    """Something new is kept. It reaches the disk only if it was kept while this process held the archive's write lock
    (a build, a save, an amend): a read keeps what it parsed in memory and writes nothing (stability audit F8)."""
    store["dirty"] = True
    if not store["writer"]:
        store["writer"] = writelock.held(root)


def _stamp(st) -> list:
    return [st.st_size, st.st_mtime_ns]


HASH_MAX = 1 << 20                                    # no longer a limit (F3): every size is judged by its bytes; kept for importers


def hash_bytes(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=12).hexdigest()


def hash_file(path) -> str:
    """`hash_bytes` of the file's bytes, read in chunks (a large collection is not held whole). OSError when unreadable."""
    h = hashlib.blake2b(digest_size=12)
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def content_hash(path, st=None) -> str | None:
    """A hash of an authored file's bytes, whatever its size (None when it is missing or cannot be read). A (size,
    mtime) stamp misses an edit that keeps the size within one mtime tick (a 2 s file system) or on a file restored with
    its old mtime; the bytes do not."""
    st = st or stat(path)
    if st is None:
        return None
    seen = _FROZEN.get()
    key = ("hash", os.path.abspath(path))
    if seen is not None and key in seen:
        return seen[key]
    try:
        got = hash_file(path)
    except OSError:
        got = None
    if seen is not None:
        seen[key] = got
    return got


def load(path):
    """yaml.safe_load of the file at `path`, from the cache while it is unchanged."""
    path = Path(os.path.abspath(path))
    st = stat(path)
    if st is None:
        raise FileNotFoundError(path)
    root = _archive_of(path.parent)
    if root is None:
        key = (str(path), st.st_size, st.st_mtime_ns)
        if key not in _MEM:
            _MEM[key] = parse(path.read_text(encoding="utf-8"))
        return copy.deepcopy(_MEM[key])
    store, rel = _store(root), path.relative_to(root).as_posix()
    hit = store["files"].get(rel)
    if hit and hit[0] == _stamp(st) and len(hit) > 2 and hit[2] is not None and hit[2] == content_hash(path, st):
        return copy.deepcopy(hit[1])                  # a copy: callers may edit what they get
    data = path.read_bytes()
    doc = parse(data.decode("utf-8"))
    try:
        kept = json.loads(json.dumps(doc, ensure_ascii=False))
        if kept == doc:
            store["files"][rel] = [_stamp(st), kept, hash_bytes(data)]
            _mark(root, store)
    except (TypeError, ValueError):
        pass                                          # not JSON-shaped: parsed each time
    return doc


def derived(root, name: str, stamp, make):
    """The value `make()` computes from many files, kept under `name` while
    `stamp` (any JSON value naming those files' stamps) is unchanged. Outside an
    archive it is just computed."""
    root = _archive_of(Path(os.path.abspath(root)))
    if root is None:
        return make()
    store, key = _store(root), json.loads(json.dumps(stamp))
    hit = store["derived"].get(name)
    if hit and hit[0] == key:
        return hit[1]
    value = make()
    store["derived"][name] = [key, value]
    _mark(root, store)
    return value


def remember(root, name: str, value) -> None:
    """Keep `value` under `name` in the archive's cache (no-op outside an archive)."""
    root = _archive_of(Path(os.path.abspath(root)))
    if root is not None:
        store = _store(root)
        store["derived"][name] = ["", json.loads(json.dumps(value))]      # as it will read back
        _mark(root, store)


def recall(root, name: str):
    """What `remember` kept under `name`, or None."""
    root = _archive_of(Path(os.path.abspath(root)))
    hit = _store(root)["derived"].get(name) if root is not None else None
    return hit[1] if hit else None


def forget(root) -> None:
    """Drop this process's copy of the archive's cache (unsaved entries too): another process (a rebuild in the
    background, rebuilder.py) has written it, and saving the old copy would put back what it replaced."""
    want = os.path.normcase(os.path.abspath(str(root)))
    with _SAVING:
        for k in [k for k in _STORES if os.path.normcase(os.path.abspath(k)) == want]:
            _STORES.pop(k, None)


_SAVING = threading.Lock()                            # a build on a request thread saves while another may


def save(force: bool = False) -> None:
    """Write every changed cache that a writer changed (at exit, and after a build). A cache only a read changed is
    left unwritten; `force` writes it too (a build asking for its own cache on disk)."""
    with _SAVING:
        _save(force)


def _save(force: bool = False) -> None:
    for k, store in list(_STORES.items()):
        if not store["dirty"] or not (store["writer"] or force):
            continue
        if not os.path.isfile(Path(k) / layout.MANIFEST):
            continue                                  # the archive is gone (a temporary copy): never recreate its folder
        target = Path(k) / CACHE_DIR / _FILE
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            store["files"] = {rel: v for rel, v in list(store["files"].items()) if os.path.isfile(Path(k) / rel)}
            tmp = target.with_name(f"{_FILE}.{os.getpid()}.part")
            tmp.write_text(json.dumps({"format": _FORMAT, "files": dict(store["files"]), "derived": dict(store["derived"])},
                                      ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, target)
            store["dirty"] = store["writer"] = False
        except OSError:
            pass


atexit.register(save)
