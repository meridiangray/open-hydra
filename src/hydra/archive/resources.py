"""resources.py — where Hydra's shared resources live, and which archive is active.

The resources are the package's own `template/`: the vendored FTM schema, the shipped
extension types, rules and param files. `schema.load()` reads them directly, and
an archive without its own upstream FTM types is layered over them.

Activation is a marker file (`.hydra-activate`) naming one archive, found like
`.git`: the nearest one in the current folder or an ancestor wins."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from hydra.build import gencache
from hydra.archive import layout, yamlcache
from hydra.cli import style
from hydra.archive.packfile import unpack
from hydra.schema.prefixes import valid_prefix

TEMPLATE = Path(__file__).resolve().parents[1] / "template"
RECIPES = Path(__file__).resolve().parents[1] / "recipes"  # ready-made ladders, never copied into an archive
ACTIVATE = ".hydra-activate"


def recipes() -> dict[str, Path]:
    """The hierarchy recipes hydra ships, by name: whole ladders an archive opts
    into by adding a recipe's lines to its own positions.yaml."""
    return {p.stem: p for p in sorted(RECIPES.glob("*.yaml"))}


def seed_dir() -> Path | None:
    """The shared resources, or None when the template carries no FTM schema."""
    return TEMPLATE if (TEMPLATE / layout.FTM_DIR / "followthemoney").is_dir() else None


def archive_prefix(root) -> str | None:
    """The archive's own id prefix (`prefix:` in hydra.yaml), or None."""
    p = Path(root) / layout.MANIFEST
    doc = (yamlcache.load(p) or {}) if p.is_file() else {}
    got = doc.get("prefix") if isinstance(doc, dict) else None
    return got if valid_prefix(got) else None


def is_archive(p) -> bool:
    p = Path(p)
    return p.is_dir() and (p / layout.MANIFEST).is_file()


def archive_format(root) -> int | None:
    """hydra.yaml `format:` as a number; None when it is missing or not a number."""
    p = Path(root) / layout.MANIFEST
    doc = (yamlcache.load(p) or {}) if p.is_file() else {}
    got = doc.get("format") if isinstance(doc, dict) else None
    return got if isinstance(got, int) and not isinstance(got, bool) else None


def _readable(root, older: bool = False) -> Path:
    """`root`, unless another format than this hydra's is stamped in it: a newer one's files would be read wrongly,
    and silently; an older one's decisions are kept under keys this hydra does not read, so it is refused until
    `hydra-ctl upgrade` moves it on (`older`: the upgrade itself, the one command that opens it)."""
    got = archive_format(root)
    if got is not None and got > layout.FORMAT_VERSION:
        raise SystemExit(f"hydra: {root} is archive format {got}; this hydra reads format "
                         f"{layout.FORMAT_VERSION}. Upgrade hydra to open it")
    if got is not None and got < layout.FORMAT_VERSION and not older:
        raise SystemExit(f"hydra: {root} is archive format {got}; this hydra reads format {layout.FORMAT_VERSION}. "
                         f"Run: hydra-ctl upgrade {root}  (it shows what changes, then --confirm makes it one "
                         f"history step and builds it again)")
    return Path(root)


def names_archive(word) -> bool:
    """True when a command's first word is an archive folder or a `.hydra` file
    (taken as the archive), not a search word or a file."""
    return bool(word) and (is_archive(word) or is_pack(word))


def _find_marker(start=None) -> Path | None:
    d = Path(start or os.getcwd()).resolve()
    while True:
        if (d / ACTIVATE).is_file():
            return d / ACTIVATE
        if d.parent == d:
            return None
        d = d.parent


def activated(start=None) -> Path | None:
    """The archive named by the nearest activation marker, or None."""
    m = _find_marker(start)
    doc = (yaml.safe_load(m.read_text(encoding="utf-8")) or {}) if m else {}
    return Path(doc["archive"]) if doc.get("archive") else None


def activate(archive, start=None) -> Path:
    """Write a marker in `start` (default: the current folder) naming `archive`."""
    p = Path(archive).expanduser().resolve()
    if not is_archive(p):
        raise ValueError(f"{p} is not an archive (no {layout.MANIFEST})")
    m = Path(start or os.getcwd()).resolve() / ACTIVATE
    m.write_text(yaml.safe_dump({"archive": str(p), "activated": datetime.now(timezone.utc)
                                 .isoformat(timespec="seconds")}, sort_keys=False),
                 encoding="utf-8")
    return m


def deactivate(start=None) -> Path:
    """Remove the nearest activation marker."""
    m = _find_marker(start)
    if not m:
        raise ValueError(f"no active archive ({ACTIVATE} not found)")
    m.unlink()
    return m


# ---- defaults: the template's config files, as an archive carries them -----

GEO_TYPES = ("Feature", "Place", "GeoLink")      # the types .hydra/schema/extensions/geo.yaml adds

# name -> the archive paths it covers, in the order a person reads them
DEFAULTS = {
    "generic": (layout.DEFAULT_POSITIONS,),
    "hierarchy": (layout.POSITIONS,),
    "hints": (layout.HINTS,),
    "direction": (layout.DIRECTION,),
    "collate": (layout.COLLATE,),
    "params": tuple(sorted(f"{layout.PARAMS_DIR}/{p.name}"
                           for p in (TEMPLATE / layout.PARAMS_DIR).glob("*.param.yaml")
                           if p.name.removesuffix(".param.yaml") not in GEO_TYPES)),
    "artifact": (layout.ARTIFACT,),
    # places, geometries and geolinks: an archive made before them gets them with `defaults restore geo`
    "geo": (layout.GEO_SCHEMA, layout.GEO, *(f"{layout.PARAMS_DIR}/{t}.param.yaml" for t in GEO_TYPES)),
    "keys": (layout.KEYS,),
    "kinship": (layout.KINSHIP,),
    "scope": (layout.SCOPE,),
    "standards": (layout.STANDARDS,),
    "vocabularies": (layout.VOCABULARIES,),
    "wikidata": (layout.WIKIDATA,),
    "capacity": (layout.CAPACITY,),
    "groups": (layout.GROUPS,),
}
# The hierarchy defaults can be switched off (the build reads them as empty);
# the others are what the compiler itself runs on.
SWITCHABLE = ("generic", "hierarchy", "hints")
OFF_KEY = "defaults_off"


def defaults_off_doc(doc: dict) -> set[str]:
    return {n for n in (doc.get(OFF_KEY) or []) if n in SWITCHABLE}


def defaults_off(root) -> set[str]:
    """The hierarchy defaults `hydra.yaml` switches off (`defaults_off: [...]`)."""
    m = Path(root) / layout.MANIFEST
    return defaults_off_doc((yamlcache.load(m) or {}) if yamlcache.is_file(m) else {})


def is_off(root, rel: str) -> bool:
    """True when the file at `rel` is a hierarchy default switched off."""
    return any(rel in DEFAULTS[n] for n in defaults_off(root))


def default_state(root, name: str) -> dict:
    """One default against the template: `{name, state, files: {path: state}}`,
    a file being `default`, `changed` or `missing`; the default is the worst of
    its files, or `off` when switched off."""
    root = Path(root)
    files = {}
    for rel in DEFAULTS[name]:
        mine, shipped = root / rel, TEMPLATE / rel
        files[rel] = ("missing" if not mine.is_file() else
                      "default" if mine.read_bytes() == shipped.read_bytes() else "changed")
    states = set(files.values())
    state = next((s for s in ("missing", "changed") if s in states), "default")
    return {"name": name, "state": "off" if name in defaults_off(root) else state,
            "content": state, "files": files}


# ---- packed archives (.hydra) ----------------------------------------------

PACK_SUFFIX = ".hydra"
_PACKS: dict = {}                        # unpacked folder -> the pack it came from
_VIEWS: list = []                     # temporary folders of packs opened read-only


def is_pack(p) -> bool:
    p = Path(p)
    return p.suffix == PACK_SUFFIX and p.is_file()


def warn(msg: str) -> None:
    style.warn(msg)


def _view(pack_file) -> Path:
    """A `.hydra` opened for reading: unpacked into a temporary folder that is
    removed when the command ends. Not built (`build.open_archive` builds a pack
    that carries no build). Nothing is written beside the file."""
    tmp = tempfile.TemporaryDirectory(prefix="hydra-view-")
    _VIEWS.append(tmp)                   # lives until the interpreter exits
    dest, _ = unpack(pack_file, Path(tmp.name) / Path(pack_file).stem)
    _PACKS[str(dest)] = pack_file
    return dest


def pack_of(root):
    """The `.hydra` file a folder was unpacked from by `archive`, else None (the name a build warning gives)."""
    return _PACKS.get(str(root))


def archive(path=None, *, read_only: bool = False, older: bool = False) -> Path:
    """The archive a command works on: `path` if given, else the active archive,
    else the current folder if it is one. A `.hydra` file is accepted by commands
    that only read (`read_only`), unpacked and not built (`build.open_archive`
    builds it); one that writes is told to open it first. A folder given or
    activated must be an archive: nothing is read from or written to any other
    folder."""
    if path and is_pack(path):
        if not read_only:
            raise SystemExit(f"hydra: {path} is a packed archive; open it first: init {path}")
        dest = _view(path)
        got = archive_format(dest)
        if got is not None and got < layout.FORMAT_VERSION:
            raise SystemExit(f"hydra: {path} holds an archive of format {got}; this hydra reads format "
                             f"{layout.FORMAT_VERSION}. Open it (init {path}), then run hydra-ctl upgrade on the folder")
        return _readable(dest)
    if path:
        if not is_archive(path):
            raise SystemExit(f"hydra: {path} is not an archive (no {layout.MANIFEST})")
        return _readable(path, older)
    act = activated()
    if act:
        if not is_archive(act):
            raise SystemExit(f"hydra: the active archive {act} is gone or no longer an archive "
                             f"(no {layout.MANIFEST}); activate another, or deactivate")
        return _readable(act, older)
    if is_archive(Path.cwd()):
        return _readable(Path.cwd(), older)
    raise SystemExit("hydra: no archive given, none active (activate <dir>), "
                     "and the current folder is not one")


# ---- reading an archive's files ---------------------------------------------------


def record_files(root) -> tuple[list[Path], list[Path]]:
    """(the collection files, the source entry files) a build reads."""
    root = Path(root)
    grab = lambda d: sorted(list(d.glob("*.json")) + list(d.glob("*.jsonld")))
    return ([f for f in grab(root / layout.COLLECTIONS_DIR) if f.name != "manifest.json"],   # `manifest` is a reserved name: format 2's file, never a collection
            
            grab(root / layout.SOURCE_ENTRIES))


def damaged(path, why) -> SystemExit:
    """The one error for a build output that cannot be read (a build killed mid-write, or not finished): it names the
    file and says to rebuild. Raise it; the CLI prints it as one line and the MCP tools return it as their error."""
    path = Path(path)
    root = _built_root(path)
    if root is None:
        return SystemExit(f"hydra: {path.name} is damaged ({why})")
    rel = path.relative_to(root).as_posix() if root != Path(".") else path.as_posix()
    pages = path.parent.name == ".parsed"
    fix = (f"rebuild the pages: hydra-ctl universe build {root} (MCP: universe_build)" if pages
           else f"rebuild: hydra-ctl build {root}")
    return SystemExit(f"hydra: {rel} is damaged or incomplete ({why}); {fix}")


def read_jsonl(path) -> list[dict]:
    """One dict per non-empty line; [] when there is no such file. A line that does not parse in a file a build writes
    (a build killed mid-write) raises `damaged`: rebuild."""
    path = Path(path)
    if not path.is_file():
        return []
    try:
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    except ValueError as e:
        if _built_root(path) is None:
            raise
        raise damaged(path, e) from None


_KEPT: dict = {}
_BUILT_DIRS = ((layout.PARSED_DIR.split("/")), (layout.UNIVERSE_PARSED.split("/")))     # the folders only a build writes


def _built_root(path: Path) -> Path | None:
    """The archive whose build wrote `path` (a file under .hydra/parsed/ or universe/.parsed/), else None."""
    parts = path.parts
    for d in _BUILT_DIRS:
        n = len(d)
        for i in range(len(parts) - n):
            if list(parts[i:i + n]) == d:
                return Path(*parts[:i]) if i else Path(".")
    return None


def read_jsonl_kept(path) -> list[dict]:
    """`read_jsonl`, parsed once per version of the file (its size and time) and shared: the caller must not change what it
    gets. For a big file several readers of one page read each in turn (pages.jsonl: the Review page reads it five times).
    A file the build writes, of an archive a live wiki serves, is kept for the wiki's generation (gencache): not stat'ed."""
    path = Path(path)
    built = _built_root(path)
    if built is not None:
        if gencache.generation(built) is not None:
            return gencache.kept(built, "jsonl:" + path.as_posix(), lambda: read_jsonl(path))
    try:
        st = path.stat()
    except OSError:
        return []
    key = (str(path), st.st_size, st.st_mtime_ns)
    got = _KEPT.get(key)
    if got is None:
        for k in [k for k in list(_KEPT) if k[0] == key[0]]:
            _KEPT.pop(k, None)                       # an older version of the same file
        while len(_KEPT) >= 8:
            _KEPT.pop(next(iter(_KEPT)), None)
        got = _KEPT[key] = read_jsonl(path)
    return got


def declared_nodes(root) -> dict:
    """The last build's nodes, declared read; {} when there is no build."""
    p = Path(root) / layout.READS["declared"]
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("nodes") or {}
    except ValueError as e:
        raise damaged(p, e) from None


def review_rows(root) -> dict[str, dict]:
    """The last build's review rows (sameAs, placements, references...), by id."""
    root = Path(root)
    return {r["id"]: r for r in read_jsonl(root / layout.IDENTICAL_JSONL) + read_jsonl(root / layout.LEDGER_JSONL)}
